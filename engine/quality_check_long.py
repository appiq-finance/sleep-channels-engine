"""Audio Quality Engineer for full-length videos. Streams the whole file in 5-minute pieces and
checks: loudness, true peak, clipping, sudden jumps, silent dropouts, left/right balance, stereo width.
usage: quality_check_long.py <file> <target_lufs> <expected_seconds>   (exit code 1 = FAIL, do not upload)"""
import sys, json, numpy as np, soundfile as sf, pyloudnorm as pyln
from scipy.signal import resample_poly

path, target, expect = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
JUMP = float(sys.argv[4]) if len(sys.argv) > 4 else 3.0   # max allowed change between 3 s windows
f = sf.SoundFile(path); sr = f.samplerate; meter = pyln.Meter(sr)
energy, st, qs, tp, clipped, l2, r2, lr, n = [], [], [], -200.0, 0, 0.0, 0.0, 0.0, 0
for x in f.blocks(blocksize=300 * sr, dtype="float64", always_2d=True):
    if len(x) > sr:
        energy.append(10 ** (meter.integrated_loudness(x) / 10))
    w = 3 * sr
    for s in range(0, len(x) - w + 1, w):
        st.append(10 * np.log10(np.mean(x[s:s + w] ** 2) + 1e-12))
    q = sr // 4; m = len(x) // q                      # quarter-second levels: catches short bursts a 3 s average hides
    qs.append(10 * np.log10((x[:m * q] ** 2).reshape(m, q, 2).mean(axis=(1, 2)) + 1e-12))
    pk = np.argmax(np.abs(x).max(axis=1))            # true peak around the loudest sample of the block
    seg = x[max(0, pk - 2000):pk + 2000]
    tp = max(tp, 20 * np.log10(np.max(np.abs(resample_poly(seg, 4, 1, axis=0))) + 1e-12))
    clipped += int(np.sum(np.abs(x) >= 0.999))
    l2 += np.sum(x[:, 0] ** 2); r2 += np.sum(x[:, 1] ** 2); lr += np.sum(x[:, 0] * x[:, 1]); n += len(x)
st = np.array(st); body = st[5:-12]
qs = np.concatenate(qs)
# short bursts: quarter-seconds far above the usual level of their own minute (a sharp crack at sleep volume)
mid = qs[60:-160]; mins = mid[:len(mid) // 240 * 240].reshape(-1, 240)
bursts = int(np.sum(mins > np.median(mins, axis=1, keepdims=True) + 8)) if len(mins) else 0
# repeating dip at the 5-minute block joins: lay all 5-minute stretches on top of each other, so anything that
# happens at the same point every time stands out (found 22 Dec: -3 dB every 5 minutes, all videos before that)
sec = 10 * np.log10((10 ** (qs[:len(qs) // 4 * 4] / 10)).reshape(-1, 4).mean(axis=1))
k = len(sec) // 300; dip = None
if k >= 12:
    fold = sec[300:(k - 3) * 300].reshape(-1, 300); fold = (fold - np.median(fold, axis=1, keepdims=True)).mean(axis=0)
    fold = np.convolve(np.r_[fold[-1:], fold, fold[:1]], np.ones(3) / 3, "valid"); dip = float(fold.min() - np.median(fold))
rep = {
    "file": path, "duration_s": round(n / sr, 1), "expected_s": expect,
    "integrated_LUFS": round(10 * np.log10(np.mean(energy)), 2), "target_LUFS": target,
    "true_peak_dBTP": round(tp, 2), "clipped_samples": clipped,
    "loudness_jumps": int(np.sum(np.abs(np.diff(body)) > JUMP)),
    "short_bursts": bursts, "repeating_join_dip_dB": None if dip is None else round(dip, 2),
    "silent_dropouts": int(np.sum(body < np.median(body) - 20)),
    "left_right_balance_dB": round(10 * np.log10(l2 / r2), 2),
    "stereo_correlation": round(float(lr / np.sqrt(l2 * r2)), 3),
    "loudness_spread_dB": round(float(np.percentile(body, 95) - np.percentile(body, 5)), 2),
}
rep["PASS"] = bool(abs(rep["integrated_LUFS"] - target) < 1 and tp <= -1.0 and clipped == 0
                   and rep["loudness_jumps"] == 0 and rep["silent_dropouts"] == 0
                   and bursts == 0 and (dip is None or dip > -1.2)
                   and abs(rep["left_right_balance_dB"]) < 1.5 and rep["stereo_correlation"] < 0.5
                   and abs(rep["duration_s"] - expect) < 2)
print(json.dumps(rep, indent=2))
sys.exit(0 if rep["PASS"] else 1)
