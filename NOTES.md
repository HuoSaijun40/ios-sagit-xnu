# 小米 6 移植记录

[项目首页](README.md) · [构建内核](xnu/README.md) · [存储与日志](docs/STORAGE.md)

## 391r 查询站点地址并定位主机复查失败项

390r 在 CE2 槽 4 读到事件 0x4009，发送一次 INIT，在槽 5 收到 READY。固件 status=0，mac_valid=0，CE3 指针 1/1。主机复查返回 5，槽 6 尚未解析。MAC 是否有效不参与复查判定。

391r-rmtfs 使用 `sagit_wifi=5 sagit_wlfw=13`，保留模式 12。先从 DMS 查询 WLAN 出厂地址，CAL_REPORT 后经 CNSS 客户端发送 MAC_ADDR。没有有效地址时按参考实现发送空请求。两项可选应答各等待最多约 3 秒，原有路由总预算仍生效。地址按出厂、固件、本次启动生成的本地单播地址依次选择。只记录来源和有效性，不打印地址，不写回原厂 NV。

检查 D391 wifi 的 mac、station 和 verify 行。peer_rc 表示 SMEM 读取结果，tx、rx 为 GLINK 待处理字节数。map、ce0、ce2、ce3 分别表示映射和各通道复查结果。对端在线且映射及环检查通过时，peek 只读下一已完成槽的描述符和帧头，不移动指针。队列非空仍会阻止主机确认成功。最终以 init done 的 step=ready 且 rc=0 为准。此版未启动 HTT 数据通道，不能扫描或联网。

## 390r 验证 WMI 初始化

389r 在实机上收到 336 字节的 SERVICE_READY，ABI 修订号 672，频段掩码 3，射频链 2，信道上限 68，内存请求 0 项。CE2 读指针从 3 前进到 5，但只解析了槽 3。槽 4 的事件类型需实测。BDF 最后 720 字节仍未确认。

390r-rmtfs 使用 `sagit_wifi=5 sagit_wlfw=12`。模式 11 保留为对照。模式 12 从上一帧之后继续读取，先检查已排队的事件，拒绝提前出现的 READY。只有本次固件未请求主机内存块、报文长度与额度满足要求时，才通过 CE3 提交一次 228 字节的 WMI INIT。命令使用协商的端点和独立的序号。资源配置和字段布局参考 ios_sagit 的 QcomWLAN，发送寄存器偏移与小米原厂 wlan.ko 核对。

查看 `D390 wifi init post` 前后的 desc 和 event。收到 WMI 事件 2 的 READY 结构、状态为 0 且 CE3 收发指针均到 1 后，才会打印 `init done step=ready` 且 `rc=0`。另看 `mac_valid=1` 确认固件返回非零单播地址。日志仅记录有效性和本地管理位。初始化后停止，未启动 HTT 数据通道、扫描或联网。

## 389r 读取 WMI 服务能力

388r 在小米 6 上成功连接 HTT（端点 1，最大长度 2000）和 WMI（端点 2，最大长度 2040）。两次应答状态都为 0，CE0 与 CE2 的读写指针分别为 2/2、3/3。BDF 最后 720 字节仍未确认。

389r-rmtfs 使用 `sagit_wifi=5 sagit_wlfw=11`。模式 9 只接收 HTC READY，模式 10 仍停在端点连接。模式 11 先给 CE2 准备 8 个独立的接收页，再通过 CE0 发送 HTC SETUP COMPLETE。WMI 端点以本次连接应答为准。报文和字段偏移参考 ios_sagit 的 WLANRadio.cpp 与 WLANRadioWire.h。

检查 `D389 wifi wmi done`。仅当 `step=ready`、`rc=0` 且 `mask` 为 2 或 3 时，才确认收到并解析了 SERVICE_READY。SERVICE_AVAILABLE 可选。日志记录 ABI、频段、射频链数、监管范围与内存请求。`raw` 为固件原值，`units` 按参考驱动的 33 个对端和 4 个虚拟设备估算。本轮不分配请求的内存，不发 WMI INIT，不扫描。

## 388r 请求 HTT 和 WMI 端点

387r 第一次收到 HTC READY，帧长 20 字节，额度 2，单元 2184 字节。描述符的地址匹配，高字除地址外还有置位的字段（右移三位记录为 0x06000000）。BDF 末段 720 字节仍未确认。

