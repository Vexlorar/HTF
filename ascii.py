"""bake: video -> .eyes data + .mp4 (runs on GitHub) | play: show .eyes in terminal (Termux)"""
import sys, os, gzip, json, time, random, shutil, subprocess

RAMP = " .:-=+*#%@"
INK, BG = (245, 224, 208), (5, 5, 20)
INTRO = 5.0

def bake(src, name):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    COLS, ROWS, CW, CH = 240, 67, 8, 16
    fps = 24.0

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
    ys, xs = np.where(top > 30)
    y0, y1, x0, x1 = (int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1) if len(ys) else (0, vh, 0, vw)
    h, w = y1 - y0, x1 - x0
    if w / h > 16 / 9:
        n = int(h * 16 / 9); x0 += (w - n) // 2; x1 = x0 + n
    else:
        n = int(w * 9 / 16); y0 += (h - n) // 2; y1 = y0 + n

    cropped = frames[:, y0:y1, x0:x1]
    small = np.array([
        np.array(Image.fromarray(f).resize((COLS, ROWS), Image.Resampling.BILINEAR), dtype=np.float32)
        for f in cropped
    ])
    lo, hi = np.percentile(small[::max(1, total // 40)], (2, 98))
    small = (np.clip((small - lo) / max(hi - lo, 1.0), 0.0, 1.0) * 255.0).astype(np.uint8)

    with gzip.open(name + ".eyes", "wb") as out:
        out.write((json.dumps({"cols": COLS, "rows": ROWS, "fps": fps}) + "\n").encode())
        for s in small:
            out.write(s.tobytes())

    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 13)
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
        "-s", "1920x1080", "-r", str(fps), "-i", "-", "-i", src, "-map", "0:v", "-map", "1:a?",
        "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
        name + ".mp4"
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

def play(path):
    import termios, tty
    f = gzip.open(path, "rb")
    m = json.loads(f.readline())
    C, R, fps = m["cols"], m["rows"], m["fps"]
    chars = [RAMP[(v * (len(RAMP) - 1) + 127) // 255] for v in range(256)]
    cols = ["\033[38;2;%d;%d;%dm" % tuple(int(b + (i - b) * (0.65 + 0.35 * v / 7)) for i, b in zip(INK, BG)) for v in range(8)]
    w = sys.stdout.write
    fd = sys.stdin.fileno()
    old_tty = termios.tcgetattr(fd) if os.isatty(fd) else None
    last_size = (0, 0)
    cells, when = [], []
    w("\033[?1049h\033[?25l\033[48;2;%d;%d;%dm\033[2J" % BG)
    try:
        if old_tty:
            tty.setcbreak(fd)
        start, i = time.time(), 0
        while True:
            data = f.read(C * R)
            if len(data) < C * R:
                break
            t = i / fps
            i += 1
            if time.time() - start > t + 1 / fps:
                continue
            tw, th = shutil.get_terminal_size()
            th = max(th, 2)
            if (tw, th) != last_size:
                last_size = (tw, th)
                scale = max(tw / C, th / R)
                ox, oy = (C * scale - tw) / 2, (R * scale - th) / 2
                xs = [min(C - 1, max(0, int((x + ox) / scale))) for x in range(tw)]
                ys = [min(R - 1, max(0, int((y + oy) / scale))) for y in range(th)]
                cells = [ys[y] * C + xs[x] for y in range(th) for x in range(tw)]
                when = [random.random() ** 0.6 * INTRO for _ in cells]
                w("\033[2J")
            out, last, k = [], -1, 0
            for y in range(th):
                out.append("\033[%d;1H" % (y + 1))
                for x in range(tw):
                    v = data[cells[k]]
                    ch = chars[v] if when[k] <= t else " "
                    k += 1
                    if ch != " " and v >> 5 != last:
                        last = v >> 5
                        out.append(cols[last])
                    out.append(ch)
            w("".join(out))
            sys.stdout.flush()
            time.sleep(max(0, start + i / fps - time.time()))
        time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        if old_tty:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_tty)
        w("\033[0m\033[?25h\033[?1049l")

if __name__ == "__main__":
    if sys.argv[1] == "bake":
        bake(sys.argv[2], sys.argv[3])
    else:
        play(sys.argv[2])
