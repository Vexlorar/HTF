"""bake: video -> 1080p 30fps ASCII .mp4 (runs on GitHub Releases)"""
import sys, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont

RAMP = " .:-=+*#%@"
INK, BG = (245, 224, 208), (0, 0, 0)
INTRO = 5.0

def bake(src, name):
    COLS, ROWS, CW, CH = 240, 67, 8, 16
    fps = 30.0

    probe = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", src
    ]).decode().strip().splitlines()[0]
    vw, vh = map(int, probe.split("x"))

    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", src,
        "-vf", f"fps={fps}", "-f", "rawvideo", "-pix_fmt", "gray", "-"
    ])
    frame_bytes = vw * vh
    total = len(raw) // frame_bytes
    if total == 0:
        sys.exit("video could not be read")
    frames = np.frombuffer(raw[:total * frame_bytes], dtype=np.uint8).reshape((total, vh, vw))

    top = np.max(frames[::max(1, total // 30)], axis=0)
    ys, xs = np.where(top > 25)
    if len(ys):
        y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
        pad_x = int((x1 - x0) * 0.05)
        pad_y = int((y1 - y0) * 0.05)
        x0, x1 = max(0, x0 - pad_x), min(vw, x1 + pad_x)
        y0, y1 = max(0, y0 - pad_y), min(vh, y1 + pad_y)
    else:
        y0, y1, x0, x1 = 0, vh, 0, vw

    h, w = max(1, y1 - y0), max(1, x1 - x0)
    if w / h > 16 / 9:
        target_h = max(1, int(round(w * 9 / 16)))
        cy = (y0 + y1) // 2
        ny0 = cy - target_h // 2
        canvas = np.zeros((total, target_h, w), dtype=np.uint8)
        sy0, sy1 = max(0, ny0), min(vh, ny0 + target_h)
        canvas[:, sy0 - ny0:sy0 - ny0 + (sy1 - sy0), :] = frames[:, sy0:sy1, x0:x1]
    else:
        target_w = max(1, int(round(h * 16 / 9)))
        cx = (x0 + x1) // 2
        nx0 = cx - target_w // 2
        canvas = np.zeros((total, h, target_w), dtype=np.uint8)
        sx0, sx1 = max(0, nx0), min(vw, nx0 + target_w)
        canvas[:, :, sx0 - nx0:sx0 - nx0 + (sx1 - sx0)] = frames[:, y0:y1, sx0:sx1]

    small = np.array([
        np.array(Image.fromarray(f).resize((COLS, ROWS), Image.Resampling.BILINEAR), dtype=np.float32)
        for f in canvas
    ])
    sample = small[::max(1, total // 40)]
    active = sample[sample > 6]
    lo, hi = np.percentile(active, (3, 98.5)) if len(active) else (0.0, 255.0)
    norm = np.clip((small - lo) / max(hi - lo, 1.0), 0.0, 1.0)
    norm = np.where(norm < 0.05, 0.0, np.power(norm, 1.12))
    small = (norm * 255.0).astype(np.uint8)

    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 14)
    atlas = []
    for c in RAMP:
        im = Image.new("L", (CW, CH))
        ImageDraw.Draw(im).text((0, 0), c, 255, font=font)
        atlas.append(np.array(im, np.float32) / 255.0)
    atlas = np.stack(atlas)

    rng = np.random.default_rng(1)
    when = rng.random((ROWS, COLS)) ** 0.6 * INTRO
    bg, ink = np.array(BG, np.float32), np.array(INK, np.float32)

    ff = subprocess.Popen([
        "ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", "1920x1080", "-r", str(fps), "-i", "-", "-i", src,
        "-map", "0:v", "-map", "1:a?",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", name + ".mp4"
    ], stdin=subprocess.PIPE)

    for i, s in enumerate(small):
        idx = (s.astype(int) * (len(RAMP) - 1) + 127) // 255
        mask = atlas[idx] * (0.65 + 0.35 * s / 255.0)[..., None, None] * (when <= i / fps)[..., None, None]
        mask = mask.transpose(0, 2, 1, 3).reshape(ROWS * CH, COLS * CW)
        mask = np.pad(mask, ((4, 4), (0, 0)))[..., None]
        ff.stdin.write((bg + (ink - bg) * mask).astype(np.uint8).tobytes())

    ff.stdin.close()
    if ff.wait():
        sys.exit("ffmpeg failed")
    print(f"Rendered {total} frames ({total / fps:.1f}s) -> {name}.mp4")

if __name__ == "__main__":
    bake(sys.argv[2], sys.argv[3])
