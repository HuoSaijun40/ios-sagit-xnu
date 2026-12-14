# Working on ios-sagit-xnu

- Read `NOTES.md` before starting: project goal, hardware facts, the open
  problem, artifact locations and the next concrete action all live there.
- The user switches agents frequently. Update the "State" and "Timeline"
  sections of `NOTES.md` after each milestone and before stopping. Record
  commits, CI run IDs, exact build/boot results and unfinished work. Mark
  observations as observations and guesses as guesses.
- Commit completed changes. Use `gh` for GitHub Actions kernel builds and logs.
  `tools/xnu-cc.py` replays single-file compiles locally before spending a CI
  run (~20 minutes each).
- Device bring-up uses temporary `fastboot boot` images; nothing is flashed to
  the boot partitions. The iOS APFS container goes into the existing `userdata`
  partition and **the GPT is not modified**. Keep bootloaders, recovery, modem,
  persist and the partition backups intact, and confirm each destructive step
  with the user before running it.
- `fastboot flash userdata` erases Android user data. Never run it without an
  explicit instruction from the user in that turn.
- Diagnostics: there is no serial port. A boot ends in a `SAGIT FS[6]` panic
  whose `[ST …]` line is the test report, so keep that line short and make each
  field independently interpretable. Prefer one decisive number over several
  correlated ones.
- Keep device dumps, serial numbers and downloaded Apple artifacts out of git.
