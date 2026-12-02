#!/usr/bin/env python3
"""Verify a dyld shared cache tree the way dyld itself will read it.

    python3 tools/checkcache.py work/root/System/Library/Caches/com.apple.dyld

Why this exists: dyld opens the main cache, then every subcache listed in the
main header's subCacheArray.  If any one of them is missing or fails a header
check, ``preflightCacheSubCacheFile()`` returns false *without* copying the
reason up to the caller, and the only thing that reaches the console is

    dyld cache '(null)' not loaded: (null)

followed by ``Library not loaded: /usr/lib/libSystem.B.dylib`` and a launchd
panic.  Counting the files in the directory is not enough -- the *names* have
to match the suffixes in the header exactly, and 16.7.16 uses names like
``dyld_shared_cache_arm64.27.dylddata`` and ``.42.dyldlinkedit`` next to the
plain ``.01`` .. ``.26`` ones.

The checks below mirror preflightCacheFile() in dyld:

    magic                      "dyld_v1   arm64"
    platform                   == 2 (iOS)
    1 <= mappingCount          <= 16
    mappings[0].fileOffset     == 0
    codeSignatureOffset+Size   == file size
    mappings[0].maxProt        == r-x when there is one mapping, and the last
                                  mapping is r-- when there are several
    mappings                   ascending and contiguous in both address and
                                  file offset

Exit status is 0 only when every declared file is present and passes.
"""

import os
import struct
import sys

MAGIC = b"dyld_v1   arm64\x00"
MAGIC_LEN = 16
HDR_READ = 0x1000              # header + the subcache array live well inside this
SUBCACHE_ARRAY_OFF = 0x188     # uint32: offset of dyld_subcache_entry2[]
SUBCACHE_ARRAY_CNT = 0x18C     # uint32: number of entries
ENTRY_SIZE = 56                # uuid[16] + cacheVMOffset(8) + fileSuffix[32]
MAX_MAPPINGS = 16
PLATFORM_IOS = 2
PROT_READ = 0x1
PROT_EXEC = 0x4


def read_header(path):
    with open(path, "rb") as f:
        return f.read(HDR_READ)


def u32(buf, off):
    return struct.unpack_from("<I", buf, off)[0]


def u64(buf, off):
    return struct.unpack_from("<Q", buf, off)[0]


def check_file(path):
    """Return (list of problems, info dict)."""
    problems = []
    info = {"size": os.path.getsize(path)}
    if info["size"] == 0:
        # Seen for .28.dyldlinkedit / .42.dyldlinkedit when the cache tarball
        # was produced with sparse-file detection: the archive stores the file
        # as a hole, and bsdtar then extracts it as a zero-length file.  dyld
        # preads 0x4000 bytes from every subcache, so this fails its preflight.
        problems.append("file is empty (sparse tar entry extracted as 0 bytes?)")
        return problems, info
    if info["size"] < HDR_READ:
        problems.append("file shorter than %#x" % HDR_READ)
        return problems, info

    hdr = read_header(path)
    if hdr[:MAGIC_LEN] != MAGIC:
        problems.append("magic %r != %r" % (hdr[:MAGIC_LEN], MAGIC))

    mapping_off = u32(hdr, 0x10)
    mapping_count = u32(hdr, 0x14)
    sig_off = u64(hdr, 0x28)
    sig_size = u64(hdr, 0x30)
    platform = u32(hdr, 0xD8)
    info.update(
        mapping_off=mapping_off,
        mapping_count=mapping_count,
        sig_off=sig_off,
        sig_size=sig_size,
        platform=platform,
    )

    if platform != PLATFORM_IOS:
        problems.append("platform %d != %d" % (platform, PLATFORM_IOS))
    if not 1 <= mapping_count <= MAX_MAPPINGS:
        problems.append("mappingCount %d out of range" % mapping_count)
    if mapping_off < 32 or mapping_off + mapping_count * 32 > HDR_READ:
        problems.append("mappingOffset %#x unusable" % mapping_off)
        return problems, info
    if sig_off + sig_size != info["size"]:
        problems.append(
            "codeSignature %d+%d != size %d" % (sig_off, sig_size, info["size"])
        )

    maps = []
    for i in range(mapping_count):
        base = mapping_off + i * 32
        addr, size, foff, maxp, initp = struct.unpack_from("<QQQII", hdr, base)
        maps.append((addr, size, foff, maxp, initp))
    info["maxprot0"] = maps[0][3]

    if maps[0][2] != 0:
        problems.append("mappings[0].fileOffset %#x != 0" % maps[0][2])
    if mapping_count == 1:
        if maps[0][3] != (PROT_READ | PROT_EXEC):
            problems.append("single mapping maxProt %#x is not r-x" % maps[0][3])
    else:
        if maps[-1][3] != PROT_READ:
            problems.append("last mapping maxProt %#x is not r--" % maps[-1][3])
        for i in range(mapping_count - 1):
            a, s, f, _, _ = maps[i]
            na, _, nf, _, _ = maps[i + 1]
            if a + s > na:
                problems.append("mappings[%d] overlaps [%d]" % (i, i + 1))
            if f + s != nf:
                problems.append("mappings[%d] file offset not contiguous" % i)
    return problems, info