388r-rmtfs 使用 `sagit_wifi=5 sagit_wlfw=10`，保留模式 9 作为只收 READY 的对照。新模式在 READY 后通过 CE0 依次请求 HTT（0x300）和 WMI（0x100），从 CE2 检查应答。每次都用独立的缓冲区，出错即停，保留 DMA 所需的页到重启。参考 ios_sagit 的 QcomWLAN 实现中 WLANRadio.cpp 的 advanceBoot 和 WLANCopyEngineIO.h 的 post。

检查两条 `D388 wifi htc reply` 的服务号、状态和端点，最后看 `htc done` 是否为 `step=connected posted=2 accepted=2` 且 `rc=0`。两个端点应非零且互不相同。本次到此为止，未发送 HTC SETUP COMPLETE 或初始化 WMI，也未开启扫描。

## 387r 接收描述符检查

386r 的实机记录显示两条 WLAN 流已绑定，CE2 完成一次提交，随后出现 `wr=1 rd=1 err=1 fsr=400 global=0` 和 `posted=1 ready=0 rc=5`。没有打印帧头。CE 的 0x1 不在 0x3e0 错误掩码内，FSR 的 0x400 仅表示上下文格式。最终读数无法还原轮询时的瞬时状态。

387r 保留单个缓冲区，提交前核对完整描述符。完成后按 35 位地址检查，单独记录高位和长度，使用固定缓冲区解析。查看 `D387 wifi rx desc`、`rx stop` 和 `rx done`。只有帧头、额度和最终状态均通过检查才确认 HTC READY。启动参数为 `sagit_wifi=5 sagit_wlfw=9`，仍需专用 shim 预留共享区域。

## 383r 至 386r 的实机结果

383r-rmtfs 使用 `sagit_wifi=5` 和 `sagit_wlfw=6`，专用 shim 还会预留 2 MiB RMTFS 共享区和独立的 1 MiB MSA。原厂 NV 只读入内存，试验期间的文件写入留在 RAM，重启后丢弃。

| 顺序 | 客户端与报文 | 判据 |
|---|---|---|
| 1 | CNSS（0x3006）报告校准清单 | 收到 0x26 的成功应答 |
| 2 | ICNSS（0x3005）收到 0x21 | 仅 CNSS 收到通知会继续等待 |
| 3 | `WLAN_CFG`，0x23，事务 5，571 字节 | 固件接受配置后才发下一条 |
| 4 | `WLAN_MODE`，0x22，事务 6，18 字节 | 请求 Mission 模式，关闭 hw_debug |

配置取自小米 6 原厂 MIUI V11.0.5.0.PCACNXM 的 `qca_cld3_wlan.ko`。版本串为 `5.1.1.69Z`，包含 12 项目标 CE 配置、21 项服务映射和 12 项影子寄存器配置。服务表第 17 项映射到 CE5，小米使用服务号 `0x500`，topaz 在该位置用 `0xfe00`。主机端的 CE2、5、7、8 配置也有差异，不能照搬。

**读日志时先找 `D383 wifi trial`。** 若停在 `wlfw-cfg` 或 `wlfw-mode`，对照前面的消息号、事务号、result 和 error。提前收到就绪通知时可能走 `wlfw-early-ready`，这条路径没有发送配置。只有两条请求均获确认并排空队列，才会打印 `wlfw-mission rc=0`。

`wlan done` 中 `clients` 的低两位分别对应 ICNSS 和 CNSS。`pins mask` 的低三位表示 pwr、phy、rf 哪些字段存在。缺失字段显示为零，不能据此判断引脚状态。

383r 已收到配置及 Mission 成功应答。384r 读回九个 CE，385r 确认七个主机环未绑定，ANOC2 有 14 个空槽和 10 个候选上下文。BDF 末尾 720 字节到 386r 仍返回 1/1。

## 382r 已确认的结果

2027 年 1 月 1 日的实机日志中，WLAN 固件传输完成，共 2,744,992 字节、1,384 块。两段 MSA 交接成功，两次 CAP 都返回芯片 ID `0x30214`，均未提供板号。

