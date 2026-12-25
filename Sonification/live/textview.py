"""Print the latest processed-EEG summary from a running brainwave.py (add --watch to repeat)."""
import json, sys, time
from brainwave import RUN

while True:
    s = json.loads((RUN / "status.json").read_text())
    age = time.time() - s["time"]
    if age > 3:
        print(f"STALE: last update {age:.0f} s ago")
    print({k: v for k, v in s.items() if k != "channels"})
    for n, c in (s["channels"] or {}).items():
        print(n, json.dumps(c))
    if "--watch" not in sys.argv:
        break
    sys.stdout.flush()  # show it at once, also through a pipe
    time.sleep(1)
