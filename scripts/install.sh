#!/usr/bin/env bash
# Install/verify the pi skill suite: requirements first, then discoverability.
#
# What it does:
#   1. Requires pi and reports missing agent package registrations
#   2. Symlinks every suite skill into ~/.agents/skills (pi's standard scanned
#      location), persistent global roles into ~/.agents/, and the
#      spec-driven-development guidance into ~/.agents/docs,
#      retiring only proven suite-owned old links; foreign entries are preserved
#      and conflicts reported — no copies, the repo stays the single source of truth
#   3. Removes the old user-settings `skills` entry for this suite (kept in
#      sync with the ~/.agents/skills mechanism, no double registration)
#   4. Warns when optional deps (jev) are missing
#   5. Runs the deterministic suite lint; --probe adds a headless pi run that
#      asserts the suite skills are actually advertised in pi's system prompt
#
# Idempotent and safe to re-run. Usage:
#   scripts/install.sh [--probe]
#
# NOTE: SpecKit is a per-project toolkit and is intentionally NOT installed
# here; projects that use the pipeline install it themselves.
set -uo pipefail

SUITE_DIR="$(cd "$(dirname "$0")/.." && pwd)"
AGENT_DIR="${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}"
SETTINGS="$AGENT_DIR/settings.json"
SKILLS_DIR="$SUITE_DIR/skills"
AGENTS_SKILLS="$HOME/.agents/skills"
AGENTS_DOCS="$HOME/.agents/docs"
AGENTS_BACKUPS="$HOME/.agents/backups"
SPEC_DRIVEN_GUIDANCE="$SUITE_DIR/docs/best_practices_spec_driven_development.md"

PROBE=0
case "${1:-}" in
  --workflow-prefix)
    { [ "$#" -eq 3 ] || [ "$#" -eq 4 ]; } || { echo "usage: $0 --workflow-prefix NEW_DIRECTORY --allow-network [--global]" >&2; exit 2; }
    shift
    prefix="$1"; shift
    exec "$SUITE_DIR/scripts/install-workflow.sh" --prefix "$prefix" "$@" ;;
  --probe) PROBE=1 ;;
  "") ;;
  *) echo "usage: $0 [--probe]" >&2; exit 2 ;;
esac

info() { printf '==> %s\n' "$*"; }
warn()  { printf 'WARN: %s\n' "$*" >&2; }
fatal() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# ---- 1. Requirements -------------------------------------------------------
command -v pi >/dev/null 2>&1 || fatal "pi not found on PATH — install it first (see https://pi.dev/install)"
PI_VERSION="$(pi --version 2>/dev/null)"
info "pi $PI_VERSION"

command -v python3 >/dev/null 2>&1 || fatal "python3 required (suite scripts and this installer use it)"

# ---- 2. Package registration (actual tool usability is checked in-session) --
installed_pkgs="$(pi list 2>/dev/null)" || fatal "cannot inspect pi package registrations; check pi configuration"
for pkg in pi-subagents pi-ask-user; do
  if printf '%s\n' "$installed_pkgs" | grep -Eq "(^|[^[:alnum:]_-])${pkg}(@[^[:space:]]+)?([[:space:]]|$)"; then
    info "package registration found: $pkg (verify tool usability in session)"
  else
    warn "package registration not found: $pkg — verify the required tool in session; no automatic installation"
  fi
done

# ---- 3. Optional dependencies (warn only) ----------------------------------
if [ ! -d "$AGENTS_SKILLS/jev" ]; then
  warn "'jev' skill not found at $AGENTS_SKILLS/jev — finish-session-jev triage will fall back to manual routing"
fi

# ---- 4. Discoverability via ~/.agents --------------------------------------
mkdir -p "$AGENTS_SKILLS" "$AGENTS_DOCS" "$AGENTS_BACKUPS"
[ -d "$SKILLS_DIR" ] || fatal "suite skills directory missing: $SKILLS_DIR"
[ -f "$SPEC_DRIVEN_GUIDANCE" ] || fatal "spec-driven guidance missing: $SPEC_DRIVEN_GUIDANCE"