```text
D382 wifi bdf tail txn=6 unconfirmed=720 result=1 error=1
D382 wifi wlfw rx port=4c id=26 txn=7 result=0 error=0 mask=1
D382 wifi wlfw ind id=21 n=7 count=2 local=3005
D382 wifi wlfw ind id=21 n=7 count=3 local=3006
D382 wifi trial step=wlfw-fw-ready rc=0
```

以上为同一次启动中的节选。固件接受了空校准清单，两个客户端先后收到 `FW_READY`。板级数据文件共 19,152 字节，只确认了前三段的 18,432 字节。末段错误的原因仍未知，收到就绪通知也不能证明校准完成。

## 从首帧到桌面

| 版本 | 实机现象和改动 |
|---|---|
| 358r 系列 | 补充设备树的 `/product` 并在重新准备系统数据后看到多语言欢迎页。两个条件都变化过，无法单独归因。 |
| 359r–360r | 接入 PM8998 电源键，调整滚动事件，让用户态画面接管显示，保留 cache 日志。 |
| 361r | 启用四颗小核，用 `D361 core` 分别检查 CPU0–3 的定时器和跨核信号。 |
| 362r | 使用 `sweetfb_native=1` 输出 1080 × 1920。底部手势条可见，上滑进入向导。选择「不传输 App 与数据」后仍会转圈。 |
| 363r | 使用设置向导已标记完成的测试数据进入桌面。应用内上滑返回主屏、息屏和关背光均已实测。 |

## 355r 双核实测

2026 年 12 月 29 日，测试镜像使用 `cpus=2 sagit_irqfix=2 sagit_vaoff=1`。CPU0 先配置 GICv3 分发器，再启用本地 PPI19 和 SGI1。CPU1 只处理自己的本地中断。两核的使能位都从 0 变为 `0x80002`。

| 计数（第 1 轮 → 第 60 轮） | CPU0 | CPU1 |
|---|---:|---:|
| 定时器中断 PPI19 | 2,343 → 38,921 | 550 → 36,695 |
| 软件中断 SGI1，含一次自发 | 27 → 2,000 | 32 → 1,956 |
| 发给另一颗核的 SGI1 | 31 → 1,955 | 26 → 1,999 |

用 `D355 line` 的 `vt0`、`vt1` 看硬件定时器，用 `tx01`、`tx10` 看跨核请求。扣掉自发中断，这次接收数与对端发送数一致。SGI 可能合并，排障时应比较多轮增量。时钟处理函数也能由软件触发，单看它的调用次数会高估硬件中断。

两组高优先级定时队列在两颗核上都有回调，20 次采样未见停滞。一次启动只能验证这次初始化和运行过程，冷启动与休眠恢复仍需单独测试。

### 画面为什么停在首帧附近

第 9 轮时显示计时器已成功返回 11 次。第 10 到 108 轮，画面交换数停在 6，拷贝数停在 4。主显示仍存在，窗口也已绑定，但 backboardd 记录为 `disabled=0 enabled=0 demand=1 active=0 timer=0`。更新禁令已经解除，显示却没有保持启用。

同一时间，SpringBoard 的主线程重复停在 MobileActivation 同步请求上，日志中也有 mobileactivationd 异常。现有记录无法证明该请求直接导致显示关闭。对照测试时同时保存线程栈、显示计数和两核中断计数，避免把画面不动误判为 CPU 停机。

## 早期 APFS 排查记录

以下是早期版本的定位过程。现在系统已经能从 APFS 启动，旧版的 `SAGIT FS[6]: none mounted /` 属于历史故障。

| 版本 | 观察 |
|---|---|
| v264–v275 | 按 4 KiB 逻辑块读取 GPT，发布了 18 个分区介质。 |
| v276–v280 | 在分区类型和错误的属性位置查找 APFS，未识别已有的容器。 |
| v282 | 按分区首块的 `NXSB` 识别容器，得到 `p2=1 am=10680`。 |
| v283 | 补齐块设备的 `device-type = Generic`。目录返回候选项，但没有证据表明 APFS 已挂接。 |
| v284–v285 | 全树同步匹配曾在挂载前触发异常，随后改为按节点检查类注册、属性和匹配范围。 |

早期的 `registerService()` 会排队等待匹配任务。即使 `IOCatalogue::findDrivers()` 返回了候选项，也必须检查对应类是否已经加载、实际介质是否挂接，以及根卷是否挂载。具体字段见[存储记录](docs/STORAGE.md)。
