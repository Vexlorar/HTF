"""bake: video -> .eyes data + .mp4 (runs on GitHub) | play: show .eyes in terminal (Termux)"""
import sys, os, gzip, json, time, random, shutil, subprocess, select

RAMP = "  ..::--==++**##%%@@"
INK, BG = (245, 228, 214), (0, 0, 0)
INTRO = 5.0

def bake(src, name):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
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
    ys, xs = np.where(top > 25)
    y0, y1, x0, x1 = (int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1) if len(ys) else (0, vh, 0, vw)
    h, w = y1 - y0, x1 - x0

    if w / h > 16 / 9:
        target_h = max(1, int(round(w * 9 / 16)))
        cy = (y0 + y1) // 2
        ny0 = cy - target_h // 2
        ny1 = ny0 + target_h
        canvas = np.zeros((total, target_h, w), dtype=np.uint8)
        sy0, sy1 = max(0, ny0), min(vh, ny1)
        dy0 = sy0 - ny0
        canvas[:, dy0:dy0 + (sy1 - sy0), :] = frames[:, sy0:sy1, x0:x1]
    else:
        target_w = max(1, int(round(h * 16 / 9)))
        cx = (x0 + x1) // 2
        nx0 = cx - target_w // 2
        nx1 = nx0 + target_w
        canvas = np.zeros((total, h, target_w), dtype=np.uint8)
        sx0, sx1 = max(0, nx0), min(vw, nx1)
        dx0 = sx0 - nx0
        canvas[:, :, dx0:dx0 + (sx1 - sx0)] = frames[:, y0:y1, sx0:sx1]

    small = np.array([
        np.array(
            Image.fromarray(f)
            .resize((COLS, ROWS), Image.Resampling.LANCZOS)
            .filter(ImageFilter.UnsharpMask(radius=1.2, percent=130, threshold=3)),
            dtype=np.float32
        )
        for f in canvas
    ])
    sample = small[::max(1, total // 40)]
    active = sample[sample > 5]
    lo, hi = np.percentile(active, (4, 99)) if len(active) else (0.0, 255.0)
    norm = np.clip((small - lo) / max(hi - lo, 1.0), 0.0, 1.0)
    norm = np.where(norm < 0.06, 0.0, np.power(norm, 1.18))
    small = (norm * 255.0).astype(np.uint8)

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

def write_all(data):
    mv = memoryview(data)
    pos = 0
    while pos < len(mv):
        pos += os.write(1, mv[pos:])

def play(path):
    import termios, tty
    f = gzip.open(path, "rb")
    m = json.loads(f.readline())
    C, R, fps = m["cols"], m["rows"], m["fps"]
    char_map = bytes([ord(RAMP[(v * (len(RAMP) - 1) + 127) // 255]) for v in range(256)])
    cols = ["\033[38;2;%d;%d;%dm" % tuple(int(b + (i - b) * (0.60 + 0.40 * v / 7)) for i, b in zip(INK, BG)) for v in range(8)]
    rng = random.Random(1)
    when_grid = [[rng.random() ** 0.6 * INTRO for _ in range(C)] for _ in range(R)]

    fd = sys.stdin.fileno()
    old_tty = termios.tcgetattr(fd) if os.isatty(fd) else None
    last_size = (0, 0)
    ys, valid_xs, left_pad, right_pad, blank_line = [], [], "", "", ""

    write_all(b"\033[?1049h\033[?25l\033[48;2;0;0;0m\033[2J")
    try:
        if old_tty:
            tty.setcbreak(fd)
        start, i = time.time(), 0
        while True:
            if old_tty and select.select([fd], [], [], 0)[0]:
                ch_in = os.read(fd, 8)
                if b"q" in ch_in or b"Q" in ch_in or b"\x03" in ch_in or ch_in == b"\x1b":
                    break
            data = f.read(C * R)
            if len(data) < C * R:
                break
            t = i / fps
            i += 1
            if time.time() - start > t + 1.5 / fps:
                continue

            tw, th = shutil.get_terminal_size()
            th = max(th, 2)
            if (tw, th) != last_size:
                last_size = (tw, th)
                scale = min(tw / C, th / R)
                ox, oy = (C * scale - tw) / 2, (R * scale - th) / 2
                xs = [int((x + ox) / scale) for x in range(tw)]
                ys = [int((y + oy) / scale) for y in range(th)]
                valid_xs = [xs[x] for x in range(tw) if 0 <= xs[x] < C]
                first_x = next((x for x in range(tw) if 0 <= xs[x] < C), tw)
                left_pad = " " * first_x
                right_pad = " " * max(0, tw - first_x - len(valid_xs))
                blank_line = " " * tw
                write_all(b"\033[2J")

            mapped = data.translate(char_map).decode("ascii")
            row_cache = {}
            intro_active = t < INTRO
            for sy in set(ys):
                if not (0 <= sy < R):
                    continue
                off = sy * C
                raw_row = data[off:off + C]
                chr_row = mapped[off:off + C]
                w_row = when_grid[sy] if intro_active else None
                parts = [left_pad]
                last_c = -1
                run = []
                for sx in valid_xs:
                    ch = " " if (intro_active and w_row[sx] > t) else chr_row[sx]
                    if ch == " ":
                        run.append(" ")
                    else:
                        cb = raw_row[sx] >> 5
                        if cb != last_c:
                            if run:
                                parts.append("".join(run))
                                run = []
                            last_c = cb
                            parts.append(cols[cb])
                        run.append(ch)
                if run:
                    parts.append("".join(run))
                parts.append(right_pad)
                row_cache[sy] = "".join(parts)

            frame_out = ["\033[?2026h"]
            for y in range(th):
                sy = ys[y]
                frame_out.append("\033[%d;1H%s" % (y + 1, row_cache[sy] if 0 <= sy < R else blank_line))
            frame_out.append("\033[?2026l")
            write_all("".join(frame_out).encode("ascii"))
            time.sleep(max(0, start + i / fps - time.time()))
        time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        if old_tty:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_tty)
        write_all(b"\033[0m\033[?25h\033[?1049l")

if __name__ == "__main__":
    if sys.argv[1] == "bake":
        bake(sys.argv[2], sys.argv[3])
    else:
        play(sys.argv[2])
