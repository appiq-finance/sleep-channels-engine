"""Turn a still scene picture into a seamless looping animated clip (default 20 s), so 8-hour videos move.

Effects (all periodic, so the loop has no visible seam):
  fire  - warm light sources (fire, stove, lantern) flicker and the flames shimmer
  snow  - snowflakes fall inside the window area (cool, blue-ish part of the picture)
  rain  - rain streaks fall inside the window area
  rain_all / snow_all - over the whole picture (outdoor scenes)

Usage: animate.py scene.png out.mp4 fire,snow [seconds] [width height]
The long video then loops this clip for 8 hours without re-encoding.
"""
import sys, math
import numpy as np, cv2

img_path, out, effects = sys.argv[1], sys.argv[2], set(sys.argv[3].split(","))
L = int(sys.argv[4]) if len(sys.argv) > 4 else 20
W, H = (int(sys.argv[5]), int(sys.argv[6])) if len(sys.argv) > 6 else (1920, 1080)
FPS = 24
N = L * FPS
rng = np.random.default_rng(7)

src = cv2.imread(img_path, cv2.IMREAD_COLOR)
src = cv2.resize(src, (W, H), interpolation=cv2.INTER_AREA) if (src.shape[1], src.shape[0]) != (W, H) else src
base = src.astype(np.float32)
hsv = cv2.cvtColor(src, cv2.COLOR_BGR2HSV).astype(np.float32)
b, g, r = [base[..., i] for i in range(3)]
val = hsv[..., 2]


def per(k, t):  # a sine with exactly k cycles per loop
    return math.sin(2 * math.pi * k * t / L)


