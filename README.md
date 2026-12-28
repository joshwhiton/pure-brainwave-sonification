# Pure Brainwave Sonification

This codebase plays the EEG spectrum itself, raised four octaves into hearing range, in [near real time](#latency). "Pure" means the sound is made only from your EEG. Nothing is tuned to a scale, and no notes, chimes, noise or effects are added.

You can try it without a headset: a 2-minute recording of real EEG is included.

![The spectrogram: a glowing landscape of ridges, left forehead on the left and right on the right, with live frequencies such as 4.8 Hz on the tallest peaks](images/visualizer.png)

*The live spectrogram plays your brainwaves from a live device or recording. Many controls are accessible too from the visualizer interface.*

## How it works & How it's different

For each EEG site, at least 64 times a second:

1. **Filter.** 1-45 Hz bandpass, with notches at 50 and 60 Hz for mains hum.
2. **Check for artifacts.** If the last second swings too far, that side goes silent.
3. **Analyze.** An FFT of the last second, with a Hann window. On its own this gives 1 Hz steps.
4. **Refine.** Frequency reassignment: a second FFT, using the derivative of the window, gives the instantaneous frequency at every step, so a frequency can fall anywhere between them.
5. **Play.** Every step from 1 to 45 Hz drives a sine at 16 times its instantaneous frequency, as loud as it measured, and phase-locked to the EEG.

EEG is usually grouped into five bands (delta, theta, alpha, beta, gamma). Audio neurofeedback then typically assigns a tone, chime, or sound to each. Our code skips the bands and plays the frequencies themselves. There is no score, reward or target, but it can still be used for training bands like alpha and beta up or down just by isolating that band and listening, or using the baseline feature to only sonify detected levels above the baseline.

Four octaves up means 16 times the frequency, so 1-45 Hz in the EEG is heard at 16-720 Hz:

| EEG signal | What you hear | Usual band name |
|---|---|---|
| 1-4 Hz | 16-64 Hz, deep rumble; needs headphones | delta |
| 4-8 Hz | 64-128 Hz, bass | theta |
| 8-13 Hz | 128-208 Hz, about the pitch of a speaking voice | alpha |
| 13-30 Hz | 208-480 Hz, around middle C and up | beta |
| 30-45 Hz | 480-720 Hz, the highest tones | gamma |

To shift by a different amount, use `--octaves`, for example `--octaves 5`.

## History

In 2014, Josh Whiton ([@joshwhiton](https://x.com/joshwhiton)) began exploring EEG neurofeedback systems, from consumer devices to state-of-the-art, high-end, week-long lab experiences. After a bunch of years, Josh realized that all the systems he tried worked similarly in that they assigned arbitrary tones or "rewards" to different EEG bands. He began to wonder, why couldn't he just hear his individual brainwaves more directly?

The idea to move the EEG frequencies into the audible spectrum was born in 2018, and he called up the inimitable CJ Carr [@dadabots](https://x.com/dadabots) to code it into reality. By 2019 they had a working prototype, but shelved it and got busy with other things. Then in the Winter of 2026, Josh had some agents dig up the old code, rewrite, refresh, and expand it, culminating in this public repo, 7 years after CJ's initial code, marking its first public release.

## Open Questions

One of the very first questions at the genesis of this project remains to this day: what happens when the brain is given real-time feedback on its own activity, without programmatic rewards? Might the brain itself, without conscious effort, begin to modify its behavior or re-organize?

If so, it would probably take a lot of exposure time, and the current [latency](#latency) might still be too great for the brain to really make the connection. But if it did, what would such a feedback loop do? Would a brain find greater peace and enlightenment, or go crazy? We still don't know. But hearing these brainwave sounds in near real-time is at least very mesmerizing.

If you try it, let us know what you experience and how you're using it by opening an issue. Or to share privately, message [@joshwhiton](https://x.com/joshwhiton) on X.

## Equipment

The method isn't tied to any particular headset or EEG rig; it needs one or more EEG electrodes, ideally read at 250 or 256 samples a second. Right now the code is configured for the Muse S Athena (the only device I have on hand right now) but more will be configured soon. It's read through [BrainFlow](https://brainflow.org), which supports many other devices, and adding one takes some code in `Shared/reader/reader.py`, `Shared/sources.py` and `Sonification/live/brainwave.py`.

## Setup

You need a Mac with Apple silicon, macOS 14 or later, and Python 3.12 (`brew install python@3.12`). Intel Macs aren't supported yet: setup installs only the Apple silicon versions of its libraries.

1. Clone this repository with Git. (GitHub's **Download ZIP** button also works, but macOS may then refuse to open the files you double-click below.)
2. In the terminal, in the folder you cloned, run one of these:

```bash
./setup.sh        # to play recordings
./setup.sh muse   # to also use a Muse S Athena headset
```

You only do this once.

## Run it

Use headphones and start with the volume low. Headphones separate the two sides, and laptop speakers can't play the lowest tones.

In Finder, open the `Sonification/live` folder and double-click one of these:

- **`start-sample.command`** plays the included recording. No headset needed.
- **`start-muse.command`** plays your own brainwaves, live. Turn the Muse S Athena on and put it on first. The first time, allow Terminal to use Bluetooth.

A Terminal window opens, the sound starts, and the control panel opens in your browser. With a headset, the panel opens once it connects. **To stop,** press Ctrl-C in the Terminal window.

### What is saved

`start-muse.command` saves two files for each session, in `Sonification/live/sessions/` on your computer:

- **`.npz`**: your raw EEG, which you can [play back](#playing-recordings)
- **`.jsonl`**: a once-a-second summary as text (band levels, strongest frequencies, warnings and control settings)

If you start from the terminal instead, nothing is saved unless you add an option:

- `--log` saves those two files, for example `python brainwave.py --source muse --log`
- `--record NAME.wav` saves the sound

While it runs, `python ctl.py capture NAME` saves the last 30 seconds of raw EEG.

### From the terminal instead

From the folder you cloned:

```bash
source Shared/.venv/bin/activate
cd Sonification/live
python brainwave.py --source sample --volume 0.3
```

Then open http://127.0.0.1:8765/ for the control panel. `--source sample` plays the included recording; use `--source muse` for your own brainwaves. Add `--no-visual` to run without the control panel.

### Playing recordings

The included sample is 2 minutes of real resting EEG from a Muse S Athena, unfiltered. It was chosen from a longer session because it is clean and its alpha rises and falls.

To play one of your own, from `Sonification/live/`, add `--loop` to repeat it:

```bash
python brainwave.py --file sessions/NAME.npz --volume 0.3
```

### Choosing electrodes

You hear two electrodes, one in each ear. To choose which, name them when you start, left ear first. For example, the Muse's two forehead sensors:

```bash
python brainwave.py --source muse --volume 0.3 --channels AF7 AF8
```

AF7 and AF8 are also the default if your equipment has them; otherwise it's the first two electrodes. The Muse also has TP9 and TP10, at the ears, but they are less reliable: they need good contact with the skin, and hair gets in the way. One name plays in both ears. To change electrodes, stop and start again.

## Visualizer & Control Panel

The control panel is a web page with a live spectrogram and all the controls. It runs only on your computer, at http://127.0.0.1:8765/.

The spectrogram draws every frequency being played, from the same numbers that make the sound. The front line is now: pitch runs from low in the middle to high at the edges, and taller is louder. Older lines slide back for 10 seconds.

The numbers on the peaks are measured frequencies, to a tenth of a hertz. They mark up to four of the tallest peaks on each side, wherever those are.

Move the mouse to show the controls; they fade when you stop. They always show what is playing, even when an agent changed it.

- **Left and Right** (top corners): mute or unmute a side.
- **Bands, along the bottom:** click one to turn it off or on.
- **Bands, along the top:** click one to hear it alone, then others to add them. Click off the last one and everything comes back.
- **Sound on** and the slider: silence and volume.
- **Measure baseline:** sit still through 15 clean seconds of silence. After that you hear and see only what rises above your baseline, so sitting still is mostly quiet. **Only above baseline** turns this off and on.
- **Non-brain artifact reduction:** how readily blinks, movement and muscle are silenced: **Off**, **Light** or **Strong**. You can change it at any time.
- **Numbers on** and **Picture on:** hide the numbers, or turn the whole picture off on a slow computer. The sound and controls keep working.

| Key        | What it does                                   |
| ---------- | ---------------------------------------------- |
| `L`, `R`   | mute or unmute a side                          |
| `1` to `5` | hear a band alone, or add it, like the top row |
| `0`        | all bands again                                |
| `Space`    | sound on or off                                |
| `N`, `G`   | numbers, band labels                           |
| `F`        | full screen                                    |

## Let an AI agent run the session

While it plays, a coding agent such as Claude Code can change the sound and read the signal, so you can keep your eyes closed and just talk. Start the session yourself (macOS blocks Bluetooth for programs an agent starts), open the agent in this folder, and say something like:

> Read AGENTS.md. Brainwave is running. Check that my signal is clean, then play only alpha for two minutes, bring everything back, and tell me what changed.

Agents get their instructions from [AGENTS.md](AGENTS.md), and work through two small programs. You can use them too, in a second terminal: run `source Shared/.venv/bin/activate`, then `cd Sonification/live`, then for example `python ctl.py mute left`.

| Command | What it does |
|---|---|
| `textview.py` | print the signal as text, once; add `--watch` to repeat it every second. |
| `ctl.py volume 0.2` | set the volume, 0 to 1 |
| `ctl.py quiet`, `resume`, `stop` | silence, sound again, end the session |
| `ctl.py bands alpha theta` | hear any combination of bands; `bands all` brings everything back |
| `ctl.py mute left`, `unmute left` | mute any bands, or the `left` or `right` side |
| `ctl.py baseline` | measure 15 clean seconds while you sit still, then hear only what rises above it; `baseline off` or `on` |
| `ctl.py artifacts strong` | silence more blinks, movement and muscle; or `light` (the default), or `off` |
| `ctl.py solo alpha` | play one band at once, with automatic volume |
| `ctl.py band alpha` | play one band at a fixed volume, so more alpha is louder; measures 20 clean seconds in silence first |
| `ctl.py band full` | everything again; add `recalibrate` to set the volume again |
| `ctl.py demo alpha 6` | play 6 seconds of made-up alpha, so you know what to listen for |
| `ctl.py capture NAME` | save the last 30 seconds of raw EEG |
| `ctl.py preset p1041` | change the Muse's settings; it reconnects, which takes some seconds |

The agent can't hear the sound; it only sees numbers. If it runs on a cloud model, the numbers it reads are sent to that service.

Use `textview.py` to check the headset's fit, and to see whether a sound may be muscle, movement or mains hum instead of brain.


### Blinks, movement and other artifacts

EEG also picks up things that aren't the brain. This is what is done about them:

**You choose how readily disturbances are silenced,** with **Non-brain artifact reduction** on the control panel, or `ctl.py artifacts`:

| Setting | A side goes silent when it swings this much within a second |
|---|---|
| Off | never; blinks are played too, and can be loud |
| Light (the default) | 150 µV or more: big movements and strong blinks |
| Strong | 75 µV or more: smaller ones too |

The silence lasts until the disturbance is more than a second old, so usually a little over a second. The other side keeps playing. `--artifact_uv` sets any other limit.

**These always apply,** whatever the setting:

- **Mains hum** is filtered out at 50 and 60 Hz.
- **A lost signal** goes silent within about a third of a second, and a lost headset is looked for until it returns.
- **Anything smaller is not removed.** You will hear weak blinks, eye movements, and jaw or forehead muscle. Much of what looks like beta or gamma at the forehead is muscle. `textview.py` flags likely muscle, movement and hum, but doesn't change the sound.

Artifacts are silenced rather than repaired, because repairing would mean making up signal.

### Latency

With a Muse, we measured about 0.2 seconds from the signal reaching the computer to the sound leaving it. The analysis also needs a full second of signal, so what you hear is centered about half a second further back. In total, that is roughly 0.7 seconds behind your brain, plus the time the headset and Bluetooth take to deliver the signal, which we haven't measured.

`--window 0.5` halves the half second, but separates frequencies half as well.

### Resolution

We tested this with a steady made-up wave plus random noise. The wave was placed to within about 0.2 Hz 95% of the time, even when the noise was as strong as the wave. Real EEG is messier, so expect less precision.

Placing one frequency is not the same as separating two: with a one-second window, two equally strong ones must be about 2.5 Hz apart to be clearly two. Closer ones are heard as beating.

Those are EEG frequencies. In the sound, everything is 16 times higher, distances included: 0.2 Hz becomes about 3 Hz, and 2.5 Hz becomes 40 Hz.

### What isn't literal

- The pitch is raised four octaves, and everything outside 1-45 Hz is left out.
- The volume is set from the first 10 clean seconds and then stays put. Very loud moments are softened.
- Playing one band alone from the terminal (`solo` or `band`) uses its own volume. The control panel and `bands` don't change the volume.
- With a baseline on, everything below it is left out. For each frequency, the baseline is the level it stayed under 90% of the time while it was measured. It is off unless you measure one.

## Security

The program needs no network access while it runs, and the control panel answers only on your own computer. Library versions are fixed and checked by hash.

The headset is read by BrainFlow, someone else's code, so it runs as a separate process in a macOS sandbox. There it can't use the network, write files, start other programs, or read your home folder apart from its own files and Python. It can still use system services such as Bluetooth. The rest of the program isn't sandboxed, and neither is `setup.sh`, which downloads the libraries.

## Troubleshooting

- **A steady hum or high tone** is usually electrical. Run the laptop on battery: charging can add a lot of hum.
- **Extra sensors** can leak into the EEG as a fixed tone. On the Muse, the lights do this, so they are off by default (`--preset p21`).
- **Frequent silence** means artifacts. Try **Light** if it is on Strong, sit still, relax your jaw, and check the headset's fit with `textview.py`.
- **Volume seems wrong** after the headset settles: run `python ctl.py band full recalibrate`.

## License

Copyright 2019-2026 Josh Whiton.

[AGPL-3.0](LICENSE). You may use, change, share and even sell it. If you pass it on, or let people use your changed version over a network, you have to offer them your source code under the same license. To use it without that condition, ask about a commercial license by opening an issue.
