# iOS 16 on sagit (Xiaomi Mi 6, MSM8998) — working notes

## State at 2026-12-14

- **Kernel boots** and reaches `vfs_mountroot`. It brings up its own UFS driver
  (4 KiB native blocks), parses the Android GPT, publishes 18 partition media,
  and publishes one more media for the APFS container found in `userdata`.
- **The APFS root does not mount.** `apfs` returns `-2` (ENOENT) from its
  `vfs_mountroot`, because the container scheme never attaches to our media.
- iOS userland has never run on this port. Everything above the kernel is
  untested.
- The root filesystem image exists and is on the phone:
  `userdata` = `ios.apfs`, 7,416,578,048 bytes (6.9 GiB), built from the
  iPhone X iOS 16.5 (20F66) `FileSystem` DMG.

Artifacts on the bench (not in git): `F:\D\ios.apfs`, `F:\D\ios.apfs.json`,
`F:\D\shim-boot-4k-v*.img`, IPSW `iPhone10,3,iPhone10,6_16.5_20F66_Restore.ipsw`.
The container was also built once before, on 2026-12-12, as
`F:\Downloads\sagit-apfs-ios165.img` — same geometry, so the image has not been
the variable for a while.

## The open problem

`com.apple.filesystems.apfs` matches on an IOMedia property, not on a GPT type:

```xml
<key>IOPropertyMatch</key><array><dict>
  <key>Content Hint</key>
  <string>7C3457EF-0000-11AA-AA11-00306543ECAC</string>
</dict></array>
```

That string is in the prelinked kernelcache exactly once, and `Apple_APFS`
appears **zero** times — so the GUID string, not a friendly name, is the
contract. `IOGUIDPartitionScheme` produces exactly that form
(`uuid_unparse` here is `uuid_unparse_upper`, and `scan()` calls
`uuid_unswap()` on the entry first).

We publish the container media ourselves, with:

- base/size from the GPT entry that holds it (`am=10680`, i.e. 10.4 GB in),
- `Content Hint = 7C3457EF-0000-11AA-AA11-00306543ECAC`,
- `isWhole = false`, 4096-byte blocks, attached to the whole-disk media so
  `IOMedia::read()`'s `byteStart += _mediaBase` lands on the right offset.

It still does not attach, so the remaining suspects are all on the IOKit side.

### Proven, in order of discovery

1. **The media tree is fine.** `media=22 depth=4`: driver, whole media, scheme,
   18 partitions, our container media. `mt=6 mw=6` is what
   `IOCatalogue::findDrivers()` returns for *any* IOMedia — it collects
   candidates by class name along the inheritance chain and never looks at
   properties, so it is not a matching signal at all.
2. **`IOPropertyMatch` is implemented**, in both forms (single dictionary and
   collection of dictionaries): `IOService::matchPropertyTable()` around
   `iokit/Kernel/IOService.cpp:7617`.
3. **`IOBlockStorageDriver` could never have matched** by itself:
   `KernelConfigTables.cpp` requires `device-type = Generic`, and
   `initLUN()` called `IOBlockStorageDevice::init(NULL)` without ever setting
   it. Fixed (0237); no effect on `drv`, which is the next point.
4. **Matching is queued, not run.** `IOService::startMatching()`:

   ```c
   sync = (options & kIOServiceSynchronous) || provider already synchronous;
   if (!sync) _IOServiceJob::startJob(this, kMatchNubJob, options);
   else       doServiceMatch(options);
   ```

   Every `registerService()` site passes `options = 0`, and this port has **no
   IOKit job thread**, so the match job is queued and never executes. Forcing
   `startMatching(kIOServiceSynchronous)` over the tree (0240) runs the same
   path inline — and dies with `Undefined kernel instruction`,
   `pc=0xfffffff80066eda800`, i.e. a jump through garbage, before
   `vfs_mountroot` and therefore before any diagnostics print. Matching is now
   opt-in per node (`sagit_sm=1|2|3`) so a boot can name the culprit instead of
   losing the whole test.
5. **`IOFindBSDRoot()` is not usable here.** It opens with
   `IOService::waitForMatchingService(matching, 30s)` and that path jumps to a
   wild PC (`v281`: `pc=0xfffffff8806eda80`). Same class of failure as
   `devfs_make_node()` against a null `dev_root`, which is why the platform
   expert deliberately does not publish the block device at `start()` time
   (`SweetPlatformExpert.cpp`). Root discovery therefore still resolves a
   `ufsroot0` dev_t; `rd=uuid` is parsed and reported but not acted on.
