"""Two real filmed scenes in one seamless loop (for example falling snow, then the fire), so everything heard is also seen (Lucinda, 29 Dec 2026).
Scene A dissolves slowly into scene B and back, and the last frame leads into the first.
usage: footage_mix.py <sceneA> <sceneB> <secondsA> <secondsB> <dissolve> <out.mp4>    exit code 1 = a scene failed or the repeat is visible"""
import json, os, subprocess, sys
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def grey(f):
    g = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", f, "-vf", "scale=480:270,format=gray", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(g, np.uint8).reshape(-1, 270, 480).astype(np.float32)


def main():
    a, b, ta, tb, x, out = sys.argv[1:7]; ta, tb, x = float(ta), float(tb), float(x)
    for n, f in ((a, out + ".a.mp4"), (b, out + ".b.mp4")):
        subprocess.run([sys.executable, f"{ROOT}/tools/footage.py", n, f], check=True)
    f = (f"[0:v]split[p][q];[p]trim=start={x}:end={ta},setpts=PTS-STARTPTS,settb=1/25[a1];[q]trim=end={x},setpts=PTS-STARTPTS,settb=1/25[a2];"
         f"[1:v]trim=end={tb},setpts=PTS-STARTPTS,settb=1/25[b];"
         f"[a1][b]xfade=transition=fade:duration={x}:offset={ta - 2 * x}[m];[m][a2]xfade=transition=fade:duration={x}:offset={ta + tb - 3 * x},format=yuv420p[v]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-t", str(ta + 1), "-i", out + ".a.mp4", "-stream_loop", "-1", "-t", str(tb + 1), "-i", out + ".b.mp4",
                    "-filter_complex", f, "-map", "[v]", "-an", "-r", "25", "-c:v", "libx264", "-preset", "slow", "-crf", "22", "-maxrate", "4M", "-bufsize", "8M", "-g", "50",
                    "-movflags", "+faststart", out], check=True)
    v = grey(out); natural = max(float(np.abs(np.diff(grey(out + e).mean((1, 2)))).max()) for e in (".a.mp4", ".b.mp4"))   # how much each real scene flickers by itself
    fade = float(np.ptp([v[:12].mean()] + [v[i:i + 25].mean() for i in range(0, len(v) - 25, 25)])) / (x * 25)   # the slow, even change of the dissolve itself
    d = np.abs(np.diff(v, axis=0)).mean((1, 2)); j = float(np.abs(v[0] - v[-1]).mean())
    rep = {"mix": [a, b], "loop_s": len(v) / 25, "want_s": ta + tb - 2 * x, "biggest_change": round(float(d.max()), 2), "change_at_repeat": round(j, 2),
           "brightness_step_at_repeat": round(abs(float(v[0].mean() - v[-1].mean())), 2), "biggest_brightness_step": round(float(np.abs(np.diff(v.mean((1, 2)))).max()), 2), "natural_flicker": round(natural, 2), "frozen_frames": int((d < 0.01).sum())}
    rep["PASS"] = bool(abs(rep["loop_s"] - rep["want_s"]) < 0.1 and j <= 1.25 * d.max() and rep["frozen_frames"] == 0
                       and rep["brightness_step_at_repeat"] <= 1.25 * rep["biggest_brightness_step"] and rep["biggest_brightness_step"] <= 1.15 * natural + fade)   # the repeat falls in a slow dissolve, so frame-to-frame steps are what the eye would see
    print("MIX", json.dumps(rep), flush=True); sys.exit(0 if rep["PASS"] else 1)


if __name__ == "__main__":
    main()
