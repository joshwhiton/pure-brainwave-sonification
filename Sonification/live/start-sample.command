#!/bin/zsh
# Double-click to hear and see the 2-minute sample, on repeat. No headset needed. Ctrl-C stops it.
cd "${0:A:h}" && { (sleep 2; open http://127.0.0.1:8765/) & exec ../../Shared/.venv/bin/python brainwave.py --source sample --volume 0.3 "$@"; }
