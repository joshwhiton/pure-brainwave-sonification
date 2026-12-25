#!/bin/zsh
# ./setup.sh        what you need to play recordings
# ./setup.sh muse   also the headset reader
# Everything goes inside this folder. Versions are fixed and checked by hash; nothing is built from source.
set -euo pipefail
cd "${0:A:h}/Shared"
[[ "$(uname -sm)" == "Darwin arm64" ]] || { print -u2 "This needs a Mac with Apple silicon."; exit 1 }
PY="$(command -v python3.12)" || { print -u2 "Python 3.12 not found. Try: brew install python@3.12"; exit 1 }
get() { "$1/bin/python" -m pip install -q --disable-pip-version-check --no-deps --only-binary=:all: --require-hashes -r "$2" }
[[ -d .venv ]] || "$PY" -m venv .venv
get .venv requirements.lock.txt
if [[ "${1:-}" == muse ]]; then
  [[ -d reader/.venv ]] || "$PY" -m venv reader/.venv
  get reader/.venv reader/requirements.lock.txt
fi
print "Ready."
