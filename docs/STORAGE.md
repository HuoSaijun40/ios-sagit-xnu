# 小米 6 的 UFS、APFS 和启动日志

[项目首页](../README.md) · [移植记录](../NOTES.md) · [UFS 驱动](../xnu/patches/0005-sagit-05-ufs-and-hfs.patch) · [IOKit 存储服务](../xnu/patches/0007-sagit-07-iokit-services.patch)

测试机保留原厂 GPT。系统放在 `userdata` 开头，控制台日志写到 `cache` 开头。两者属于不同分区。**写入 APFS 镜像会覆盖 Android 用户数据。** 拉取日志无需重刷系统，也无需先清空 cache。

## 分区与容器

实测 UFS 的逻辑块大小为 4,096 字节。读 LBA 时按此换算，按 512 字节计算会错过 GPT 头。

| 位置 | 内容 | 日志或检查值 |
|---|---|---|
| LBA 0 | 保护性 MBR | 末尾签名在字节 510–511，值为 `55 aa` |
| LBA 1，偏移 4,096 | GPT 头 | `EFI PART`，`g4k=20494645` |
| LBA 2，偏移 8,192 | GPT 条目 | 128 项，每项 128 字节，测试机使用了 18 项 |
| 分区起点再加 32 字节 | APFS 容器超级块标识 | `NXSB` |

原厂分区可能沿用 Linux 数据分区类型 `0FC63DAF-8483-4772-8E79-3D69D8477DE4`。驱动检查分区范围，读取前 64 字节，再检查偏移 32 处的标识。发现标识只能定位容器，卷是否可挂载还要看 APFS 驱动。

```text
IOBlockStorageDevice
└── IOBlockStorageDriver
    └── IOMedia（整盘）
        ├── IOGUIDPartitionScheme → 各分区的 IOMedia
        └── IOMedia（APFS 容器）
```

容器介质以整盘为父节点，起点为 `start × 4096`，长度为 `(end - start + 1) × 4096`。其 `Content Hint` 是 `7C3457EF-0000-11AA-AA11-00306543ECAC`。这是匹配介质类型的标识，不可填进 `boot-uuid`。

## 核对根卷

`rd=uuid` 配合 `boot-uuid` 时，核对对应镜像的 **System 卷**，同时检查 Data 卷和挂载配置。本仓库对应的测试 boot 参数中记录了 `45686511-0CD9-499D-A79E-F4F3978625C2`。重新制作系统镜像后应从新镜像读取卷信息。

早期 iPhone X iOS 16.5（20F66）样本由 FileSystem DMG 制作，共 1,810,688 个 4 KiB 块，合计 7,416,578,048 字节。以下数据只适用于那个样本，便于核对旧日志。

| 早期样本 | UUID |
|---|---|
| 容器 | `260DC3BB-2020-4D69-B43A-EC8BD1ED6F70` |
| System（/） | `23520FCD-1166-4006-8FB5-CCBF273A27FB` |
| Data（/private/var） | `82F64DA2-12E8-4FD9-8525-42D11D24F044` |

## 从 cache 还原启动日志

两版测试镜像都在 cache 分区起点写入一个 4 KiB 头块，后接 4 MiB 环形缓冲区。提取时保留前 1,025 个逻辑块，共 4,198,400 字节。原始文件应以 `SAGITLOG` 开头。仓库中的 `sweet-log.py` 读取的是另一种 `SWEETLOG` 格式，分区和标识均不同。

以下示例仅在电脑上读取已导出的 `cache-head.bin`，输出到新的 `boot.txt`。头字段按小端排列。发生回绕时，从总字节数对环大小取余的位置读起。

```python
from pathlib import Path
from struct import unpack_from

raw = Path("cache-head.bin").read_bytes()
if len(raw) < 48:
    raise ValueError("日志头不完整")
magic, version, size, total, seq, base, block, _ = unpack_from("<8sIIQQQII", raw)
if (magic, version, size, block) != (b"SAGITLOG", 1, 4194304, 4096):
    raise ValueError("请确认分区起点与日志版本")
ring = raw[block:block + size]
if len(ring) != size:
    raise ValueError("环形缓冲区不完整")
start = total % size
data = ring[:total] if total <= size else ring[start:] + ring[:start]
with open("boot.txt", "xb") as out:
    out.write(data)
print("写入序号", seq, "分区起始块", hex(base), "保留字节", len(data))
```

`seq` 是写入序号，`total` 是累计字节数。重启前最后一段输出可能尚未写回。先核对版本和时间，再对照屏幕与文件末尾。启动参数 `sagitlog=0` 会关闭持久日志。公开日志前请遮盖设备标识、序列号和个人信息。

## 旧版存储诊断字段

| 字段 | 含义 |
|---|---|
| `blk`、`g4k`、`tl/ec/es` | 块大小、GPT 头标识、条目表起点、数量和单项大小 |
| `pt0..2` | 前三项类型 GUID 的前四个字节 |
| `pg`、`p2`、`am` | 发布阶段、是否发布容器、起点（MiB）。旧样本为 `p2=1 am=10680` |
| `mt/mw` | 容器和整盘的候选驱动数，不能证明驱动已挂接 |
| `ac` | 低三位依次代表容器方案、介质和卷的类注册状态 |
| `hc` | 回读的 Content Hint 前四字节，`34334337` 对应 ASCII 字符串 `7C34` |
| `sm/sc`、`media/depth` | 匹配遍历计数与范围、介质树节点数与深度 |