# --- masks ---
# fire core: bright, warm (red > green > blue), saturated
core = ((r > 170) & (r > g + 25) & (g > b + 15) & (val > 170)).astype(np.float32)
core = cv2.morphologyEx(core, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
glow = cv2.GaussianBlur(core, (0, 0), W / 40)
glow = glow / (glow.max() + 1e-6)
core_soft = cv2.GaussianBlur(core, (0, 0), 3)
# window: cool, not too dark, blue >= red (snowy/rainy glass)
win = ((b > r + 8) & (val > 45)).astype(np.float32)
win = cv2.morphologyEx(win, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
win = cv2.morphologyEx(win, cv2.MORPH_OPEN, np.ones((25, 25), np.uint8))
win = cv2.GaussianBlur(win, (0, 0), 4)
if "rain_all" in effects or "snow_all" in effects:
    win = np.ones((H, W), np.float32)

# falling water: bright, pale, low-saturation streaks (waterfalls, rapids)
water = ((val > 140) & ((hsv[..., 1] < 70) | (b > r + 15))).astype(np.float32)
water[: int(H * 0.15)] = 0   # keep the sky / moon still
water = cv2.morphologyEx(water, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
water = cv2.GaussianBlur(water, (0, 0), 2.5)
# stars / small lights that twinkle: tiny bright spots on a dark background
spots = ((val > 190) & (cv2.GaussianBlur(val, (0, 0), 6) < 120)).astype(np.uint8)
nlab, lab = cv2.connectedComponents(spots)
star_phase = rng.uniform(0, 2 * math.pi, nlab + 1); star_k = rng.integers(3, 9, nlab + 1)

# --- particles (whole cycles per loop, so positions repeat exactly) ---
def make(nparts, kmin, kmax, drift_k):
    return dict(x=rng.uniform(0, W, nparts), y=rng.uniform(0, H, nparts),
                k=rng.integers(kmin, kmax + 1, nparts),      # screen-heights fallen per loop
                dk=rng.integers(-drift_k, drift_k + 1, nparts),  # screen-widths drifted per loop
                s=rng.uniform(0.5, 1.0, nparts), ph=rng.uniform(0, 2 * math.pi, nparts))

snow = make(900, 2, 5, 1) if ("snow" in effects or "snow_all" in effects) else None
if "blizzard" in effects:   # heavy snow driven sideways by the wind
    snow = make(1800, 5, 9, 0); snow["dk"] = rng.integers(2, 5, len(snow["x"]))
rain = make(1400, 18, 30, 0) if ("rain" in effects or "rain_all" in effects) else None

# shimmer displacement grid
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
fourcc = cv2.VideoWriter_fourcc(*"mp4v")
vw = cv2.VideoWriter(out + ".tmp.mp4", fourcc, FPS, (W, H))

for i in range(N):
    t = i / FPS
    frame = base.copy()
    if "fire" in effects and core.sum() > 50:
        f = 0.10 * per(7, t) + 0.06 * per(13, t + 0.3) + 0.04 * per(29, t + 0.7) + 0.03 * per(47, t)
        frame *= (1.0 + f * glow)[..., None]                 # firelight breathes on the room
        dx = 1.6 * np.sin(yy / 9.0 + 2 * math.pi * 31 * t / L) * core_soft
        dy = -2.2 * (0.5 + 0.5 * np.sin(xx / 7.0 + 2 * math.pi * 23 * t / L)) * core_soft
        shim = cv2.remap(frame, xx + dx, yy + dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        frame = frame * (1 - core_soft[..., None]) + shim * core_soft[..., None]
    if "water" in effects:
        flow = 3.0 * (0.5 + 0.5 * np.sin(yy / 6.0 - 2 * math.pi * 40 * t / L)) * water   # ripples moving down
        moved = cv2.remap(frame, xx + 0.6 * np.sin(yy / 11.0 + 2 * math.pi * 17 * t / L) * water, yy - flow,
                          cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        frame = frame * (1 - water[..., None]) + moved * water[..., None]
    if "ripple" in effects:   # calm water surface in the lower part of the picture: slow sideways shimmer
        low = np.clip((yy - H * 0.62) / (H * 0.08), 0, 1)
        moved = cv2.remap(frame, xx + 1.8 * np.sin(yy / 4.0 + 2 * math.pi * 9 * t / L) * low, yy, cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REFLECT)
        frame = frame * (1 - low[..., None]) + moved * low[..., None]
    if "twinkle" in effects and nlab > 1:
        tw = 1.0 + 0.35 * np.sin(2 * math.pi * star_k * t / L + star_phase)[lab] * (lab > 0)
        frame *= cv2.GaussianBlur(tw.astype(np.float32), (0, 0), 1.0)[..., None]
    if snow is not None or rain is not None:
        layer = np.zeros((H, W), np.float32)
        if snow is not None:
            p = snow
            y = (p["y"] + p["k"] * H * t / L) % H
            x = (p["x"] + p["dk"] * W * t / L + 6 * p["s"] * np.sin(2 * math.pi * 3 * t / L + p["ph"])) % W
            for xi, yi, si in zip(x.astype(int), y.astype(int), p["s"]):
                cv2.circle(layer, (xi, yi), 1 + int(si * 1.6), 0.55 + 0.45 * si, -1, cv2.LINE_AA)
            layer = cv2.GaussianBlur(layer, (0, 0), 0.8)
        if rain is not None:
            p = rain
            y = (p["y"] + p["k"] * H * t / L) % H
            for xi, yi, si in zip(p["x"].astype(int), y.astype(int), p["s"]):
                cv2.line(layer, (xi, yi), (xi - 2, yi + int(14 + 16 * si)), 0.25 + 0.3 * si, 1, cv2.LINE_AA)
        a = (layer * win)[..., None]
        frame = frame * (1 - 0.6 * a) + 235.0 * 0.6 * a
    vw.write(np.clip(frame, 0, 255).astype(np.uint8))
vw.release()
import subprocess
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", out + ".tmp.mp4", "-c:v", "libx264", "-preset", "slow",
                "-crf", "29", "-tune", "grain", "-pix_fmt", "yuv420p", "-g", str(N), "-keyint_min", str(N), "-sc_threshold", "0",
                "-movflags", "+faststart", out], check=True)
import os; os.remove(out + ".tmp.mp4")
print("animated", out, "fire px", int(core.sum()), "window share", round(float(win.mean()), 3))
