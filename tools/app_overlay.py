"""Transparent 1080x1920 overlay with the app line for Shorts. Usage: app_overlay.py out.png "line 1" "line 2" """
import sys
from PIL import Image, ImageDraw, ImageFont
out, l1, l2 = sys.argv[1:4]
W, H = 1080, 1920
im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
f1 = ImageFont.truetype("assets/fonts/outfit-latin-600-normal.woff", 46)
f2 = ImageFont.truetype("assets/fonts/outfit-latin-400-normal.woff", 38)
w1 = d.textlength(l1, font=f1); w2 = d.textlength(l2, font=f2)
bw = int(max(w1, w2)) + 80; bh = 150; x0 = (W - bw) // 2; y0 = 1180   # above the Shorts title/buttons area
d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=28, fill=(11, 20, 38, 175))
d.text(((W - w1) / 2, y0 + 22), l1, font=f1, fill=(242, 238, 230, 255))
d.text(((W - w2) / 2, y0 + 86), l2, font=f2, fill=(200, 214, 222, 255))
im.save(out)
