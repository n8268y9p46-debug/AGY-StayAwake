"""Generate a high-res Antigravity-style .ico file (PNG-encoded inside ICO container)."""
import math
import os
import struct
import zlib


def make_png(size: int) -> bytes:
    """Render a crisp dark rounded-square icon with the Antigravity A-arch glyph."""
    pixels = bytearray()
    half = size / 2.0
    radius = size * 0.22

    def in_rounded_rect(x: float, y: float) -> float:
        # Signed distance to rounded rectangle for anti-aliasing
        px = abs(x - half + 0.5) - (half - radius - 1.0)
        py = abs(y - half + 0.5) - (half - radius - 1.0)
        dx = max(px, 0.0)
        dy = max(py, 0.0)
        dist = math.hypot(dx, dy) + min(max(px, py), 0.0) - radius
        return max(0.0, min(1.0, 0.5 - dist))

    def arch_alpha(nx: float, ny: float) -> tuple[float, float]:
        """Return (alpha, brightness_factor) for the Antigravity arch in normalized [-1, 1] coords."""
        # Arch curve: inverted U / parabolic A shape matching AGY logo
        # Outer curve: y_outer(x) = -0.58 + 1.55 * x^2  (for |x| <= 0.65)
        # Inner cutout: y_inner(x) = -0.02 + 2.35 * x^2
        ax = abs(nx)
        if ny < -0.66 or ny > 0.62 or ax > 0.72:
            return 0.0, 0.0

        # Tapered smooth arch legs
        # Distance from arch centerline: x_center(y) for y in [-0.56, 0.56]
        t = (ny + 0.56) / 1.12  # 0 at top, 1 at bottom
        t = max(0.0, min(1.0, t))

        # Arch outer and inner x bounds as function of y
        outer_x = 0.08 + 0.52 * (t ** 0.72)
        inner_x = max(0.0, (t - 0.34) * 0.64) ** 0.85 * 0.78 if t > 0.34 else 0.0

        # Smooth top cap
        if ny < -0.44:
            # Round apex
            cap_dist = math.hypot(nx / 0.20, (ny + 0.44) / 0.16)
            if cap_dist <= 1.0:
                aa = max(0.0, min(1.0, (1.0 - cap_dist) * 8.0))
                return aa, 1.0 - t * 0.35
            return 0.0, 0.0

        # Check between inner_x and outer_x
        d_outer = outer_x - ax
        d_inner = ax - inner_x if t > 0.34 else 1.0

        # Smooth rounded arch inner apex
        if 0.22 <= t <= 0.42:
            # Smooth ellipse cutout at inner top
            ey = (t - 0.42) / 0.18
            ex = ax / 0.14
            ed = math.hypot(ex, ey)
            if t < 0.42 and ed < 1.0:
                d_inner = min(d_inner, (ed - 1.0) * 0.14)

        # Rounded bottom tips of legs
        if ny > 0.50:
            leg_center = (outer_x + inner_x) * 0.5
            leg_half_w = max(0.04, (outer_x - inner_x) * 0.5)
            tip_dist = math.hypot((ax - leg_center) / leg_half_w, (ny - 0.50) / 0.08)
            if tip_dist > 1.0:
                return 0.0, 0.0
            aa = max(0.0, min(1.0, (1.0 - tip_dist) * 8.0))
            return aa, 1.0 - t * 0.42

        d = min(d_outer, d_inner)
        if d <= -0.02:
            return 0.0, 0.0
        aa = max(0.0, min(1.0, (d + 0.015) / 0.03))
        shade = 1.0 - t * 0.38
        return aa, shade

    for y in range(size):
        pixels.append(0)  # filter type None
        ny = (y / (size - 1)) * 2.0 - 1.0
        for x in range(size):
            nx = (x / (size - 1)) * 2.0 - 1.0
            bg_a = in_rounded_rect(x, y)
            if bg_a <= 0.0:
                pixels.extend((0, 0, 0, 0))
                continue

            # Subtle dark gradient background (#17171a -> #0c0c0e)
            grad = 1.0 - (y / size) * 0.45
            br = int(20 * grad)
            bg = int(20 * grad)
            bb = int(23 * grad)

            fg_a, shade = arch_alpha(nx, ny)
            if fg_a > 0.0:
                # Silvery-white to soft cool gray gradient
                fr = int(245 * shade)
                fg = int(247 * shade)
                fb = int(252 * shade)
                r = int(br * (1.0 - fg_a) + fr * fg_a)
                g = int(bg * (1.0 - fg_a) + fg * fg_a)
                b = int(bb * (1.0 - fg_a) + fb * fg_a)
            else:
                r, g, b = br, bg, bb

            pixels.extend((r, g, b, int(bg_a * 255)))

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    raw = zlib.compress(bytes(pixels), 9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", raw)
        + chunk(b"IEND", b"")
    )


def build_ico(output_path: str, sizes=(256, 64, 48, 32, 16)) -> None:
    pngs = [(s, make_png(s)) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(pngs))
    entries = bytearray()
    offset = 6 + 16 * len(pngs)
    blobs = bytearray()
    for s, data in pngs:
        w = 0 if s >= 256 else s
        h = 0 if s >= 256 else s
        entries.extend(struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(data), offset))
        blobs.extend(data)
        offset += len(data)
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "wb") as f:
        f.write(header + entries + blobs)


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "agy.ico")
    build_ico(out)
    print(f"Generated {out} ({os.path.getsize(out)} bytes)")
