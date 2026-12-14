# Storage: UFS → GPT → APFS on sagit

How the Xiaomi Mi 6's UFS LUN becomes an IOKit media tree, and how a boot
reports what happened. Everything here was measured on the device; nothing is
inferred from the Android kernel sources.

There is **no QEMU path** for this port. The kernel is only ever tested on the
phone via `fastboot boot`, because the failure modes that matter (devfs timing,
IOKit matching, live FDT memory layout) do not exist in an emulator.

---

## 1. The disk as it actually is

| Item | Value |
| --- | --- |
| LUN size | 236,126,208 blocks × 4096 B ≈ 110 GiB usable |
| Logical block size | **4096** (not 512) |
| MBR signature | `aa55` at offset 0 |
| GPT header | `"EFI PART"` at **4096** (`g4k` field = `0x20494645` = `"EFI "` reversed) |
| GPT entries | at LBA 2 → **8192**, `hdr_entries = 128`, `hdr_entsz = 128` |
| Used partitions | 18 |
| Partition 0 type | `0FC63DAF-8483-4772-8E79-3D69D8477DE4` = Linux filesystem data |

That last row is the important one: the disk is still the **stock Android GPT**.
There is no `ios-apfs` partition, and this port never modifies the GPT. The
iOS container is written at the start of the existing `userdata` partition, at
`am=10680` MiB.

Because the visible disk is 4 KiB-native, the MBR and GPT offsets are 8× the
values a 512-byte-native device would use. Getting this wrong is silent: the
scheme simply reports no partitions.

## 2. What the kernel builds

```
IOBlockStorageDevice (sagit UFS)
  └── IOBlockStorageDriver
        └── IOMedia  (whole disk, 4096-byte blocks)          mw=6 candidates
              ├── IOGUIDPartitionScheme
              │     └── IOMedia × 18  (one per GPT entry)
              └── IOMedia  (APFS container, published by us)  mt=6 candidates
```

`media=22 depth=4` is that tree: driver, whole, scheme, 18 partitions, and the
container media. The driver and the scheme are created **by hand** in
`iokit/Kernel/arm/SagitUFSStorage.cpp` rather than by matching, because IOKit
matching does not run on this port (see `../NOTES.md`).

## 3. Which partition is APFS

Not by GPT type — by magic. The publisher walks the GPT entries, and for each
entry with a plausible extent reads 64 bytes at the partition start and checks
`NXSB` at offset 32:

```c
if (sagit_ufs_lun_read(start * 4096, probe, sizeof(probe)) == 0 &&
    probe[32] == 'N' && probe[33] == 'X' && probe[34] == 'S' &&
    probe[35] == 'B') { … }
```

This is also proof the entry really holds a container rather than merely being
labelled one. The media is then published as:

- `base` = partition start in bytes, `size` = extent size,
- preferred block size 4096, `isWhole = false`, writable,
- `Content Hint = 7C3457EF-0000-11AA-AA11-00306543ECAC`,
- attached to the whole-disk media, so `IOMedia::read()`'s
  `byteStart += _mediaBase` resolves to the right absolute offset.

`Content Hint` is the property `com.apple.filesystems.apfs` matches on:

```xml
<key>IOPropertyMatch</key><array><dict>
  <key>Content Hint</key>
  <string>7C3457EF-0000-11AA-AA11-00306543ECAC</string>
</dict></array>
```

`Apple_APFS` does not appear anywhere in the prelinked kernelcache.

## 4. The container

Built on Linux from the iPhone X iOS 16.5 (20F66) `FileSystem` DMG. The DMG does
not need to be decrypted first — `apfs-image` reads it directly:

```sh
ipsw extract --dmg fs -o fs/ iPhone10,3,iPhone10,6_16.5_20F66_Restore.ipsw
apfs-image -source fs/*/096-04088-077.dmg -output ios.apfs -data-free-mib 2048
```

| Property | Value |
| --- | --- |
| Size | 7,416,578,048 B (6.9 GiB) |
| Magic | `NXSB` at 32 |
| Block size / count | 4096 / 1,810,688 |
| Container UUID | `260DC3BB-2020-4D69-B43A-EC8BD1ED6F70` |
| System (`/`) | `23520FCD-1166-4006-8FB5-CCBF273A27FB` |
| Data (`/private/var`) | `82F64DA2-12E8-4FD9-8525-42D11D24F044` |
| Sealed system volume | no (`authenticated_root_preserved: false`) |
| Independent check | `apfsck` clean |

Write it with `fastboot flash userdata ios.apfs` (this erases Android user
data), then boot a shim image with
`rd=uuid boot-uuid=23520FCD-1166-4006-8FB5-CCBF273A27FB sagitrootfs=apfs`.

## 5. Reading a boot

Every boot ends in a `SAGIT FS[6]: none mounted /` panic (when APFS is not yet
mountable) whose string carries one summary line:

```
[ST start= dev= drv= sch= blk= mbr= g4k= pt0= pt1= pt2= pg= tl= ec= es=
 p2= am= mt= mw= ac= hc= sm= sc= media= depth=]
```

| Field | Meaning | Expected |
| --- | --- | --- |
| `blk` | Block size reported by the device | 4096 |
| `g4k` | First four bytes of the GPT header signature at 4096 | `20494645` |
| `pt0..2` | Type GUID first four bytes of entries 0–2 | `0fc63daf` for Android data |
| `tl` / `ec` / `es` | `hdr_lba_table` / `hdr_entries` / `hdr_entsz` | 2 / 128 / 128 |
| `pg` | Publisher stage: 1 header, 2 fields, 3 entries, 4 none found, 5 published, 6 found by magic | 5 or 6 |
| `p2` / `am` | Container media published / its start in MiB | 1 / 10680 |
| `ac` | apfs classes registered (bits: container scheme, media, volume) | 0 is the bad case |
| `hc` | Our `Content Hint` read back, little-endian | `34335237` = `"7C34"` |
| `sm` / `sc` | Matching sweep nodes visited / scope requested | 0 unless `sagit_sm=` |

`mt` and `mw` are **candidate counts**, not match counts:
`IOCatalogue::findDrivers()` collects personalities by the service's class name
along the inheritance chain and never evaluates `IOPropertyMatch`, so any
`IOMedia` returns the same number. They are kept only to show the catalogue is
populated.

Field discipline: a number that can be read two ways is not a measurement.
Three earlier probes (`gp`, `ap`, `ot`) and three more (`ah`, `he`, `h7`) were
removed after they read zero for several rounds and answered nothing.
