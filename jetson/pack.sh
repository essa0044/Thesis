#!/usr/bin/env bash
# Pack the results of one stage and show how they get to the laptop. [JETSON]
#   bash jetson/pack.sh stage6a            # ~/nd_results/stage6a -> ~/stage6a_0108_1530.tgz
#   bash jetson/pack.sh stage8 stage5      # several in one file
#   bash jetson/pack.sh                    # what is there
set -euo pipefail
R="${ND_RESULTS:-$HOME/nd_results}"
if [[ $# == 0 ]]; then
  echo "in $R:"; (cd "$R" && du -sh -- */ 2>/dev/null | sed 's/^/  /') || true
  echo "pack one:  bash jetson/pack.sh stage6a"; exit 0
fi
for s in "$@"; do [[ -d "$R/$s" ]] || { echo "there is no $R/$s. There is: $(cd "$R" && ls -d -- */ 2>/dev/null | tr -d / | tr '\n' ' ')"; exit 1; }; done
F="$HOME/$(echo "$*" | tr ' /' '__')_$(date +%m%d_%H%M).tgz"
tar czf "$F" -C "$R" -- "$@"
echo "packed: $F ($(du -h "$F" | cut -f1)), $(tar tzf "$F" | grep -vc '/$') files"
echo
echo "Now on the laptop, in PowerShell (one of these lines; the first over the USB-C cable, the others over the Wi-Fi):"
for ip in $(hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9]+\.' | grep -vE '^(172\.17|127)\.' | sort -t. -k1,1nr | awk '$0=="192.168.55.1"{print "0 " $0; next}{print "1 " $0}' | sort -n | cut -d' ' -f2); do
  echo "  scp $(id -un)@$ip:$F \$HOME\\Downloads"
done
echo "Then drop the file into the chat with Claude. If the chat says it is too big: leave it in Downloads and tell Claude its name."
