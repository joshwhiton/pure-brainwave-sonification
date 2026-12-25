# For agents

This program turns live EEG into sound so a person can hear their own brainwaves. `README.md` explains it to people. This file is how you help
someone during a session.

## How a session works

`Sonification/live/brainwave.py` runs the whole time: it reads the headset or a recording and makes the sound. You don't touch the audio. You read
the signal with `textview.py` and send commands with `ctl.py`.

1. **The person starts it** by opening `Sonification/live/start-muse.command` in Finder. macOS blocks Bluetooth for programs an agent starts.
   You can start a recording yourself, but tell them first, because it makes sound. Keep `--volume` at 0.3 or lower to begin with.
2. **You run commands from `Sonification/live/`.** Use the full path to Python every time; an activated environment may not last between your commands:

```bash
../../Shared/.venv/bin/python textview.py                 # the signal and all controls, right now
../../Shared/.venv/bin/python ctl.py quiet                # or: resume, stop, volume 0.2
../../Shared/.venv/bin/python ctl.py bands alpha theta    # any combination; "bands all" brings everything back
../../Shared/.venv/bin/python ctl.py mute left            # or: unmute; any bands, and left or right
../../Shared/.venv/bin/python ctl.py baseline             # 15 clean seconds of silent rest, then only what rises above it; "baseline off"
../../Shared/.venv/bin/python ctl.py artifacts strong     # silence more blinks, movement and muscle; or light (the default), off
../../Shared/.venv/bin/python ctl.py solo alpha           # one band, automatic volume: good for hearing a weak band
../../Shared/.venv/bin/python ctl.py band alpha           # one band, fixed volume, so more alpha is louder; first 20 clean seconds in silence
../../Shared/.venv/bin/python ctl.py band full recalibrate   # everything again, and set the volume again
../../Shared/.venv/bin/python ctl.py demo alpha 6         # 6 seconds of made-up alpha, to show what it sounds like
../../Shared/.venv/bin/python ctl.py capture eyes-closed  # save the last 30 seconds of raw EEG
```

`ctl.py` prints what happened, and exits 1 if the command was refused or nothing is running. With no arguments it lists every command.
The person can use the same controls in the control panel at http://127.0.0.1:8765/, so look at `controls` in `textview.py` before assuming what is playing.

## Reading the signal

- `STALE` or `no signal from headset`: don't interpret anything. Sort out the headset first.
- `flags` (blink or movement, possible muscle, mains hum, flat) and `rejected_pct`: a flagged channel isn't telling you about the brain.
  Jaw and forehead muscle look like beta and gamma. Eye movement looks like delta.
- `db_vs_recent_normal` compares with the last minute of clean signal. It says more than `share_pct`.
- A constant tone is usually electrical, not brain. Ask them to unplug the laptop's charger first.
- One reading is noise. Watch for several seconds before saying something changed, compare it with a rest period, repeat it, and say how sure you are.
- You can't hear the sound. Ask what they hear, and don't describe it as if you heard it.

## Ground rules

- **Never guess about a person's brain, health or mood** from these numbers. This is for exploring, not a medical device. Don't give medical advice.
- **No fake feedback.** `demo` is made up, so say so each time you use it.
- **Recordings are personal.** They stay in `Sonification/live/sessions/`. Don't commit, upload or send them anywhere unless the person asks.
  If you run on a cloud model, the numbers you read are sent to that service.
- **Speak little during a session,** especially with their eyes closed. Tell them before any silence, such as while `baseline` measures.
- **Don't change the code during a session.** `engine.py` and `brainwave.py` need a restart to pick up changes.
- Ask before adding a dependency. Installed versions are fixed and checked by hash.

## Changing the code

- `Sonification/live/engine.py` is the sound, `brainwave.py` the program, `visualizations/spectrogram.html` the control panel, and `Shared/sources.py` the inputs.
- Keep the sound faithful: no scales, added notes or effects. If something isn't literal, say so in the README.
- Test without sound or a headset. Run only one at a time, and check `textview.py` first in case a session is live:

```bash
../../Shared/.venv/bin/python brainwave.py --source sample --no-audio --duration 20       # the included recording
../../Shared/.venv/bin/python brainwave.py --source simulated --no-audio --duration 20    # made-up EEG: 10 Hz alpha, about 10 s on, 10 s off
../../Shared/.venv/bin/python brainwave.py --source synthetic --no-audio --duration 20    # through the headset reader; needs ./setup.sh muse
```
