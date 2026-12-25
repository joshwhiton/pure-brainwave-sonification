"""Sandboxed BrainFlow reader: streams EEG as JSON lines on stdout. Started by sources.py only."""
import json, os, sys, time, signal as sig

out = os.fdopen(os.dup(1), "w", buffering=1)
os.dup2(2, 1)  # stray library prints go to stderr, not into the data stream
from brainflow.board_shim import BoardShim, BrainFlowInputParams, BoardIds

board_id = {"muse": BoardIds.MUSE_S_ATHENA_BOARD, "synthetic": BoardIds.SYNTHETIC_BOARD}[sys.argv[1]].value
sig.signal(sig.SIGTERM, lambda *_: sys.exit(0))
BoardShim.disable_board_logger()
p = BrainFlowInputParams()
p.timeout = 20
if len(sys.argv) > 2:
    p.other_info = f"preset={sys.argv[2]};low_latency=true"
b = BoardShim(board_id, p)
eeg, ts = BoardShim.get_eeg_channels(board_id), BoardShim.get_timestamp_channel(board_id)
pk = BoardShim.get_package_num_channel(board_id)
try:
    b.prepare_session()
    b.start_stream(45000)
    names = BoardShim.get_eeg_names(board_id) if sys.argv[1] == "muse" else [f"S{i}" for i in range(len(eeg))]
    print(json.dumps({"fs": BoardShim.get_sampling_rate(board_id), "names": names}), file=out)
    while True:
        d = b.get_board_data()
        if d.shape[1]:
            print(json.dumps({"x": d[eeg].T.tolist(), "ts": d[ts].tolist(), "n": d[pk].tolist()}), file=out)
        time.sleep(0.004)
except (BrokenPipeError, KeyboardInterrupt):
    pass
except Exception as e:
    print(json.dumps({"error": str(e)}), file=out)
finally:
    if b.is_prepared():
        b.release_session()