python3 "$SUITE_DIR/scripts/install-links.py" \
  "$SKILLS_DIR" "$SPEC_DRIVEN_GUIDANCE" "$AGENTS_SKILLS" "$AGENTS_DOCS" \
  "$AGENTS_BACKUPS" "$SETTINGS" || fatal "skill link migration blocked; conflicting entries were preserved"

# Standard user-agent discovery, the same mechanism used by other user roles.
# Preserve foreign files and dangling links rather than replacing their prompts.
for role in coherence-producer coherence-reviewer; do
  source="$SUITE_DIR/roles/$role.md"
  destination="$HOME/.agents/$role.md"
  [ -f "$source" ] || fatal "suite role missing: $source"
  if [ -L "$destination" ] && [ "$(readlink "$destination")" = "$source" ]; then
    continue
  fi
  if [ -e "$destination" ] || [ -L "$destination" ]; then
    fatal "role installation blocked: preserved conflicting entry $destination; resolve it before installation"
  fi
  ln -s "$source" "$destination" || fatal "cannot link role: $destination"
done

# Global ask_user rules extension (rules text: runtime/pi-extensions/ask-owner-rules.md).
# It replaces the pi-ask-user skill's wider "always ask" guidance, so that skill is
# filtered out of the pi-ask-user package entry; its ask_user tool stays loaded.
ASK_RULES_SOURCE="$SUITE_DIR/runtime/pi-extensions/ask-owner-rules.js"
ASK_RULES_LINK="$AGENT_DIR/extensions/ask-owner-rules.js"
if [ -f "$ASK_RULES_SOURCE" ]; then
  mkdir -p "$AGENT_DIR/extensions"
  if ! { [ -L "$ASK_RULES_LINK" ] && [ "$(readlink "$ASK_RULES_LINK")" = "$ASK_RULES_SOURCE" ]; }; then
    if [ -e "$ASK_RULES_LINK" ] || [ -L "$ASK_RULES_LINK" ]; then
      fatal "ask-owner-rules installation blocked: preserved conflicting entry $ASK_RULES_LINK; remove or relink it, then re-run"
    fi
    ln -s "$ASK_RULES_SOURCE" "$ASK_RULES_LINK" || fatal "cannot link extension: $ASK_RULES_LINK"
  fi
  if [ -f "$SETTINGS" ]; then
    python3 - "$SETTINGS" <<'PY' || fatal "cannot filter the pi-ask-user skill in $SETTINGS; set its package entry to {\"source\": ..., \"skills\": []} manually"
import json, sys
path = sys.argv[1]
with open(path) as f:
    settings = json.load(f)
changed = False
for i, entry in enumerate(settings.get("packages", [])):
    source = entry if isinstance(entry, str) else entry.get("source", "")
    if source.startswith("npm:pi-ask-user") and (isinstance(entry, str) or entry.get("skills") != []):
        settings["packages"][i] = {**({} if isinstance(entry, str) else entry), "source": source, "skills": []}
        changed = True
if changed:
    with open(path, "w") as f:
        json.dump(settings, f, indent=2)
        f.write("\n")
    print("==> filtered the pi-ask-user skill (ask-owner-rules replaces it)")
PY
  fi
else
  warn "ask-owner-rules extension missing: $ASK_RULES_SOURCE — not installed"
fi

# ---- 5. Static validation -----------------------------------------------------
info "running suite lint"
"$SUITE_DIR/scripts/check-skills-lint.sh" || fatal "suite lint failed"

# ---- 6. Optional end-to-end probe --------------------------------------------
if [ "$PROBE" = 1 ]; then
  info "running headless pi probe (one model call)"
  "$SUITE_DIR/scripts/probe-pi-load.sh" || fatal "pi probe failed"
fi

printf '\n==> Done. Global roles: ~/.agents/coherence-producer.md and ~/.agents/coherence-reviewer.md.\n'
printf '==> No project role activation is required. In a fresh Pi session, verify both roles with subagent get.\n'
printf '==> In Paseo, prepare a fresh-session handoff; do not reload or restart the current session automatically.\n'