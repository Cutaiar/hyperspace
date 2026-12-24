#!/bin/bash

# Required parameters:
# @raycast.schemaVersion 1
# @raycast.title Hyperspace
# @raycast.mode silent

# Optional parameters:
# @raycast.icon ⬛
# @raycast.packageName Hyperspace
# @raycast.argument1 { "type": "dropdown", "placeholder": "Mode", "optional": true, "data": [{ "title": "Rig (projector)", "value": "rig" }, { "title": "Laptop (one screen)", "value": "laptop" }] }

# Documentation:
# @raycast.description Launch the Hyperspace render + control windows. Focuses the existing instance if one is already running.
# @raycast.author Dillon Cutaiar

# The app, in one command from Raycast. See README.md next to this file.

# Where the app is: the sibling of this script's own directory when Raycast
# reads the repo copy (symlinks resolved), else the usual checkout.
SELF="$0"
while [ -L "$SELF" ]; do
  TARGET="$(readlink "$SELF")" || exit 1
  case "$TARGET" in
    /*) SELF="$TARGET" ;;            # absolute
    *) SELF="$(dirname "$SELF")/$TARGET" ;;   # relative to the link, not to $PWD
  esac
done
# -P, so the sibling is found beside the real directory and not beside an
# alias a link climbed out of.
HERE="$(cd -P "$(dirname "$SELF")" && pwd)"
REPO="$HERE/../hyperspace-python"
[ -d "$REPO" ] || REPO="$HOME/Dev/hyperspace/hyperspace-python"

# Raycast runs scripts with a bare PATH, so uv is looked for where it installs:
# an explicit UV from the environment first, then Homebrew, then uv's own
# installer, and the PATH last in case it does hold it.
if [ -z "$UV" ]; then
  for CANDIDATE in /opt/homebrew/bin/uv /usr/local/bin/uv "$HOME/.local/bin/uv" "$(command -v uv 2>/dev/null)"; do
    if [ -n "$CANDIDATE" ] && [ -x "$CANDIDATE" ]; then UV="$CANDIDATE"; break; fi
  done
fi
LOG="$HOME/Hyperspace/launch.log"

# Already up? Bring it forward rather than starting a second process. The app
# names its own process Hyperspace, or Hyperspace Engine where its app bundles
# are built (the panel is then the one named Hyperspace); until it has, a few
# seconds into a launch, it is still python running bin/hyperspace. That pattern is bracketed so that
# it matches the app's command line and not the pgrep of a second press racing
# this one.
PID=$(pgrep -x "Hyperspace Engine" | head -1)
[ -n "$PID" ] || PID=$(pgrep -x Hyperspace | head -1)
[ -n "$PID" ] || PID=$(pgrep -f "[b]in/hyperspace" | head -1)
if [ -n "$PID" ]; then
  # The app fronts itself when it gets SIGURG: an activation asked for from
  # here, a background process, is refused by macOS, and System Events needs an
  # Automation permission. A build without the handler ignores the signal.
  # lsappinfo reads the frontmost app with no permission; activation takes a
  # moment to land, so it is polled for up to about 1.5 seconds.
  mkdir -p "$(dirname "$LOG")"
  kill -URG "$PID" 2>>"$LOG"
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    FRONT=$(lsappinfo info -only pid "$(lsappinfo front)" 2>>"$LOG" | sed 's/.*=//')
    [ "$FRONT" = "$PID" ] && break
    sleep 0.1
  done
  echo "focus pid $PID: frontmost is pid ${FRONT:-unknown}" >> "$LOG"
  # Silent mode shows the last line printed, so a focus that worked prints
  # nothing: the app coming forward is the answer.
  if [ "$FRONT" != "$PID" ]; then
    echo "Hyperspace is running; could not bring it forward (see $LOG)"
  fi
  exit 0
fi

# These exit 0: silent mode shows a script's last line only when it succeeds,
# and replaces it with a generic failure toast on any other status.
[ -x "$UV" ] || { echo "uv not found — brew install uv, or set UV to its path"; exit 0; }
[ -d "$REPO" ] || { echo "Repo not found at $REPO"; exit 0; }

ARGS=()
[ "$1" = "laptop" ] && ARGS+=(--laptop)

mkdir -p "$(dirname "$LOG")"
echo "--- $(date '+%Y-%m-%d %H:%M:%S') start ${ARGS[*]:-(rig)} ---" >> "$LOG"

# Pull main first, so the launch runs the latest code. Only when the checkout
# is on main, so a pull never merges main into some other branch. A pull that
# fails (offline, diverged) is logged and the launch goes ahead on what is
# there. GIT_TERMINAL_PROMPT=0 stops git from waiting on a prompt with no tty.
if [ "$(git -C "$REPO" branch --show-current 2>/dev/null)" = "main" ]; then
  echo "Pulling main..." >> "$LOG"
  GIT_TERMINAL_PROMPT=0 git -C "$REPO" pull --ff-only origin main >> "$LOG" 2>&1 \
    || echo "git pull of main failed; launching the current checkout" >> "$LOG"
else
  echo "Checkout is not on main; not pulling" >> "$LOG"
fi

# Detached: Raycast would otherwise sit waiting on the app's whole run.
cd "$REPO" || exit 1
nohup "$UV" run hyperspace "${ARGS[@]}" >> "$LOG" 2>&1 &
disown

echo "Hyperspace starting${ARGS[*]:+ (laptop)}"
