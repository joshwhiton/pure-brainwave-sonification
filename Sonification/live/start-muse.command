#!/bin/zsh
# Double-click to hear the Muse. Runs in Terminal so macOS can ask for Bluetooth permission.
# Opens the control panel once the headset has connected (--no-visual: no control panel).
cd "${0:A:h}"
[[ " $* " == *" --no-visual "* ]] || (for i in {1..60}; do curl -s -o /dev/null http://127.0.0.1:8765/ && open http://127.0.0.1:8765/ && break; sleep 1; done) &
exec ../../Shared/.venv/bin/python brainwave.py --source muse --volume 0.3 --log "$@"
