"""用同一组几何图形生成 SVG 与 7 个 PNG-in-ICO 帧，不需要图像库。"""
from pathlib import Path
import struct
import zlib

STATIC = Path(__file__).resolve().parents[1] / "gosanke" / "static"
SIZES = (16, 24, 32, 48, 64, 128, 256)
# Three slanted speech marks in the same palette as the workbench.
RECTS = [(1, 15, "80B7A7"), (2, 14, "104B43")]
POLYGONS = [
    ("F8F4DE", [(12, 15), (29, 15), (29, 29), (19, 39), (23, 29), (12, 29)]),
    ("91DEC1", [(34, 15), (51, 15), (51, 29), (41, 39), (45, 29), (34, 29)]),
    ("F6AE78", [(12, 43), (48, 43), (42, 49), (12, 49)]),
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
