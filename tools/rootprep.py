#!/usr/bin/env python3
"""Prepare an extracted iOS tree so this port can actually boot it.

    sudo python3 tools/rootprep.py work/root

Everything here is ported from the reference port (ios-sweet, `NOTES.md` and
`tools/sweet-root-tweaks.py` / `tools/mkiosroot.sh`), plus the two items this
port needs on its own.  They are cheap to apply now and very expensive to
discover later, because every round means a fresh 12 GiB rootfs build and a
12 GiB flash.

  hfs helper     /Library/Filesystems/hfs.fs/Contents/Resources/mount_hfs
                 launchd's mount-phase-1 runs `mount -u /`; mount execs a helper
                 for the type statfs("/") reports ("hfs" here).  Without it the
                 task dies before reaching mount(2):
                   mount: exec .../mount_hfs for /: No such file or directory
                   mount: / failed with 72            (72 = EX_OSFILE)

  preboot dir    /private/preboot/<sha384('sagit boot manifest')>/usr/standalone/firmware
                 mount -P 1 bindfs-mounts that path; a missing source is
                 tolerated, but a real empty directory keeps the logs clean and
                 avoids relying on that tolerance.

  keybag         /private/var/keybags/systembag.kb
                 keybagd --init loads the system bag; without it the boot task
                 prints "MKB_INIT: FATAL KEYBAG ERROR" and reboots into
                 recovery.  The ADT side (/defaults/no-effaceable-storage) is
                 already in mkadt_sagit.py.

  logd stores    /private/var/db/{diagnostics,uuidtext}
                 logd checks owner 272 (_logd) and a .migrated marker, else
                 "BUG IN LIBTRACE: Failed to migrate directory".

  containers     /private/var/containers/{Bundle,Data/System,Shared/SystemGroup,Temp}
                 these live on the data volume on a real device, so the rootfs
                 tarball does not carry them.

  launchd.plist  _PanicOnCrash -> _PanicOnCrasX for every job (a crashing
                 daemon must not panic the phone during bring-up) and the
                 CommCenter jobs removed (no baseband, it crash-loops and Setup
                 blocks on its CoreTelephony XPC).

  prefs          DataMigration already done, SpringBoard watchdogs off, Setup
                 skipped, mini-buddy flows off, no cloud-configuration UI.

  audio          VirtualAudio HAL plug-in disabled and MediaToolbox's recorder
                 sub-server off: both crash-loop mediaserverd without a GPU.

  activation     mobileactivationd data ark seeded as Activated.

Idempotent, and tolerant: an optional path that is missing is reported and
skipped instead of failing the build.  Run it as root; it writes root- and
mobile-owned files.
"""
import base64
import glob
import os
import plistlib
import re
import shutil
import stat
import sys

BUILD = '20H392'
VERSION = '16.7.16'
ROOT_UID = 0
MOBILE = 501
LOGD = 272
BUNDLE_UID = 33

HELPER_DIR = 'Library/Filesystems/hfs.fs/Contents/Resources'
LAUNCHD_PLIST = 'System/Library/xpc/launchd.plist'
KEYBAG = 'private/var/keybags/systembag.kb'
KEYBAG_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
    '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
    '<plist version="1.0"><dict><key>KeyBagKeys</key><data>%s</data></dict></plist>\n'
) % base64.b64encode(b'SAGIT').decode()

problems = []


def chown(path, uid, gid):
    """os.chown is POSIX-only and needs root; never let it break the build."""
    if not hasattr(os, 'chown'):
        return
    try:
        os.chown(path, uid, gid)
    except PermissionError:
        warn('cannot chown %s to %d:%d (not root?)'
             % (os.path.relpath(path, ROOT), uid, gid))


def note(msg):
    print('  ' + msg)


def warn(msg):
    print('::warning::' + msg)
    problems.append(msg)


def p(*parts):
    return os.path.join(ROOT, *parts)


def ensure_dir(path, uid=ROOT_UID, gid=None, mode=0o755):
    if os.path.isdir(path):
        return False
    os.makedirs(path, exist_ok=True)
    chown(path, uid, uid if gid is None else gid)
    os.chmod(path, mode)
    note('mkdir %s (%d:%d %04o)' % (os.path.relpath(path, ROOT), uid,
                                    uid if gid is None else gid, mode))
    return True


