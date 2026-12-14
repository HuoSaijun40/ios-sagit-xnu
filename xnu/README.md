# XNU for sagit

Built on GitHub's macOS arm64 runners by `.github/workflows/xnu.yml`, using
[blacktop/darwin-xnu-build](https://github.com/blacktop/darwin-xnu-build) (MIT)
at a pinned commit.

- `MACOS_VERSION=13.5` -> **xnu-8796.141.3** (Darwin 22.6, the iOS 16 generation).
- `patches/*.patch` are copied into the build script's patch directory and
  applied to the xnu tree in order with `git apply`. The series is 0001–0011;
  see the table in `../README.md`.
- Configuration: `SAGIT` machine config, arm64, 4 KiB pages, no pointer
  authentication.
- Output: `kernel.release.sagit` and its unstripped form, as the `xnu-kernel`
  workflow artifact. The release build is what gets packed into the shim.

Fetch the latest build:

```sh
gh run download -R YOU/ios-sagit-xnu -n xnu-kernel -D xnu/out
```

To check one file without spending a CI run:

```sh
python3 tools/xnu-cc.py <ci-log> bsd/kern/bsd_init.c
```
