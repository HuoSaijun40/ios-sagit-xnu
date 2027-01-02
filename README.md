# 小米 6 上的 iOS 16.5

`ios-sagit-xnu` 将 Apple 开源的 XNU 内核移植到小米 6（`sagit`，骁龙 835 / MSM8998），搭配 iPhone X 的 iOS 16.5 用户空间运行。

**alpha · 387r**　[构建记录](https://github.com/HuoSaijun40/ios-sagit-xnu/actions/workflows/xnu.yml?query=branch%3Aalpha) · [切换到 main](https://github.com/HuoSaijun40/ios-sagit-xnu/tree/main)

四颗小核已跑通。配合桌面测试镜像，SpringBoard 可以进入主屏，应用内上滑能回到桌面，电源键可以锁屏、关背光和唤醒。

386r 已完成 WCN3990 的配置和模式切换，CE2 读写指针均前进一项，尚未确认收到 HTC READY。387r 将 Wi-Fi 独立为 [0012](xnu/patches/0012-sagit-12-wifi.patch)，进一步检查接收描述符。暂时不能扫描或联网。

> **先备份。** 写入系统镜像会覆盖 `userdata` 中的 Android 用户数据。临时启动也可能写入 `cache` 和系统数据卷。请使用备用机，避免登录个人账号或存放敏感数据。

## 实机进度

| 模块 | 当前分支 |
|---|---|
| 处理器 | 四颗小核，逐核记录中断 |
| 存储 | UFS 使用 4 KiB 逻辑块，APFS 根卷位于 userdata，启动日志写入 cache |
| 显示 | 1080 × 1920，桌面接管后停止显示调试文字，日志继续写入 cache |
| 输入与电源 | 触摸、应用内上滑返回桌面、电源键、息屏和背光控制已实测 |
| Wi-Fi | 可传输固件并收到就绪通知，尚无可用网卡 |

桌面测试使用单独准备的用户数据，已将设置向导标记为完成。正常走向导时，选择「不传输 App 与数据」后仍可能持续转圈。

本项目没有提供可日用的蜂窝通信、蓝牙、相机、音频或 GPU 加速。部分系统安全服务使用了兼容实现，不能按原装 iPhone 的安全能力使用。

## 从哪里开始

- **编译内核**　[XNU 构建说明](xnu/README.md) 列出构建参数、产物校验方法和 12 份补丁的分工。
- **排查启动问题**　[移植记录](NOTES.md) 说明这个版本的测试条件和日志判据。[存储与日志](docs/STORAGE.md) 介绍 APFS 卷、分区识别和 `SAGITLOG` 格式。
- **阅读源码**　[shim](shim/) 负责引导，[tools](tools/) 提供设备树和载荷工具，[xnu/patches](xnu/patches/) 保存内核改动。[中文站点](site/) 可以在本地浏览。

仓库不分发 Apple 固件、系统分区或可直接刷入的整机镜像。GitHub Actions 输出的是内核。启动还需要匹配的 kernelcache、Apple 设备树（ADT）、引导程序和已经准备好的 APFS 系统。

## 临时启动已有镜像

仅适用于已解锁、已准备对应系统分区的小米 6。先确认 fastboot 只列出目标设备，再在镜像目录执行第二条命令。

```sh
fastboot devices
fastboot boot shim-boot-4k-v387r-rmtfs.img
```

本次 Wi-Fi 测试使用带 `-rmtfs` 后缀的镜像。进入桌面约 60 秒后再重启并提取本次日志。从 387r 开始，原生显示参数使用 `sagitfb_native=1`。普通 387r 只用于 MDT 认证与回收。

## 来源与许可

本仓库沿用 [ios-sweet](https://github.com/dipa-studio/ios-sweet) 的部分引导和移植工作，参考小米公开的 [Android 内核源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource)、[ios-topaz](https://github.com/MakrSas/ios-topaz) 的无线驱动。相关开源项目包括 Apple 的 XNU、IOStorageFamily、IOHIDFamily、libpthread 和 HFS，以及 [BearSSL](https://bearssl.org/)、[darwin-xnu-build](https://github.com/blacktop/darwin-xnu-build)、[ipsw](https://github.com/blacktop/ipsw)、[go-apfs-v2](https://github.com/deploymenttheory/go-apfs-v2) 和 [apfsprogs](https://github.com/linux-apfs/apfsprogs)。

仓库许可见 [LICENSE](LICENSE)。各上游组件保留原有版权声明和许可。iOS 归 Apple 所有，本项目与 Apple 无隶属关系。
