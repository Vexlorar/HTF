"""bake: video -> .eyes data (runs on GitHub) | play: show .eyes in terminal (Termux)"""
import sys, os, gzip, json, time, random, shutil, subprocess, select

RAMP = "  ..::--==++**##%%@@"
INK, BG = (245, 228, 214), (0, 0, 0)
INTRO = 5.0

def bake(src, name):
    import numpy as np
    from PIL import Image, ImageFilter
    COLS, ROWS = 260, 60
    fps = 24.0

    vw = 320
    one = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", src,
        "-frames:v", "1", "-vf", f"scale={vw}:-2",
        "-f", "rawvideo", "-pix_fmt", "gray", "-"
    ])
    if not one:
        sys.exit("video could not be read")
    vh = len(one) // vw

    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", src,
        "-vf", f"fps={fps},scale={vw}:{vh}",
        "-f", "rawvideo", "-pix_fmt", "gray", "-"
    ])
    frame_bytes = vw * vh
    total = len(raw) // frame_bytes
    if total == 0:
        sys.exit("no frames extracted")
    frames = np.frombuffer(raw[:total * frame_bytes], dtype=np.uint8).reshape((total, vh, vw))

    top = np.max(frames[::max(1, total // 30)], axis=0)
    ys, xs = np.where(top > 28)
    y0, y1, x0, x1 = (int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1) if len(ys) else (0, vh, 0, vw)
    h, w = max(1, y1 - y0), max(1, x1 - x0)

    target_ratio = 2.15
    if w / h > target_ratio:
        target_h = int(round(w / target_ratio))
        cy = (y0 + y1) // 2
        y0 = max(0, cy - target_h // 2)
        y1 = min(vh, y0 + target_h)
    else:
        target_w = int(round(h * target_ratio))
        cx = (x0 + x1) // 2
        x0 = max(0, cx - target_w // 2)
        x1 = min(vw, x0 + target_w)

    cropped = frames[:, y0:y1, x0:x1]
    small = np.array([
        np.array(
            Image.fromarray(f)
            .resize((COLS, ROWS), Image.Resampling.LANCZOS)
            .filter(ImageFilter.UnsharpMask(radius=1.2, percent=135, threshold=3)),
            dtype=np.float32
        )
        for f in cropped
    ])
    sample = small[::max(1, total // 40)]
    active = sample[sample > 8]
    lo, hi = np.percentile(active, (3, 98.5)) if len(active) else (0.0, 255.0)
    norm = np.clip((small - lo) / max(hi - lo, 1.0), 0.0, 1.0)
    norm = np.where(norm < 0.05, 0.0, np.power(norm, 1.15))
    small = (norm * 255.0).astype(np.uint8)

    with gzip.open(name + ".eyes", "wb") as out:
        out.write((json.dumps({"cols": COLS, "rows": ROWS, "fps": fps}) + "\n").encode())
        for s in small:
            out.write(s.tobytes())

    print(f"Rendered {total} frames ({total / fps:.1f}s) at {COLS}x{ROWS}")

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
    xs, ys = [], []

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
            now = time.time()
            if now - start > t + 0.25:
                continue

            tw, th = shutil.get_terminal_size()
            th = max(th, 2)
            if (tw, th) != last_size:
                last_size = (tw, th)
                scale = max(tw / C, th / R)
                ox, oy = (C * scale - tw) / 2, (R * scale - th) / 2
                xs = [min(C - 1, max(0, int((x + ox) / scale))) for x in range(tw)]
                ys = [min(R - 1, max(0, int((y + oy) / scale))) for y in range(th)]
                write_all(b"\033[2J")

            mapped = data.translate(char_map).decode("ascii")
            row_cache = {}
            intro_active = t < INTRO
            for sy in set(ys):
                off = sy * C
                raw_row = data[off:off + C]
                chr_row = mapped[off:off + C]
                w_row = when_grid[sy] if intro_active else None
                parts = []
                last_c = -1
                run = []
                for sx in xs:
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
                row_cache[sy] = "".join(parts)

            frame_out = ["\033[?2026h"]
            for y in range(th):
                frame_out.append("\033[%d;1H%s" % (y + 1, row_cache[ys[y]]))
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
