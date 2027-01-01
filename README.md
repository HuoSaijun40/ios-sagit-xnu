# 小米 6 上的 iOS 16.5

`ios-sagit-xnu` 将 Apple 开源的 XNU 内核移植到小米 6（`sagit`，骁龙 835 / MSM8998），搭配 iPhone X 的 iOS 16.5 用户空间运行。

**main · 355r**　[内核提交](https://github.com/HuoSaijun40/ios-sagit-xnu/commit/b6f36a91) · [构建记录](https://github.com/HuoSaijun40/ios-sagit-xnu/actions/runs/52520685601) · [切换到 alpha](https://github.com/HuoSaijun40/ios-sagit-xnu/tree/alpha)

355r 在小米 6 上启动了两颗小核。实机日志确认两核都能收到定时器中断和跨核信号。系统已启动 SpringBoard，但画面更新仍会停住。

这份代码用于复核双核中断和显示停帧。四核、原生分辨率、桌面手势和 Wi-Fi 调试都在 [alpha 分支](https://github.com/HuoSaijun40/ios-sagit-xnu/tree/alpha)。

> **先备份。** 写入系统镜像会覆盖 `userdata` 中的 Android 用户数据。临时启动也可能写入 `cache` 和系统数据卷。请使用备用机，避免登录个人账号或存放敏感数据。

## 实机进度

| 模块 | 当前分支 |
|---|---|
| 处理器 | 双核，PPI19 和 SGI1 均有实机回执 |
| 存储 | UFS 使用 4 KiB 逻辑块，APFS 根卷位于 userdata，启动日志写入 cache |
| 显示 | 已有首帧和窗口交换，后续刷新会停住 |
| 输入与电源 | 此版本未验证完整桌面交互和锁屏唤醒 |
| Wi-Fi | 未接入 WCN3990 驱动 |

实测到第 10 轮时累计交换 6 次、拷贝 4 次，到第 108 轮仍未增长。同期两核计数持续变化，所以单凭屏幕静止无法判断整机是否卡死。

本项目没有提供可日用的蜂窝通信、蓝牙、相机、音频或 GPU 加速。部分系统安全服务使用了兼容实现，不能按原装 iPhone 的安全能力使用。

## 从哪里开始

- **编译内核**　[XNU 构建说明](xnu/README.md) 列出构建参数、产物校验方法和 11 份补丁的分工。
- **排查启动问题**　[移植记录](NOTES.md) 说明这个版本的测试条件和日志判据。[存储与日志](docs/STORAGE.md) 介绍 APFS 卷、分区识别和 `SAGITLOG` 格式。
- **阅读源码**　[shim](shim/) 负责引导，[tools](tools/) 提供设备树和载荷工具，[xnu/patches](xnu/patches/) 保存内核改动。[中文站点](site/) 可以在本地浏览。

仓库不分发 Apple 固件、系统分区或可直接刷入的整机镜像。GitHub Actions 输出的是内核。启动还需要匹配的 kernelcache、Apple 设备树（ADT）、引导程序和已经准备好的 APFS 系统。

## 临时启动已有镜像

仅适用于已解锁、已准备对应系统分区的小米 6。先确认 fastboot 只列出目标设备，再在镜像目录执行第二条命令。

```sh
fastboot devices
fastboot boot shim-boot-4k-v355r.img
```

355r 使用双核启动参数。画面停止后，若机器没有异常发热，可等一至两分钟再重启，读取 cache 中的中断计数。

## 来源与许可

本仓库沿用 [ios-sweet](https://github.com/dipa-studio/ios-sweet) 的部分引导和移植工作，参考小米公开的 [Android 内核源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource)。相关开源项目包括 Apple 的 XNU、IOStorageFamily、IOHIDFamily、libpthread 和 HFS，以及 [BearSSL](https://bearssl.org/)、[darwin-xnu-build](https://github.com/blacktop/darwin-xnu-build)、[ipsw](https://github.com/blacktop/ipsw)、[go-apfs-v2](https://github.com/deploymenttheory/go-apfs-v2) 和 [apfsprogs](https://github.com/linux-apfs/apfsprogs)。

仓库许可见 [LICENSE](LICENSE)。各上游组件保留原有版权声明和许可。iOS 归 Apple 所有，本项目与 Apple 无隶属关系。