def write_file(path, data, uid=ROOT_UID, gid=None, mode=0o644):
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    chown(path, uid, uid if gid is None else gid)
    os.chmod(path, mode)
    note('write %s (%d:%d %04o)' % (os.path.relpath(path, ROOT), uid,
                                    uid if gid is None else gid, mode))


# ---------------------------------------------------------------- hfs helper
def boot_manifest_hex():
    """The preboot directory name is the hex of the ADT's boot-manifest-hash."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          '..', 'mkadt_sagit.py')
    seed = b'sagit boot manifest'
    try:
        with open(script, 'r', encoding='utf-8', errors='replace') as f:
            m = re.search(r"BOOT_MANIFEST_HASH = hashlib\.sha384\(b'([^']*)'\)",
                          f.read())
        if m:
            seed = m.group(1).encode()
    except OSError:
        pass
    import hashlib
    return hashlib.sha384(seed).hexdigest().upper()


def find_helper():
    hits = []
    for top in ('Library', 'System/Library', 'usr', 'bin', 'sbin'):
        base = p(top)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            if os.path.relpath(dirpath, base).count(os.sep) > 4:
                dirnames[:] = []
                continue
            if 'mount_hfs' in filenames:
                cand = os.path.join(dirpath, 'mount_hfs')
                if os.path.isfile(cand) and os.path.getsize(cand) > 0:
                    hits.append(cand)
    return hits


def hfs_helper():
    print('== hfs mount helper ==')
    lib = p('Library')
    if os.path.exists(lib) and not os.path.isdir(lib) and not os.path.islink(lib):
        warn('Library is a %d-byte file, not a directory; replacing it'
             % os.path.getsize(lib))
        os.unlink(lib)
    ensure_dir(p('Library'))
    # Drop the bundle first: an extractor-recreated zero-byte placeholder or a
    # broken symlink would shadow whatever we put there.
    bundle = p('Library/Filesystems/hfs.fs')
    if os.path.lexists(bundle):
        if os.path.isdir(bundle) and not os.path.islink(bundle):
            helper = os.path.join(bundle, 'Contents/Resources/mount_hfs')
            if os.path.isfile(helper) and os.path.getsize(helper) > 0:
                note('tree already has a usable helper: %s'
                     % os.path.relpath(helper, ROOT))
                return
        shutil.rmtree(bundle) if os.path.isdir(bundle) and not os.path.islink(bundle) \
            else os.unlink(bundle)
    ensure_dir(p(HELPER_DIR))
    hits = find_helper()
    target = p(HELPER_DIR, 'mount_hfs')
    if hits:
        note('using helper from %s' % os.path.relpath(hits[0], ROOT))
        shutil.copyfile(hits[0], target)
        chown(target, ROOT_UID, ROOT_UID)
        os.chmod(target, 0o755)
    else:
        true_path = '/usr/bin/true'
        if not os.path.exists(p('usr/bin/true')):
            if os.path.exists(p('bin/true')):
                true_path = '/bin/true'
            else:
                warn('no mount_hfs in the tree and no /usr/bin/true to stand in')
                return
        warn('no mount_hfs anywhere in the tree; linking %s (remount of an '
             'already-mounted root only needs a helper that exits 0)' % true_path)
        if os.path.lexists(target):
            os.unlink(target)
        try:
            os.symlink(true_path, target)
        except OSError:
            # Some hosts/filesystems refuse symlinks; a copy of the same binary
            # does the job and keeps the image self-contained.
            src = p(true_path.lstrip('/'))
            if not os.path.isfile(src):
                warn('cannot create the helper (symlink refused and %s missing)'
                     % true_path)
                return
            shutil.copyfile(src, target)
            chown(target, ROOT_UID, ROOT_UID)
            os.chmod(target, 0o755)
            note('symlink refused; copied %s instead' % true_path)
    note('installed %s' % os.path.relpath(target, ROOT))


def preboot_dir():
    print('== preboot firmware mount point ==')
    hexname = boot_manifest_hex()
    note('boot-manifest-hash = %s' % hexname)
    ensure_dir(p('private'))
    ensure_dir(p('private/preboot'))
    ensure_dir(p('private/preboot', hexname))
    ensure_dir(p('private/preboot', hexname, 'usr'))
    ensure_dir(p('private/preboot', hexname, 'usr/standalone'))
    ensure_dir(p('private/preboot', hexname, 'usr/standalone/firmware'))
    # The bindfs mount's *target* has to exist too; mount(8) creates it on a
    # real device, but creating it here keeps the mount from failing when the
    # source is the empty directory above.
    ensure_dir(p('usr/standalone'))
    ensure_dir(p('usr/standalone/firmware'))


# -------------------------------------------------------------------- keybag
def keybag():
    print('== system keybag ==')
    ensure_dir(p('private/var'), mode=0o755)
    ensure_dir(p('private/var/keybags'), mode=0o700)
    write_file(p(KEYBAG), KEYBAG_XML, mode=0o600)


# ----------------------------------------------------------------- logd dirs
def logd_stores():
    print('== logd stores ==')
    db = p('private/var/db')
    ensure_dir(db)
    for rel, mode in (('diagnostics', 0o751), ('uuidtext', 0o755),
                      ('diagnostics/timesync', 0o755)):
        d = os.path.join(db, rel)
        ensure_dir(d, LOGD, LOGD, mode)
        write_file(os.path.join(d, '.migrated'), b'', LOGD, LOGD, 0o644)


# ---------------------------------------------------------------- containers
def containers():
    print('== data-volume container roots ==')
    base = p('private/var/containers')
    for sub, uid in (('Bundle', BUNDLE_UID), ('Data/System', ROOT_UID),
                     ('Shared/SystemGroup', ROOT_UID), ('Temp', ROOT_UID)):
        ensure_dir(os.path.join(base, sub), uid, uid, 0o755)


# ------------------------------------------------------------- launchd plist
def launchd():
    print('== launchd.plist ==')
    path = p(LAUNCHD_PLIST)
    if not os.path.isfile(path):
        warn('%s is not in this tree; skipped (daemon crashes will panic)'
             % LAUNCHD_PLIST)
        return
    st = os.stat(path)
    with open(path, 'rb') as f:
        data = plistlib.load(f)
    jobs = data.get('LaunchDaemons', {})
    renamed = 0
    for job in jobs.values():
        if '_PanicOnCrash' in job:
            job['_PanicOnCrasX'] = job.pop('_PanicOnCrash')
            renamed += 1
    removed = [k for k, j in jobs.items() if j.get('Label') == 'com.apple.CommCenter']
    for k in removed:
        del jobs[k]
    with open(path, 'wb') as f:
        plistlib.dump(data, f, fmt=plistlib.FMT_BINARY)
    chown(path, st.st_uid, st.st_gid)
    os.chmod(path, st.st_mode & 0o7777)
    note('_PanicOnCrash renamed on %d job(s), %d CommCenter job(s) removed'
         % (renamed, len(removed)))


# ---------------------------------------------------------------------- prefs
def merge_pref(name, values):
    path = p('private/var/mobile/Library/Preferences', name + '.plist')
    ensure_dir(p('private/var/mobile/Library/Preferences'), MOBILE, MOBILE, 0o755)
    data = {}
    if os.path.exists(path):
        with open(path, 'rb') as f:
            data = plistlib.load(f)
    data.update(values)
    with open(path, 'wb') as f:
        plistlib.dump(data, f, fmt=plistlib.FMT_BINARY)
    chown(path, MOBILE, MOBILE)
    os.chmod(path, 0o600)
    note('pref %s: %s' % (name, ', '.join(sorted(values))))


def prefs():
    print('== mobile preferences ==')
    merge_pref('com.apple.migration', {
        'LastSystemVersion': BUILD,
        'DMUserDataDisposition': {'SyntheticDidUpgrade': False,
                                  'buildVersion': BUILD},
    })
    merge_pref('com.apple.springboard', {
        'BKNoWatchdogs': True,
        'FBLaunchWatchdogExceptions': {'com.apple.purplebuddy': 100.0},
        'MCForceShowCloudConfigurationUI': False,
    })
    merge_pref('com.apple.purplebuddy', {
        'SetupDone': True,
        'SetupFinishedAllSteps': True,
        'SetupVersion': 11,
        'daemonizeNeedsToRun': False,
    })
    merge_pref('com.apple.purplebuddy.notbackedup', {
        k: False for k in ('ShouldRunDiagnosticsMiniBuddy', 'ShouldRunHSA2MiniBuddy',
                           'ShouldRunKeychainSyncMiniBuddy', 'ShouldRunMesaMiniBuddy',
                           'ShouldRunPaymentMiniBuddy', 'ShouldRunStandardMiniBuddy',
                           'SilentICDPUpgrade')
    })
    merge_pref('com.apple.managedconfiguration.notbackedup', {
        'LockdownActivationIndicatesCloudConfigurationAvailable': False,
    })


# ---------------------------------------------------------------------- audio
def audio():
    print('== audio ==')
    src = p('Library/Audio/Plug-Ins/HAL/VirtualAudio.plugin')
    if os.path.exists(src):
        dst_dir = p('Library/Audio/Plug-Ins/HAL.disabled')
        ensure_dir(dst_dir)
        shutil.move(src, os.path.join(dst_dir, 'VirtualAudio.plugin'))
        note('VirtualAudio.plugin disabled')
    hits = glob.glob(p('System/Library/Frameworks/MediaToolbox.framework/**'
                       '/SubServerConfiguration.plist'), recursive=True)
    for conf in hits:
        st = os.stat(conf)
        with open(conf, 'rb') as f:
            data = plistlib.load(f)
        data['StartRecorderServer'] = False
        with open(conf, 'wb') as f:
            plistlib.dump(data, f, fmt=plistlib.FMT_XML)
        chown(conf, st.st_uid, st.st_gid)
        os.chmod(conf, st.st_mode & 0o7777)
        note('StartRecorderServer off in %s' % os.path.relpath(conf, ROOT))
    if not hits:
        note('no MediaToolbox SubServerConfiguration.plist in this tree')


# ----------------------------------------------------------------- activation
def activation():
    print('== mobileactivationd data ark ==')
    hits = glob.glob(p('private/var/containers/Data/System', '*',
                       '.com.apple.mobile_container_manager.metadata.plist'))
    target = None
    for meta in hits:
        try:
            with open(meta, 'rb') as f:
                m = plistlib.load(f)
        except Exception:
            continue
        if m.get('MCMMetadataIdentifier') == 'com.apple.mobileactivationd':
            target = os.path.dirname(meta)
            break
    if target is None:
        warn('no com.apple.mobileactivationd container in the image; data ark '
             'skipped (activation may fall back to its own defaults)')
        return
    d = os.path.join(target, 'Library/internal')
    ensure_dir(d, MOBILE, MOBILE)
    path = os.path.join(d, 'data_ark.plist')
    plistlib.dump({
        '-ActivationState': 'Activated',
        '-BrickState': False,
        '-BuildVersion': BUILD,
        '-ProductVersion': VERSION,
        '-DataMigrationCompleted': True,
        '-PreSydroDataMigrationCompleted': True,
    }, open(path, 'wb'), fmt=plistlib.FMT_BINARY)
    chown(path, MOBILE, MOBILE)
    os.chmod(path, 0o600)
    note('data ark written to %s' % os.path.relpath(path, ROOT))


def report():
    print('== tree report ==')
    for rel in ('Library', 'Library/Filesystems', 'etc/fstab', LAUNCHD_PLIST,
                'private/preboot', 'private/var/keybags', 'sbin/launchd',
                'usr/lib/dyld'):
        path = p(rel)
        if os.path.islink(path):
            note('%-34s -> %s' % (rel, os.readlink(path)))
        elif os.path.isdir(path):
            note('%-34s directory' % rel)
        elif os.path.exists(path):
            note('%-34s %d bytes' % (rel, os.path.getsize(path)))
        else:
            note('%-34s MISSING' % rel)
    fstab = p('etc/fstab')
    if os.path.isfile(fstab):
        with open(fstab, 'r', errors='replace') as f:
            for line in f.read().splitlines():
                note('fstab| %s' % line)


def main(argv):
    global ROOT
    if len(argv) != 2:
        raise SystemExit(__doc__)
    ROOT = os.path.abspath(argv[1])
    if not os.path.isdir(p('System')):
        raise SystemExit('%s does not look like an iOS root (no System/)' % ROOT)
    print('root: %s' % ROOT)
    report()
    hfs_helper()
    preboot_dir()
    keybag()
    logd_stores()
    containers()
    launchd()
    prefs()
    audio()
    activation()
    print()
    if problems:
        print('%d warning(s):' % len(problems))
        for w in problems:
            print('  - ' + w)
    else:
        print('all rootfs preparation applied cleanly')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
