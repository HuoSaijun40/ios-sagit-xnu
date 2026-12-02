#!/usr/bin/env python3
"""Repack the iOS dyld shared cache into a tarball macOS extracts correctly.

    sudo python3 tools/packcache.py <cache dir> <out.tar.zst>

    e.g. sudo python3 tools/packcache.py \
           /Volumes/SystemCryptex/System/Library/Caches/com.apple.dyld \
           out/dyld-cache.tar.zst

<cache dir> must be the directory holding dyld_shared_cache_arm64 plus its 42
subcaches (.01 ... .42, including .27.dylddata / .41.dylddata and
.28.dyldlinkedit / .42.dyldlinkedit).

Why this exists: the first dyld-cache.tar.zst shipped two subcaches as
zero-length files -- .28.dyldlinkedit and .42.dyldlinkedit -- and the device
then died with

    dyld cache '(null)' not loaded: (null)
    Library not loaded: /usr/lib/libSystem.B.dylib

because dyld preads 0x4000 bytes from every subcache during preflight and
discards the reason when that fails.  A tarball written with sparse-file
detection (GNU tar -S, or any tool that stores "hole" entries) is the usual
cause: bsdtar on the macOS runner does not restore those entries, so they land
as empty files.

This packer writes a plain PAX archive through Python's tarfile in streaming
mode, which never emits sparse entries, and then re-reads the archive to prove
every member still has data before you upload it.
"""

import argparse
import os
import subprocess
import sys
import tarfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checkcache  # noqa: E402

ARCNAME = "System/Library/Caches/com.apple.dyld"


def verify_source(cache_dir):
    """Run the same rules dyld will apply; refuse to pack a broken tree."""
    rc = checkcache.main(["checkcache.py", cache_dir])
    return rc == 0


def pack(cache_dir, out_path):
    if os.path.exists(out_path):
        os.unlink(out_path)
    proc = subprocess.Popen(
        ["zstd", "-19", "-T0", "-q", "-f", "-o", out_path, "-"],
        stdin=subprocess.PIPE,
    )
    try:
        with tarfile.open(fileobj=proc.stdin, mode="w|",
                          format=tarfile.PAX_FORMAT) as tf:
            tf.add(cache_dir, arcname=ARCNAME, recursive=True)
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if rc != 0:
        raise SystemExit("zstd failed with status %d" % rc)


def verify_archive(out_path):
    """Every member must be non-empty; a 0-byte subcache is what broke v1."""
    empty = []
    count = 0
    sizes = {}
    proc = subprocess.Popen(["zstd", "-dc", out_path], stdout=subprocess.PIPE)
    with tarfile.open(fileobj=proc.stdout, mode="r|") as tf:
        for member in tf:
            count += 1
            if member.isfile():
                sizes[member.name] = member.size
                if member.size == 0:
                    empty.append(member.name)
    proc.stdout.close()
    proc.wait()

    for name, size in sizes.items():
        if "dyldlinkedit" in name or "dylddata" in name:
            print("  %-70s %d" % (name, size))
    if empty:
        print("\nmembers with no data:")
        for name in empty:
            print("  %s" % name)
        raise SystemExit(
            "archive carries %d empty member(s); the runner would extract them "
            "as 0-byte files again" % len(empty)
        )
    print("  %d members, all non-empty" % count)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cache_dir")
    ap.add_argument("out_path")
    args = ap.parse_args(argv[1:])

    cache_dir = os.path.abspath(args.cache_dir)
    if not os.path.isfile(os.path.join(cache_dir, "dyld_shared_cache_arm64")):
        raise SystemExit("no dyld_shared_cache_arm64 in %s" % cache_dir)

    print("=== source check (dyld's own preflight rules) ===")
    if not verify_source(cache_dir):
        raise SystemExit(
            "source tree already fails dyld's checks; packing it would only "
            "move the bug into the image"
        )

    print("\n=== packing without sparse entries ===")
    pack(cache_dir, args.out_path)
    print("  %s  (%.1f MiB)"
          % (args.out_path, os.path.getsize(args.out_path) / (1 << 20)))

    print("\n=== members inside the archive ===")
    verify_archive(args.out_path)

    print("\nOK: upload %s as the dyld-cache.tar.zst release asset."
          % os.path.basename(args.out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
