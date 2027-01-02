# 编译小米 6 的 XNU 内核

[项目首页](../README.md) · [工作流](../.github/workflows/xnu.yml) · [390r 构建记录](https://github.com/HuoSaijun40/ios-sagit-xnu/actions/runs/53281058846)

当前分支为 `alpha`。构建使用 `macos_version=13.5` 选取 `xnu-8796.141.3`（Darwin 22.6），目标为 ARM64、4 KiB 页、`SAGIT` 机型。这里的 13.5 用于选择内核源码，手机上测试的是 iOS 16.5 用户空间。

## 在 GitHub Actions 构建

在仓库的 **Actions → xnu → Run workflow** 中选择 `alpha`，使用 `macos-15`、`RELEASE`、`SAGIT`。需要复查单个文件时可同时开启 `upload_buildtree`。有仓库写权限并已配置 GitHub CLI 时，也可以在终端运行以下命令。

```sh
repo=HuoSaijun40/ios-sagit-xnu
gh workflow run xnu.yml -R "$repo" --ref alpha \
  -f runner=macos-15 -f macos_version=13.5 \
  -f kernel_config=RELEASE -f machine_config=SAGIT
gh run list -R "$repo" --workflow xnu.yml --branch alpha --limit 5
```

工作流按分支控制并发。重复提交会取消同一分支正在进行的构建。只有推送到 `main` 且涉及 `xnu/patches/**` 或 `xnu.yml` 时才会自动构建，单独改文档不会触发。

## 下载与核对

下面以 390r 的构建编号为例。在仓库根目录运行。复查新构建时，把 `run` 换成对应的编号。先核对分支、提交和结果，再下载。旧产物可能已经过期。

```sh
repo=HuoSaijun40/ios-sagit-xnu
run=53281058846
gh run view "$run" -R "$repo" --json headBranch,headSha,conclusion
gh run download "$run" -R "$repo" -n xnu-kernel -D "xnu/out/$run"
(cd "xnu/out/$run" && shasum -a 256 -c SHA256SUMS)
```

工作流会检查 [required-markers.txt](required-markers.txt)。即使构建失败，也可能上传诊断文件。确认任务成功且存在 `kernel.release.sagit`。使用 RELEASE 内核制作 kernelcache，切换成 DEBUG 或 DEVELOPMENT 会影响与预链接扩展的兼容性。

## 补丁顺序

工作流固定了 [darwin-xnu-build](https://github.com/blacktop/darwin-xnu-build) 的提交，从 [vendor](../vendor/) 解包 HFS 和 libpthread，再按编号应用补丁。

| 补丁 | 涉及内容 |
|---|---|
| [0001](patches/0001-sagit-01-build-and-board-config.patch) | 构建选项、SAGIT 平台配置和中断初始化 |
| [0002](patches/0002-sagit-02-early-boot-and-vm.patch) | 早期启动和虚拟内存 |
| [0003](patches/0003-sagit-03-cpu-and-scheduler.patch) | CPU 启动、定时器和调度 |
| [0004](patches/0004-sagit-04-crypto-and-prng.patch) | 密码学接口和伪随机数生成 |
| [0005](patches/0005-sagit-05-ufs-and-hfs.patch) | UFS、HFS、cache 日志和基础 GLINK 支持 |
| [0006](patches/0006-sagit-06-touch-and-power.patch) | 触摸与电源管理 |
| [0007](patches/0007-sagit-07-iokit-services.patch) | IOKit 服务、存储介质与显示 |
| [0008](patches/0008-sagit-08-codesigning-and-keystore.patch) | 代码签名与密钥存储兼容 |
| [0009](patches/0009-sagit-09-vfs-and-mounts.patch) | VFS 和根卷挂载 |
| [0010](patches/0010-sagit-10-process-and-diagnostics.patch) | 进程与诊断输出 |
| [0011](patches/0011-sagit-11-pthread-and-network.patch) | libpthread 和网络基础代码 |
| [0012](patches/0012-sagit-12-wifi.patch) | WCN3990、MPSS、RMTFS、WLFW、ANOC2 映射、CE0 和 CE3 发送、CE2 接收、WMI 初始化、站点地址选择与 READY 复查 |

前 11 份以 363r 为基线，统一采用 Sagit 命名。0012 还包含 Wi-Fi 所需的构建入口、UFS 分区读取、GLINK 供电及 SMEM 映射改动。只需回退 Wi-Fi 时，撤销最后一份即可。完整构建会检查 Wi-Fi 标记。

390r 使用 `sagitfb_native=1` 启用原生显示，`sagitfb_noconsole` 控制接管后的屏幕日志。引导载荷的八字节格式标识保持不变。上游移植来源见[项目首页](../README.md#来源与许可)。

## 本地检查

```sh
python3 tools/validate-repo.py
```

该命令检查补丁编号、差异格式和脚本语法。若已下载并解压同一轮的 `xnu-buildtree`，可用 [xnu-cc.py](../tools/xnu-cc.py) 和对应的完整编译日志复查单个源文件。第二个参数指向包含 `xnu/`、`build/` 和 `fakeroot/` 的目录。

```sh
gh run view "$run" -R "$repo" --log > build.log
python3 tools/xnu-cc.py build.log ./buildtree bsd/kern/bsd_init.c
```

## 引导镜像还缺哪些文件

[mkpayload.py](../tools/mkpayload.py) 将内核、ADT 和启动参数封装为 `SWEETXNU` 载荷。实测镜像使用带扩展的 kernelcache，另需与设备匹配的 DTB 和 shim。仓库中的 [shim/build.sh](../shim/build.sh) 使用旧的 v2 头部和本地 DTB 路径，不能直接复现实测的 4 KiB 页、v0 头部镜像。391r-rmtfs 还依赖专用 shim 在启动时预留 RMTFS 和 MSA 内存，单独追加参数无法替代这一步。
