# ios-sagit-xnu

**Apple's iOS 16 kernel on a Xiaomi Mi 6.**

This project ports Apple's open-source XNU kernel (`xnu-8796.141.3`, the iOS 16
generation) to the Xiaomi Mi 6 (`sagit`, Qualcomm MSM8998 / Snapdragon 835),
with the goal of running the **iPhone X userland** on top of it.

As of **2026-12-14** the kernel boots, brings up its own UFS driver, parses the
Android GPT and publishes the disk as IOKit media. The iOS root filesystem is an
APFS container inside the existing `userdata` partition; the container is
written and detected, but `apfs` does not attach to it yet, so **no iOS userland
runs so far**.

> Experimental bring-up, not a usable phone OS. It installs into `userdata` and
> so **erases Android's user data**. Bootloaders, recovery, modem, persist and
> their calibration data are never touched.

## What works

| Area | State |
| --- | --- |
| Boot | Stock Xiaomi bootloader → `fastboot boot` of our shim → XNU. Nothing is written to the boot partitions |
| Console | Kernel framebuffer console; panics are drawn to the panel and also kept in the panic string |
| CPU | SMP bring-up in progress (`cpus=2` in the current image) |
| Memory | The clean upper DDR bank only: `0x100000000` + `0xbd8c0000`, 2.962 GiB |
| Storage | Own UFS host driver, **4 KiB native blocks**, MBR + GPT parsed, 18 partition media published (`IOMedia` / `IOGUIDPartitionScheme`) |
| APFS | 6.9 GiB container built from the iOS 16.5 (20F66) `FileSystem` DMG, written at the start of `userdata`, recognised by its `NXSB` magic |
| iOS userland | Not yet — `apfs` never attaches to the container media (see below) |

## What does not work (yet)

- **The APFS root does not mount.** The container media is published with the
  correct `Content Hint`, but the `apfs` kext's personality never claims it.
  See `NOTES.md` for what has been ruled out.
- **No Wi-Fi, Bluetooth, cellular, audio, camera, sensors, GPS or SEP.**
- **No GPU.** Bring-up is CPU-only.
- **Nothing above the kernel runs**: no `launchd`, no `backboardd`, no SpringBoard.

## How it boots

```
ABL (stock Xiaomi bootloader, unlocked)
  -> fastboot boot shim-boot-4k-vNNN.img        (temporary; nothing is flashed)
     -> shim: own MMU setup, reads the live FDT, loads the payload
        -> XNU Mach-O + generated Apple Device Tree (ADT) + boot-args
           -> XNU -> UFS driver (4 KiB LBA) -> GPT -> partition media
              -> APFS container in userdata -> apfs -> launchd  (this step is the open one)
```

The kernel image is a 21,078,016-byte Android boot image whose kernel segment is
gzip (`1f 8b`) at offset 0, the same shape as the stock one, so ABL accepts it.

## How to build it

You need a Mi 6 (`sagit`) with an **unlocked bootloader**, plus a GitHub account
for the kernel build (public repos get free macOS minutes).

### 1. Build the kernel

