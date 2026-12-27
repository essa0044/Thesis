#!/usr/bin/env bash
# Once, before the first flight. [JETSON]
#   bash jetson/setup_flight.sh            # asks for the sudo password
#   bash jetson/setup_flight.sh --check    # only looks
# 1. Wi-Fi: the flight program may switch the Wi-Fi off and on without a password (fly_mission.py --wifi-off), nothing else. Undo: sudo rm /etc/sudoers.d/nd-wifi
# 2. The Pixhawk's USB port: your user may open it, and Linux does not take it for a modem.
# 3. pyulog, to read PX4's own flight logs (scripts/px4_logs.py, scripts/analyze_ulog.py).
set -uo pipefail
ROOT="${ND_ROOT:-}"   # tests
WHO="${USER:-$(id -un)}"
RULE="$ROOT/etc/sudoers.d/nd-wifi"
LINE="$WHO ALL=(root) NOPASSWD: /usr/bin/nmcli radio wifi on, /usr/bin/nmcli radio wifi off"
VENV="${ND_VENV:-$HOME/nd_venv}"
CHECK=0; [[ "${1:-}" == --check ]] && CHECK=1
[[ "$WHO" != root ]] || { echo "run it as your normal user, without sudo (it asks for the password where it needs it)"; exit 2; }
BAD=0
ok()   { echo "  ok    $*"; }
todo() { echo "  TODO  $*"; BAD=1; }

if sudo -n -l /usr/bin/nmcli radio wifi off >/dev/null 2>&1 && sudo -n -l /usr/bin/nmcli radio wifi on >/dev/null 2>&1; then ok "the Wi-Fi may be switched without a password"
elif [[ $CHECK == 1 ]]; then todo "the Wi-Fi cannot be switched without a password: bash jetson/setup_flight.sh"
else
  T=$(mktemp) && printf '%s\n' "$LINE" > "$T"
  # a broken file in sudoers.d can lock everybody out of sudo: checked before it goes there
  if sudo visudo -cf "$T" >/dev/null && sudo install -m 0440 -o root -g root "$T" "$RULE"; then ok "the Wi-Fi may be switched without a password from now on ($RULE)"
  else todo "the rule for the Wi-Fi could not be written: flights go on with the Wi-Fi on, or switch it off by hand (sudo nmcli radio wifi off)"; fi
  rm -f "$T"
fi

if id -nG "$WHO" | grep -qw dialout; then ok "you may open the Pixhawk's port (group dialout)"
elif [[ $CHECK == 1 ]]; then todo "you may not open the Pixhawk's port: bash jetson/setup_flight.sh"
else sudo usermod -aG dialout "$WHO" && todo "log out and in again: then you may open the Pixhawk's port"; fi
if ! systemctl is-active --quiet ModemManager 2>/dev/null; then ok "ModemManager is off"
elif [[ $CHECK == 1 ]]; then todo "ModemManager runs and would talk to the Pixhawk: bash jetson/setup_flight.sh"
else sudo systemctl mask --now ModemManager >/dev/null 2>&1 && ok "ModemManager switched off (it takes the Pixhawk for a modem)"; fi

if "$VENV/bin/python" -c "import pyulog" 2>/dev/null; then ok "pyulog"
elif [[ $CHECK == 1 ]]; then todo "pyulog is missing: bash jetson/setup_flight.sh (needs the internet)"
elif "$VENV/bin/python" -m pip install -q pyulog; then ok "pyulog installed"
else todo "pyulog could not be installed (internet?). Only needed to read PX4's logs on the Jetson"; fi
[[ $BAD == 0 ]] && echo "READY for flights." || echo "See TODO above."
exit $BAD