def subcache_suffixes(main_path):
    hdr = read_header(main_path)
    off = u32(hdr, SUBCACHE_ARRAY_OFF)
    cnt = u32(hdr, SUBCACHE_ARRAY_CNT)
    if not 0 < cnt <= 64:
        raise SystemExit(
            "subCacheArrayCount %d is implausible; wrong header offsets?" % cnt
        )
    with open(main_path, "rb") as f:
        f.seek(off)
        raw = f.read(cnt * ENTRY_SIZE)
    if len(raw) != cnt * ENTRY_SIZE:
        raise SystemExit("subCacheArray at %#x runs past the end of the file" % off)

    suffixes = []
    for i in range(cnt):
        entry = raw[i * ENTRY_SIZE:(i + 1) * ENTRY_SIZE]
        suffix = entry[24:56].split(b"\0")[0].decode("ascii", "replace")
        suffixes.append(suffix)
    return off, suffixes


def main(argv):
    if len(argv) != 2:
        raise SystemExit(__doc__)
    cache_dir = argv[1]
    base = "dyld_shared_cache_arm64"
    main_path = os.path.join(cache_dir, base)
    if not os.path.exists(main_path):
        raise SystemExit("missing main cache: %s" % main_path)

    failures = 0
    print("=== main cache ===")
    problems, info = check_file(main_path)
    print(
        "  %-34s size=%-11d mc=%-2d max0=%#x %s"
        % (base, info["size"], info.get("mapping_count", -1),
           info.get("maxprot0", 0), "ok" if not problems else "FAIL")
    )
    for p in problems:
        print("      - %s" % p)
    failures += len(problems)

    off, suffixes = subcache_suffixes(main_path)
    print("=== subcaches: %d declared (array at %#x) ===" % (len(suffixes), off))
    missing = []
    for suffix in suffixes:
        name = base + suffix
        path = os.path.join(cache_dir, name)
        if not os.path.exists(path):
            missing.append(suffix)
            continue
        problems, info = check_file(path)
        print(
            "  %-34s size=%-11d mc=%-2d max0=%#x %s"
            % (suffix, info["size"], info.get("mapping_count", -1),
               info.get("maxprot0", 0), "ok" if not problems else "FAIL")
        )
        for p in problems:
            print("      - %s" % p)
        failures += len(problems)

    for suffix in missing:
        print("  %-34s MISSING" % suffix)
    failures += len(missing)

    present = sorted(os.listdir(cache_dir))
    extra = [n for n in present
             if n != base and n not in {base + s for s in suffixes}]
    if extra:
        print("=== present but not listed in the header (fine, informational) ===")
        for n in extra:
            print("  %s" % n)

    print()
    if failures:
        print("FAILED: %d problem(s); dyld would abort with "
              "\"dyld cache '(null)' not loaded: (null)\"" % failures)
        return 1
    print("OK: %d files, every one passes dyld's preflight" % (len(suffixes) + 1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