`.github/workflows/xnu.yml` fetches `xnu-8796.141.3` with
[blacktop/darwin-xnu-build](https://github.com/blacktop/darwin-xnu-build) on a
macOS 13.5 runner, applies `xnu/patches/` in order, and stages the pinned
open-source libpthread, HFS and BearSSL sources it needs.

```sh
gh workflow run xnu.yml -R YOU/ios-sagit-xnu
gh run download RUN_ID -R YOU/ios-sagit-xnu -n xnu-kernel -D xnu/out
```

`pgrep`-free local checks: `tools/xnu-cc.py` replays single compile commands
from a previous CI log, which catches most mistakes without spending a CI run.

### 2. Build the iOS root (APFS)

The container is built on Linux from the iPhone X iOS 16.5 (20F66) IPSW with the
patched `apfs-image` tool (`go-apfs-v2` v0.18.0 plus six patches, `apfsprogs`
plus one):

```sh
ipsw extract --dmg fs -o fs/ iPhone10,3,iPhone10,6_16.5_20F66_Restore.ipsw
apfs-image -source fs/*/096-04088-077.dmg -output ios.apfs -data-free-mib 2048
```

The result is 7,416,578,048 bytes with these identities, which the boot-args and
`fstab` have to agree with:

| Item | UUID |
| --- | --- |
| Container | `260DC3BB-2020-4D69-B43A-EC8BD1ED6F70` |
| System volume (`/`) | `23520FCD-1166-4006-8FB5-CCBF273A27FB` |
| Data volume (`/private/var`) | `82F64DA2-12E8-4FD9-8525-42D11D24F044` |

### 3. Flash the root and boot

```sh
fastboot flash userdata ios.apfs     # 6.9 GiB; erases Android user data
fastboot boot shim-boot-4k-vNNN.img
```

The current image's boot-args:

```
debug=0xc serial=3 cpus=2 keepsyms=1 -noprogress wdt=-1
rd=uuid boot-uuid=23520FCD-1166-4006-8FB5-CCBF273A27FB
sagit_touch=1 ignition_force_dylib_root=livefs launchd_unsecure_cache=1
sagitrootfs=apfs
```

| Boot-arg | Effect |
| --- | --- |
| `rd=uuid boot-uuid=…` | Root by APFS volume UUID, instead of a device name |
| `sagitrootfs=apfs` | Ask for the APFS root rather than HFS |
| `cpus=2` | Core count; `cpus=1` is the safe fallback |
| `sagit_touch=1` | One-shot I2C touch probe; every path ends in `panic()`, by design |
| `sagit_sm=N` | Storage diagnostics: run IOKit matching on 1 = whole-disk media, 2 = APFS media, 3 = the whole tree (see `NOTES.md`) |

### 4. Read the result

There is no serial port on this board. The panic string is the channel: the
storage stack reports itself as a single `[ST …]` line inside the `SAGIT FS[6]`
panic, e.g.

```
[ST start=1 dev=1 drv=1 sch=1 blk=4096 mbr=aa55 g4k=20494645
 pt0=0fc63daf pt1=… pt2=… pg=5 tl=2 ec=128 es=128
 p2=1 am=10680 mt=6 mw=6 ac=0 hc=0 sm=0 sc=0 media=22 depth=4]
```

One photo of that screen is the whole test report.

## Storage in one page

- The UFS LUN reports **4096-byte logical blocks**, so the MBR and the GPT
  header sit at 4096, not 512; the partition entries at 8192.
- The disk is still the stock Android GPT: 18 partitions, the first one of type
  `0FC63DAF-8483-4772-8E79-3D69D8477DE4` (Linux filesystem data). There is no
  `ios-apfs` partition and no GPT modification — the APFS container simply sits
  at the start of `userdata`.
- APFS is recognised by its own magic (`NXSB` at offset 32 of the partition)
  rather than by GPT type, so an unmodified partition table is enough.
- The container media is published with
  `Content Hint = 7C3457EF-0000-11AA-AA11-00306543ECAC`, the property
  `com.apple.filesystems.apfs` matches on.

Details and the open problem: [`NOTES.md`](NOTES.md), [`docs/STORAGE.md`](docs/STORAGE.md).

## Repository layout

| Path | What |
| --- | --- |
| `shim/` | Bare-metal boot shim (C + asm) packed as an Android boot image |
| `xnu/patches/` | The XNU patch series, applied in order by CI |
| `.github/workflows/xnu.yml` | Kernel CI build |
| `tools/mkadt.py`, `mkadt_sagit.py` | Generate the Apple Device Tree from the live `sagit` FDT |
| `tools/mkpayload.py` | Packs kernel + ADT + boot-args into the shim payload |
| `tools/unpack_bootv2.py` | Inspects an Android boot image |
| `tools/adt.py`, `remotezip.py`, `sparsediff.py` | Helpers |
| `docs/STORAGE.md` | The UFS → GPT → APFS path and how it is diagnosed |
| `NOTES.md` | Engineering log: what is proven, what is ruled out, what is next |

Not in git: partition backups, live device trees, recovery images, Apple
firmware and root images, and generated build trees.

## Kernel patches

| # | What |
| --- | --- |
| 0001 | Build and board configuration, `SAGIT` machine config |
| 0002 | Early boot and VM |
| 0003 | CPU and scheduler |
| 0004 | Crypto and PRNG |
| 0005 | UFS host driver and filesystems |
| 0006 | Touch and power |
| 0007 | IOKit services: IOStorageFamily in-kernel, storage diagnostics |
| 0008 | Code signing and key store |
| 0009 | VFS and mounts |
| 0010 | Process handling and diagnostics |
| 0011 | libpthread and network |

## Key hardware facts

Measured from the live FDT that ABL hands to the kernel, not from the DTBs in
the boot image (those are MTP reference boards; `grep sagit` finds nothing).

- RAM: 6 GiB installed. Only the upper bank goes to XNU —
  `0x100000000` + `0xbd8c0000` = 2.962 GiB — because the lower 3 GiB contains
  265 MiB of Qualcomm carve-outs that are still live (modem, ADSP, splash).
- Framebuffer: `0x9d400000`, 36 MiB (`splash_region`; the node is *named*
  `@9d600000` but `reg` wins).
- Panel: JDI FHD incell `qcom,mdss_dsi_jdi_fhd_r63452_cmd`, DSI **command** mode,
  single DSI, `config2` timings, 1080×1920, 60 fps.
- Touch: Synaptics DSX at I²C `0x20` on `i2c@c179000`, IRQ GPIO 125, reset GPIO
  89, `vdd` = PM8998 L6.
- GICv3: GICD `0x17a00000`, GICR `0x17b00000`, ITS `0x17a20000`; virtual timer
  PPI 3 → INTID 19.
- UFS: host `0x01da4000` (0x2500, IRQ 265), PHY `0x01da7000`.
- DSI0 controller `0x0c994000`; USB3 `0x0a800000` (dwc3).
- CPUs: Aff0 0–3 = A53, Aff0 0x100–0x103 = A73.
- Bootloader state: `verifiedbootstate=orange` (unlocked).

## Credits

Built on Apple's open-source releases (xnu, IOStorageFamily, IOHIDFamily,
libpthread, hfs), [BearSSL](https://bearssl.org),
[blacktop/darwin-xnu-build](https://github.com/blacktop/darwin-xnu-build),
[ipsw](https://github.com/blacktop/ipsw),
[go-apfs-v2](https://github.com/deploymenttheory/go-apfs-v2) and
[apfsprogs](https://github.com/linux-apfs/apfsprogs), and Qualcomm/Xiaomi's
published kernel sources for the hardware details. iOS itself is Apple's and is
not distributed here.
