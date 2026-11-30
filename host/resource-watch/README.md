# Host resource watcher

Optional, host-specific component. Every 60 s it checks memory, CPU and disk pressure,
finds the Paseo agent responsible, tells that agent with facts (`paseo send`), and at the
critical level only pauses (`SIGSTOP`) the responsible command tree until pressure drops.
It never kills. Full design: [DESIGN.md](DESIGN.md).

`earlyoom` (installed separately by the owner) stays the independent last resort. The
watcher acts earlier and only pauses; earlyoom kills when memory is almost gone.

## Run manually

    python3 host/resource-watch/watcher.py                # loop, real actions
    python3 host/resource-watch/watcher.py --once         # one sample
    python3 host/resource-watch/watcher.py --dry-run --once   # no signals, no sends; log intent

Other flags: `--interval SEC`, `--state-dir DIR`, `--paseo PATH`, `--set NAME=VALUE`.

## Install (owner action; nothing here installs it)

The unit is `resource-watch.service`. Edit `User=`, `Environment=PATH` (must contain the directory of `paseo` and `node`;
systemd's default PATH does not include nvm) and the `ExecStart` path first. `ExecStart`
must point at a retained checkout, not a disposable worktree.
System unit (recommended):

    sudo cp host/resource-watch/resource-watch.service /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now resource-watch

User unit alternative: copy to `~/.config/systemd/user/`, drop `User=`, set
`WantedBy=default.target`, and use `systemctl --user`.

## Uninstall

    sudo systemctl disable --now resource-watch
    sudo rm /etc/systemd/system/resource-watch.service && sudo systemctl daemon-reload

On startup (and stop-then-start) the watcher resumes every paused process in its ledger.
If you stop the unit while a tree is paused, start the watcher once or run
`kill -CONT <pid>` for the PIDs in `pause-ledger.json`.

## Tuning thresholds

Constants sit at the top of `watcher.py` (`MEM_AVAIL_WARN`, `MEM_AVAIL_CRIT`, `MEM_PSI_*`,
`CPU_PSI_*`, `DISK_FREE_*`, `CANDIDATE_*`, ...). Override any numeric constant without
editing the file, e.g. in `ExecStart`:

    watcher.py --set MEM_AVAIL_WARN=3221225472 --set DISK_FREE_WARN=10000000000

Use the decision log to choose values.

## Logs and state

State directory (default `~/.local/state/resource-watch/`):

- `decisions.jsonl` — every decision, one JSON object per line.
- `pause-ledger.json` — currently paused trees.

Owner-channel notices also go to stderr: `journalctl -u resource-watch`.

## Tests

    python3 -m unittest discover -s host/resource-watch/tests
    python3 host/resource-watch/tests/live_synthetic.py  # live, uses real machine readings

The live test starts only its own fake processes and a fake `paseo`; it signals nothing else.