6. **No kext personalities are ever loaded.**
   `OSKext::sendAllKextPersonalitiesToCatalog()` is only reachable from the
   userspace kextd request path, and this tree has no `loadPrelinkedKext()` at
   all, so the prelinked kext plists never reach `gIOCatalogue`. The catalogue
   only contains `gIOKernelConfigTables`. Whether the apfs `OSMetaClass` objects
   are even constructed is the question `ac=` answers (bit 0
   `AppleAPFSContainerScheme`, bit 1 `AppleAPFSMedia`, bit 2 `AppleAPFSVolume`).

### If `ac=0`

Then the apfs classes do not exist at runtime and no amount of catalogue or
matching work will help. The options become:

- implement prelinked-kext loading (large), or
- change architecture to what the Mi 6 reference port does: a stock Apple
  kernelcache with our UFS driver built as its own kext, which is what
  `../ios_sagit` does (native `kernelcache.release.*`, `Info.plist` matching
  `qcom,msm8998-ufshc`, `OSBundleLibraries com.apple.iokit.IOStorageFamily`).

### If `ac>0`

Then the classes are live and the remaining work is to get one instantiated —
either by adding a personality for `AppleAPFSContainerScheme` to
`KernelConfigTables.cpp`, or by building the instance by hand the way
`IOBlockStorageDriver` and `IOGUIDPartitionScheme` already are.

## Storage facts (measured)

- UFS LUN: 4096-byte logical blocks, 236,126,208 blocks.
- MBR signature at 0; GPT header at 4096 (`"EFI PART"`, `g4k=20494645`),
  `hdr_lba_table = 2` → entries at 8192, `hdr_entries = 128`, `hdr_entsz = 128`.
- 18 used partitions. Entry 0 type `0FC63DAF…` = **Linux filesystem data**, i.e.
  the disk is still the stock Android layout. There is no `ios-apfs` partition
  and the GPT is never modified.
- APFS container: `NXSB` at offset 32, block size 4096, 1,810,688 blocks,
  container `260DC3BB-2020-4D69-B43A-EC8BD1ED6F70`, System volume
  `23520FCD-1166-4006-8FB5-CCBF273A27FB`, Data volume
  `82F64DA2-12E8-4FD9-8525-42D11D24F044`, `apfsck` clean, no sealed system
  volume (`authenticated_root_preserved: false`).
- Because GPT type is not used, APFS is found by magic: the publisher probes
  each partition's first block for `NXSB`. Detection therefore works on an
  unmodified partition table.

## How a test is run

There is no serial port. The panic string is the only channel, so every boot
ends in one line:

```
[ST start= dev= drv= sch= blk= mbr= g4k= pt0= pt1= pt2= pg= tl= ec= es=
 p2= am= mt= mw= ac= hc= sm= sc= media= depth=]
```

| Field | Meaning |
| --- | --- |
| `drv` / `sch` | 1 = the driver / partition scheme had to be created by hand |
| `pt0..2` | First four bytes of the type GUID of entries 0–2 |
| `pg` | Where the APFS publisher stopped: 1 header read, 2 header fields, 3 entry read, 4 no APFS type, 5 published, 6 found by magic |
| `p2` / `am` | Container media published, and its start in MiB |
| `ac` / `hc` | apfs classes registered; our `Content Hint` read back (`34335237` = `"7C34"`) |
| `sm` / `sc` | Nodes visited by the matching sweep, and the scope asked for |
| `media` / `depth` | Size of the published tree |

Rule learned the hard way: **a field is only a fact if it can be read
independently.** `gp`/`ap`/`ot`/`ah`/`he`/`h7` were removed after three rounds in
which they all read zero and answered nothing, and `mt`/`mw` turned out to be a
class-name count rather than a match count.

## Timeline of the APFS work

| Round | Change | Result |
| --- | --- | --- |
| v264–v275 | 4 KiB GPT fix, own media publish, diagnostics | `g4k=20494645`, scheme up, 18 partitions |
| v276–v279 | Content / Content Hint probes | all zero: the property was being looked for in the wrong place |
| v280 | NXSB publisher | `p2=0` — publisher ran, no APFS type in the table (as expected: Android GPT) |
| v282 | NXSB publisher + publish before root resolution | `p2=1 am=10680` — container found |
| v283 | `device-type = Generic`, catalogue probe | `drv=1 mt=6 mw=6` — matching still not running |
| v284 | synchronous sweep | wild-PC panic before any output |
| v285 | matching opt-in (`sagit_sm`), `ac=`/`hc=` | pending |

## Next actions

1. Boot the plain image and read `ac=` and `hc=`. They decide between "classes
   missing" (architecture) and "classes live" (keep going on matching).
2. Boot with `sagit_sm=2` (APFS media only). Crash = the failure is in matching
   that one node; survival plus growth in `media` = apfs attached.
3. Only after that, revisit how the root is chosen: `setconf()`/`IOFindBSDRoot()`
   is not an option until the notification path it uses stops jumping to a wild
   PC, so root selection will have to be done by walking the media tree
   ourselves (`IOService::getMatchingServices`, no notification wait).
