"""Procedural light fields for the Windows voice control. No desktop pixels are sampled."""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

PI = math.pi


@lru_cache(maxsize=2)
def panel_image(width, height):
    """Cached frosted colour field. Never sample desktop or conversation pixels."""
    y, x = np.mgrid[0:1:128j, 0:1:112j]
    top = np.exp(-3 * (x**2 + (y * 1.85)**2))
    edge = np.exp(-5 * ((x - 1.1)**2 + (y - .75)**2))
    sheen = np.exp(-16 * (y + x * .52 - .26)**2)
    rgb = np.stack([9 + 19*top + 10*edge + 5*sheen,
                    32 + 47*top + 34*edge + 8*sheen,
                    48 + 42*top + 32*edge + 11*sheen], axis=-1)
    im = Image.fromarray(rgb.astype("uint8")).resize((width, height), Image.Resampling.BICUBIC)
    mask = Image.new("L", im.size)
    radius = round(width * .074)
    bounds = (1, 1, width-2, height-2)
    ImageDraw.Draw(mask).rounded_rectangle(bounds, radius, fill=255)
    ImageDraw.Draw(im).rounded_rectangle(bounds, radius, outline="#609398", width=max(1, width//370))
    ImageDraw.Draw(im).line((radius, 1, width-radius, 1), fill="#99D6D4")
    im.putalpha(mask)
    return im


@lru_cache(maxsize=3)
def _disc(size):
    v = np.linspace(-1.06, 1.06, size, dtype=np.float32)
    x, y = np.meshgrid(v, v)
    r2 = x * x + y * y
    return x, y, np.sqrt(r2), np.sqrt(np.maximum(0, 1 - r2))


@lru_cache(maxsize=96)
def liquid_orb(frame):
    """Six-second loop with a transparent caustic and tapered side ribbons."""
    t = 2 * PI * frame / 96
    size = (480, 204)
    im = Image.new("RGBA", size)
    pen = ImageDraw.Draw(im)
    for i in range(16):
        pts = []
        for x in range(-228, 229, 3):
            y = (1-abs(x)/228)*28*math.sin(x/35+t+i*.078)*math.cos(x/65-t*.55+i*.075)
            pts.append((240+x, 102+y))
        pen.line(pts, fill=(92+i*6, 246, 226, 65+i*5))
    x, y, r, z = _disc(200)
    a = np.arctan2(y, x)
    ridge = .74 + .135*np.sin(a*2+t) + .103*np.cos(a*3-t)
    light = np.exp(-35*(r-ridge)**2) + .6*np.exp(-1100*(r-ridge)**2)
    rim = np.exp(-450*(r-.93)**2)
    glint = np.exp(-34*((x+.39)**2 + (y+.55)**2))
    alpha = np.where(r < .94, 255, 115*np.exp(-45*(r-.94)**2))
    lower = np.maximum(0, y+.2)
    rgb = (11+48*light+104*rim+185*glint,
           72+98*light+134*rim+126*glint+97*lower,
           106+85*light+96*rim+117*glint+50*lower)
    disc = Image.fromarray(np.stack((*rgb, alpha), axis=2).clip(0,255).astype("uint8"))
    im.alpha_composite(disc.resize((150,150)), (165,27))
    return im


def orb_image(size, now):
    """Reuse an eight-second loop so an idle orb needn't recompute its light field."""
    return _orb_frame(min(size, 116), int(now * 20) % 160)


@lru_cache(maxsize=160)
def _orb_frame(size, frame):
    """Refract slowly drifting sheets through a spherical boundary."""
    x, y, r, z = _disc(size)
    t = 2 * PI * frame / 160
    u = x * (1.5 - 0.52 * z) + 0.10 * np.sin(3 * y + t)
    v = y * (1.45 - 0.56 * z) + 0.09 * np.cos(4 * x - t)
    blue = 0.52 + 0.14 * np.sin(t + 2 * x)
    rgb = [(0.046 + 0.088 * r) * 255, (0.047 + 0.09 * r) * 255, (blue - 0.24 * z) * 255]
    layers = (
        (v + 0.35 * np.cos(3.6 * u + t) + 0.32 * u - 0.14 * np.cos(2 * t), (46, 240, 245), 0.68 - 0.46 * x),
        (v - 0.34 * np.sin(3.4 * u + t) - 0.62 * u + 0.17 * np.cos(t), (134, 84, 255), 0.82 + 0.15 * y),
        (u + 0.29 * np.cos(v * 4.3 - t) + 0.38 * v - 0.36, (255, 95, 178), 0.57 + 0.45 * x),
        (v + 0.42 * np.sin(2.8 * u - t) - 0.36 * u - 0.3, (40, 148, 255), 0.55 + 0.29 * y),
    )
    for i, (d, color, gain) in enumerate(layers):
        fold = d + 0.12 * np.sin(3.3 * d + 3.4 * z - t + i)
        sheet = 0.54 * np.exp(-10 * fold**2) + 0.48 * np.exp(-68 * (d - 0.08) ** 2)
        seam = 0.68 * np.exp(-950 * fold**2) + 0.21 * np.exp(-1200 * (fold - 0.06) ** 2)
        for k, c in enumerate(color):
            rgb[k] += gain * (c * sheet + (0.65 * c + 90) * seam)
    rim = np.exp(-38 * (r - 0.96) ** 2)
    glint = np.exp(-45 * ((x + 0.43) ** 2 + (y + 0.7) ** 2))
    for k in range(3):
        rgb[k] *= 1 - 0.5 * rim
        rgb[k] += rim * (66 + 48 * np.cos(4 * x + 2 * y + t + 2 * k)) + 145 * glint
        rgb[k] += 150 * np.exp(-2100 * (r - 0.965) ** 2) + 70 * np.exp(-2900 * (r - 0.91) ** 2)
    rgb.append(np.where(r <= 1, 255, 0))
    return Image.fromarray(np.stack(rgb, axis=2).clip(0, 255).astype("uint8"))


@lru_cache(maxsize=6)
def _ribbon_grid(width, height):
    x = np.linspace(0, 1, width, dtype=np.float32)
    y = np.linspace(-1, 1, height, dtype=np.float32)[:, None]
    stops = ((67, 112, 255), (39, 203, 255), (25, 246, 211), (121, 110, 255), (227, 93, 255), (255, 115, 163))
    ramp = np.stack([np.interp(x, np.linspace(0, 1, len(stops)), ch) for ch in zip(*stops)]).astype(
        np.float32
    )
    return x, y, ramp, np.sin(PI * x).clip(0, 1) ** 0.64


def ribbon_image(size, now, levels, opening=0.0):
    """Intersect translucent folds with a brighter caustic along each edge."""
    width, height = size
    # Render at a fixed physical resolution on HiDPI, then resample once.
    w, h = min(540, width), min(80, height)
    x, y, ramp, fade = _ribbon_grid(w, h)
    t = now * 3.2
    amp = np.interp(x, np.linspace(0, 1, len(levels)), levels).astype(np.float32)
    a = fade * (0.15 + 0.68 * amp + 0.30 * opening)
    drift = 0.042 * np.sin(9 * x + t) * fade
    spine = drift + a * (0.62 * np.sin(13 * x - t) + 0.32 * np.sin(23 * x + t * 0.8))
    second = drift + a * (0.53 * np.sin(17 * x + t * 0.9) + 0.37 * np.cos(9 * x - t * 0.85))
    third = drift + a * (0.71 * np.cos(11 * x + t * 0.7) - 0.34 * np.sin(18 * x - t))
    fourth = drift + 0.52 * a * np.sin(20 * x + t * 0.6)
    # Broad diffuse light and a low-contrast shadow keep the filaments readable on white.
    aura = np.exp(-(((y - drift) / (0.23 + 0.65 * a)) ** 2)) * fade
    glow = np.zeros((h, w), dtype=np.float32)
    edge = np.zeros_like(glow)
    for upper, lower, gain in (
        (spine, second, 1.0),
        (second, third, 0.86),
        (third, fourth, 0.69),
        (fourth, spine, 0.38),
    ):
        d = y - upper
        width_y = 0.026 + 0.06 * a
        inside = np.clip(0.5 - (y - lower) * d / 0.014, 0, 1)
        glow += gain * (inside * (0.22 + 0.36 * np.exp(-12 * d * d)) + 0.38 * np.exp(-((d / width_y) ** 2)))
        edge += gain * (np.exp(-((d / 0.023) ** 2)) + 0.32 * np.exp(-(((d - 0.038) / 0.012) ** 2)))
    glow *= fade
    edge *= fade
    light = np.clip(glow * 0.8 + edge * 0.65, 0, 1)
    alpha = np.minimum(248, (aura * 0.48 + light * 1.1) * 255)
    alpha *= np.clip((1 - np.abs(y)) / 0.18, 0, 1)
    # A nearly transparent hit target lets the user click the valleys between folds.
    alpha[h // 4 : h * 3 // 4, 3:-3] = np.maximum(1, alpha[h // 4 : h * 3 // 4, 3:-3])
    channels = []
    for k, col in enumerate(ramp):
        base = (11, 15, 51)[k]
        channels.append(base + (col - base) * (0.25 + 0.76 * light) + edge * (108 if k != 2 else 78))
    img = Image.fromarray(np.stack([*channels, alpha], axis=2).clip(0, 255).astype("uint8"))
    return img.resize(size, Image.Resampling.BILINEAR) if size != (w, h) else img


def unfold(size, progress, now, levels, ball_size, direction):
    """The orb travels along an arc while its light fans out into a ribbon."""
    w, h = size
    t = progress
    reach = math.sin(t * PI)
    result = Image.new("RGBA", size)
    if t > 0.03:
        img = ribbon_image(size, now, levels, reach)
        if t < 0.53:
            img.putalpha(img.getchannel("A").point(lambda a: a * min(1, t / 0.53)))
        result.alpha_composite(img)
    if 0.01 < t < 0.99:
        sparks = Image.new("RGBA", size)
        paint = ImageDraw.Draw(sparks)
        for i in range(52):
            f = (i * 0.618034) % 1
            phase = now * 3 + i * 3.89
            cx = w * (0.5 + 0.93 * (f - 0.5) * (0.6 + 0.4 * t))
            cy = h * (0.5 + reach * (0.28 * math.sin(phase) + 0.14 * math.sin(11 * f + now)))
            radius = max(0.65, ball_size * (0.006 + 0.012 * (i % 5) / 4) * reach)
            paint.ellipse(
                (cx - radius, cy - radius, cx + radius, cy + radius),
                fill=(185 + i % 65, 218 + i % 38, 255, int(221 * reach)),
            )
        result.alpha_composite(sparks.filter(ImageFilter.GaussianBlur(2)))
        result.alpha_composite(sparks)
    if t < 0.69:
        q = t / 0.69
        diameter = max(2, round(ball_size * (1 - q * q)))
        orb = orb_image(ball_size, now).resize((diameter, diameter), Image.Resampling.BILINEAR)
        orb.putalpha(orb.getchannel("A").point(lambda a: a * (1 - q**2)))
        cx = w * (0.5 + direction * 0.31 * reach)
        result.alpha_composite(orb, (round(cx - diameter / 2), (h - diameter) // 2))
    return result
