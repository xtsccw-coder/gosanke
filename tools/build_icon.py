"""用同一组几何图形生成 SVG 与 7 个 PNG-in-ICO 帧，不需要图像库。"""
from pathlib import Path
import struct
import zlib

STATIC = Path(__file__).resolve().parents[1] / "gosanke" / "static"
SIZES = (16, 24, 32, 48, 64, 128, 256)
# 三束光从左侧进入，在中间合成一束白光，和工作台里的光轨是同一个意思。
RECTS = [(1, 14, "0B0C11")]


def beam(start, half=3.6, merge=40, center=32):
    """从 (6, start) 平滑汇入中线的一条光带。"""
    top, bottom = [], []
    for i in range(17):
        u = i / 16
        y = start + (center - start) * u * u * (3 - 2 * u)
        x, h = 6 + (merge - 6) * u, half - 0.6 * u
        top.append((round(x, 2), round(y - h, 2)))
        bottom.append((round(x, 2), round(y + h, 2)))
    return top + bottom[::-1]


POLYGONS = [
    ("FF5A36", beam(15)),
    ("4668FF", beam(49)),
    ("18D680", beam(32)),
    ("F1F3F8", [(35, 27.6), (58, 27.6), (58, 36.4), (35, 36.4), (31, 32)]),
]


def svg():
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">', '  <title>gosanke · 讨论</title>']
    for x, r, color in RECTS:
        size = 64 - x * 2
        lines.append(f'  <rect x="{x}" y="{x}" width="{size}" height="{size}" rx="{r}" fill="#{color}"/>')
    for color, points in POLYGONS:
        coords = " ".join(f"{x},{y}" for x, y in points)
        lines.append(f'  <polygon fill="#{color}" points="{coords}"/>')
    return "\n".join([*lines, "</svg>", ""])


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def png(n):
    # 逐扫描线求交点，按 8×8 子像素覆盖率混色，透明边缘按预乘颜色累加。
    scale = n * 8 / 64
    data = bytearray()
    for row in range(n):
        samples = []
        for sub in range(8):
            y = (row * 8 + sub + 0.5) / scale
            line = [None] * (8 * n)

            def fill(a, b, color):
                i, j = round(a * scale), round(b * scale)
                line[i:j] = [bytes.fromhex(color)] * (j - i)

            for x, radius, color in RECTS:
                dy = max(0, abs(y - 32) - (32 - x - radius))
                if dy <= radius:
                    edge = x + radius - (radius ** 2 - dy ** 2) ** 0.5
                    fill(edge, 64 - edge, color)
            for color, points in POLYGONS:
                xs = sorted(a + (y - b) * (c - a) / (d - b)
                            for (a, b), (c, d) in zip(points, points[1:] + points[:1]) if (b > y) != (d > y))
                for a, b in zip(xs[::2], xs[1::2]):
                    fill(a, b, color)
            samples.append(line)
        data.append(0)
        for i in range(0, n * 8, 8):
            pixels = [p for line in samples for p in line[i:i + 8] if p]
            rgb = bytes(round(sum(channel) / len(pixels)) for channel in zip(*pixels)) if pixels else bytes(3)
            data.extend(rgb)
            data.append(round(255 * len(pixels) / 64))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(data), 9)) + chunk(b"IEND", b""))


def build():
    directory = bytearray(struct.pack("<HHH", 0, 1, len(SIZES)))
    frames = bytearray()
    for n in SIZES:
        image = png(n)
        offset = 6 + 16 * len(SIZES) + len(frames)
        directory.extend(struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(image), offset))
        frames.extend(image)
    (STATIC / "icon.svg").write_text(svg(), encoding="utf-8", newline="\n")
    (STATIC / "icon.ico").write_bytes(directory + frames)


if __name__ == "__main__":
    build()
