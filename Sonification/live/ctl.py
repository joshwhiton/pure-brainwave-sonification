"""Command a running brainwave.py:  ctl.py quiet | resume | stop | volume 0.5 | demo alpha [seconds]
                              band alpha [recalibrate] | band full
                              solo alpha (only that band, at once, automatic volume)
                              bands alpha theta | bands all (any combination, same volume as before)
                              mute alpha left | unmute alpha left (any bands, and left or right)
                              baseline (sit still for 15 s; then only what rises above it is heard) | baseline off | baseline on
                              artifacts off | light | strong (non-brain artifact reduction)
                              preset p21 (lights off) | preset p1041 (normal) | capture NAME (last 30 s of raw EEG)

Waits for brainwave.py to answer and prints what happened. Exit code 1: refused, or brainwave.py is not running."""
import json, sys, time
from brainwave import ARTIFACTS, BANDS, RUN, SIDES, write_json

args = sys.argv[1:]
if args[:1] in (["quiet"], ["resume"], ["stop"]):
    c = {"do": args[0]}
elif args[:1] == ["volume"] and len(args) == 2:
    c = {"do": "volume", "value": float(args[1])}
elif args[:1] == ["demo"] and len(args) >= 2 and args[1] in BANDS:
    c = {"do": "demo", "band": args[1], "seconds": float(args[2]) if len(args) > 2 else 6}
elif args[:1] == ["preset"] and len(args) == 2:
    c = {"do": "preset", "preset": args[1]}
elif args[:1] == ["capture"] and len(args) == 2 and args[1].replace("-", "").isalnum():
    c = {"do": "capture", "name": args[1]}
elif args[:1] == ["bands"] and len(args) >= 2 and (args[1:] == ["all"] or set(args[1:]) <= set(BANDS)):
    c = {"do": "bands", "bands": args[1:]}
elif args[:1] in (["mute"], ["unmute"]) and len(args) >= 2 and set(args[1:]) <= {*BANDS, *SIDES}:
    c = {"do": args[0], "what": args[1:]}
elif args == ["baseline"] or args in (["baseline", "on"], ["baseline", "off"]):
    c = {"do": "baseline", "to": args[1] if len(args) > 1 else "measure"}
elif args[:1] == ["artifacts"] and len(args) == 2 and args[1] in ARTIFACTS:
    c = {"do": "artifacts", "to": args[1]}
elif args[:1] == ["solo"] and len(args) == 2 and args[1] in BANDS:
    c = {"do": "solo", "band": args[1]}
elif args[:1] == ["band"] and len(args) >= 2 and args[1] in (*BANDS, "full"):
    c = {"do": "band", "band": args[1], "recalibrate": "recalibrate" in args[2:]}
else:
    raise SystemExit(__doc__ + "\nbands: " + " ".join(BANDS) + "\nsides: " + " ".join(SIDES))

try:
    age = time.time() - json.loads((RUN / "status.json").read_text())["time"]
except (OSError, ValueError, KeyError):
    age = float("inf")
if age > 5:
    raise SystemExit("brainwave.py is not running")
c["id"] = time.time_ns()
write_json(RUN / "cmd.json", c)
end = time.time() + 5
while time.time() < end:
    time.sleep(0.05)
    try:
        r = json.loads((RUN / "reply.json").read_text())
    except (OSError, ValueError):
        continue
    if r["id"] == c["id"]:
        print(r["message"])
        sys.exit(0 if r["ok"] else 1)
(RUN / "cmd.json").unlink(missing_ok=True)
raise SystemExit("brainwave.py did not answer within 5 s; it may have stopped")
