# Host resource watcher — approved design

Owner-approved 2026-11-30. Optional, host-specific component: it protects one machine
that runs many Paseo agents from CPU, memory and disk exhaustion. It is not a portable
global skill and installs nothing by itself.

## Purpose

Agents do not see that their commands exhaust the machine. The watcher detects pressure
early, attributes it to the responsible Paseo agent, tells that agent with facts, and,
at the critical level only, pauses the responsible command tree until pressure drops.
`earlyoom` (installed separately by the owner) remains the independent last resort.

## Loop (every 60 s)

1. System state: `MemAvailable`, swap, `/proc/pressure/{memory,cpu}` `avg60`,
   free bytes and inodes on `/`.
2. Process table from `/proc`: pid, ppid, RSS, CPU-time delta since last sample,
   start time, command. Attribute each process to its nearest `pi`/`claude` ancestor,
   take that ancestor's cwd, and map cwd to a Paseo agent ID using `paseo ls --json`
   (fields `id`, `cwd`; `cwd` may start with `~`; cache the mapping).
3. Level (initial values; constants in one place so they can be tuned from logs):

   | | Warning | Critical |
   |---|---|---|
   | Memory | MemAvailable < 1 GiB or memory PSI full avg60 > 10% | MemAvailable < 0.5 GiB or memory PSI full avg60 > 30% |
   | CPU | CPU PSI some avg60 > 60% for 3 consecutive samples | > 85% for 3 consecutive samples |
   | Disk | free < 8 GB | free < 3 GB; emergency: free < 1 GB |

## Selection (CPU/memory)

- Unit = the *tool command tree*: a direct child of a `pi`/`claude` agent process plus its
  descendants. Never select or signal `pi`, `claude`, the Paseo daemon, PID 1,
  kernel threads, or processes without an agent ancestor.
- Candidates = trees using ≥ 10% of RAM, or ≥ 1 core sustained, or a growing leak
  (RSS grew ≥ 300 MB over the last 10 samples) regardless of age.
- Select the newest candidate (latest start time). Long-running work is protected.
- Unattributed heavy processes (e.g. not under an agent): notify the owner channel
  (log + stderr/journal) only; never pause.

## Actions

- **Warning:** `paseo send --behavior steer --no-wait <agentId> --prompt-file <file>`.
- **Critical:** `SIGSTOP` the selected tree, record it in a persisted pause ledger, notify.
  `SIGCONT` when the level returns to normal, or after 5 minutes maximum. If still
  critical after resume, select the next candidate.
- **Disk:** notify only, never pause. Every 10 minutes snapshot sizes of
  `~/.paseo/worktrees/*` and known caches; attribute to the worktree that grew and map to
  its agent by cwd. If none clearly grew, notify the owner channel only.
  **Emergency (free < 1 GB):** check at once when the level is reached (no wait for the
  10-minute interval). Send an `URGENT: DISK ALMOST FULL` message to each agent whose worktree
  grew; if none grew, send it to every Paseo agent. Repeat every 10 minutes while the level
  stays. Always write an owner-channel line. Still notify only: nothing is paused or deleted.
- **No repetition:** notify a target again only when its state changes (warning → critical,
  paused → resumed/resolved, or a different tree is selected). 10-minute cooldown backstop.
  No snooze command.
- **Message content:** facts (command, PID, RSS/CPU, age, trigger and threshold), what
  happens next ("no further warning unless the level becomes critical; at critical this
  process is paused and resumed automatically"), and a concrete suggestion (fewer parallel
  jobs, stop dev servers/headless browsers, smaller test subsets). One short resolved/resumed
  message when the problem clears.

## Failure handling

- Paseo unreachable or `paseo send` fails: log, and resume any paused tree (never keep a
  process paused while no one can be told).
- On startup: `SIGCONT` every PID in the pause ledger that still exists with the same start time.
- Every decision is appended to a JSONL log.
- Watcher crash: systemd `Restart=on-failure`.

## Out of scope

Per-agent cgroup limits, LLM diagnostic agents, automatic disk cleanup, kill actions.
Installing or enabling the unit on the host needs separate owner authorization.

## Layout

- `host/resource-watch/watcher.py` — standard-library-only Python 3.
- `host/resource-watch/tests/` — unit tests with fixture process tables, fake `paseo`,
  fake signal sender.
- `host/resource-watch/resource-watch.service` — systemd unit (not installed by tasks).
- `host/resource-watch/README.md` — run, install, tune, uninstall.
