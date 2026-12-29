"""Real filmed scenes (Lucinda's rule, 22 Dec 2026: no AI-made visuals; samples approved 27 Dec 2026).
Downloads the original clip from its source, turns it into a seamless loop (the end dissolves into the start) and checks it.
The raw clips are never saved in this public repo: the Pexels licence does not allow passing on unaltered copies.
usage: footage.py <scene in config/footage.json> <out.mp4>      exit code 1 = not approved, or a visible jump at the repeat"""
import csv, json, os, subprocess, sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FPS = 25


def run(*a):
    subprocess.run([str(x) for x in a], check=True)


def main():
    scene, out = sys.argv[1:3]
    s = json.load(open(f"{ROOT}/config/footage.json"))[scene]
    log = {r["clip_id"]: r for r in csv.DictReader(open(f"{ROOT}/assets/footage-licences.csv"))}
    row = log.get(s["clip_id"])
    ok = ("approved", "sample") if os.environ.get("DRY_RUN") == "1" else ("approved",)   # test builds never upload, so Lucinda can preview a sample
    if not row or not row["status"].startswith(ok) or not row["licence"]:
        sys.exit(f"clip {s['clip_id']} has no approved entry in assets/footage-licences.csv")
    raw, x = out + ".raw.mp4", s["join"]
    speed = s.get("speed", 1); d = round((s["end"] - s["start"]) / speed, 3)   # 24 fps clips play at 25 fps, so no frame is shown twice
    run("curl", "-fsSL", "--retry", 3, "-o", raw, s["url"])
    run("ffmpeg", "-y", "-loglevel", "error", "-ss", s["start"], "-t", s["end"] - s["start"], "-i", raw, "-filter_complex",
        f"[0:v]{f'settb=1/{FPS},setpts=N,' if speed != 1 else ''}fps={FPS},scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,{s['grade']},format=yuv420p,split[a][b];"
        f"[a]trim=start={x}:end={d},setpts=PTS-STARTPTS[m];[b]trim=end={x},setpts=PTS-STARTPTS[h];"
        f"[m][h]xfade=transition=fade:duration={x}:offset={d - 2 * x:.3f},format=yuv420p[v]",
        "-map", "[v]", "-an", "-r", FPS, "-c:v", "libx264", "-preset", "slow", "-crf", 23, "-maxrate", "4M", "-bufsize", "8M",
        "-g", 50, "-movflags", "+faststart", out)
    os.remove(raw)
    g = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", out, "-vf", "scale=480:270,format=gray", "-f", "rawvideo", "-"],
                       check=True, capture_output=True).stdout
    a = np.frombuffer(g, np.uint8).reshape(-1, 270, 480).astype(np.float32)
    step = np.abs(np.diff(a, axis=0)).mean((1, 2)); join = float(np.abs(a[0] - a[-1]).mean())
    rep = {"scene": scene, "clip_id": s["clip_id"], "loop_s": round(len(a) / FPS, 2), "want_s": round(d - x, 2),
           "usual_change": round(float(np.median(step)), 2), "biggest_change": round(float(step.max()), 2),
           "change_at_repeat": round(join, 2), "brightness_step_at_repeat": round(float(a[:12].mean() - a[-12:].mean()), 2),
           "frozen_frames": int((step < 0.01).sum()), "Mbps": round(os.path.getsize(out) * 8 / 1e6 / (len(a) / FPS), 2)}
    rep["PASS"] = bool(abs(rep["loop_s"] - rep["want_s"]) < 0.1 and join <= 1.25 * np.percentile(step, 99)
                       and abs(rep["brightness_step_at_repeat"]) < 1.5 and rep["frozen_frames"] == 0)
    print("FOOTAGE", json.dumps(rep), flush=True)
    json.dump(rep, open(out + ".json", "w"))
    sys.exit(0 if rep["PASS"] else 1)


if __name__ == "__main__":
    main()
