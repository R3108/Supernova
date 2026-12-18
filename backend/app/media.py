"""Decoding and colour maths shared by the music and vision tools.

Media arrives as base64 inside a tool's JSON arguments (the browser downsizes it first; the
request-size cap for these routes is ``max_media_request_bytes``). Everything here is
defensive: unknown formats, decompression bombs and malformed files become ``ToolError``s
with a stable code, never crashes.
"""

from __future__ import annotations

import base64
import binascii
import io
import re
import wave
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

from app.tools.base import ToolError

# Pillow refuses (DecompressionBombError) above 2x this; we refuse above it.
MAX_PIXELS = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
IMAGE_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp",
                 "GIF": "image/gif", "BMP": "image/bmp", "TIFF": "image/tiff"}
# 16 MiB of base64 decodes to 12 MiB: above the request cap anyway.
MAX_B64_CHARS = 16 * 1024 * 1024
_DATA_URL = re.compile(r"^data:[\w/+.-]+;base64,", re.I)


def b64_bytes(value: str, what: str = "file") -> bytes:
    """Base64 (optionally a data: URL) → bytes."""
    text = _DATA_URL.sub("", value.strip(), count=1)
    if len(text) > MAX_B64_CHARS:
        raise ToolError(f"The {what} is too large.", code="too_large")
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ToolError(f"The {what} is not valid base64.", code="invalid_media") from exc
    if not data:
        raise ToolError(f"The {what} is empty.", code="invalid_media")
    return data


# ============================================================================== images
@dataclass
class LoadedImage:
    image: Image.Image  # RGB, EXIF orientation applied
    format: str
    mime: str
    width: int
    height: int
    size_bytes: int
    raw: bytes
    has_alpha: bool
    mode: str
    exif: dict[str, Any] = field(default_factory=dict)


def load_image(value: str) -> LoadedImage:
    raw = b64_bytes(value, "image")
    try:
        img = Image.open(io.BytesIO(raw))
        fmt = (img.format or "").upper()
        if fmt not in IMAGE_FORMATS:
            raise ToolError(f"Unsupported image format '{fmt or 'unknown'}'. Use JPEG, PNG, "
                            "WEBP or GIF.", code="invalid_media")
        if img.width * img.height > MAX_PIXELS:
            raise ToolError("The image has too many pixels (over 40 megapixels).",
                            code="too_large")
        mode = img.mode
        exif = _exif(img)
        oriented: Image.Image = ImageOps.exif_transpose(img)
        has_alpha = oriented.mode in ("RGBA", "LA", "PA") or "transparency" in oriented.info
        if has_alpha:
            rgba = oriented.convert("RGBA")
            # Composite on white so transparent product cut-outs read as white background.
            base = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            rgb = Image.alpha_composite(base, rgba).convert("RGB")
        else:
            rgb = oriented.convert("RGB")
        rgb.load()
    except ToolError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError,
            SyntaxError) as exc:
        raise ToolError("The image could not be read. Is it a valid JPEG, PNG, WEBP or GIF?",
                        code="invalid_media") from exc
    return LoadedImage(image=rgb, format=fmt, mime=IMAGE_FORMATS[fmt], width=rgb.width,
                       height=rgb.height, size_bytes=len(raw), raw=raw, has_alpha=has_alpha,
                       mode=mode, exif=exif)


_GPS_TAG = 0x8825
_EXIF_IFD = 0x8769


def _exif(img: Image.Image) -> dict[str, Any]:
    try:
        ex = img.getexif()
    except Exception:  # corrupt EXIF must not fail the whole analysis
        return {}
    out: dict[str, Any] = {}
    for tag, val in ex.items():
        name = ExifTags.TAGS.get(tag, str(tag))
        if tag in (_GPS_TAG, _EXIF_IFD):
            continue
        out[name] = val
    try:
        out.update({ExifTags.TAGS.get(t, str(t)): v for t, v in ex.get_ifd(_EXIF_IFD).items()})
    except Exception:  # noqa: S110 - optional sub-IFD
        pass
    try:
        gps = ex.get_ifd(_GPS_TAG)
    except Exception:
        gps = {}
    if gps:
        out["_gps"] = {ExifTags.GPSTAGS.get(t, str(t)): v for t, v in gps.items()}
    return out


def gps_coordinates(exif: dict[str, Any]) -> tuple[float, float] | None:
    gps = exif.get("_gps") or {}
    try:
        lat, lon = gps["GPSLatitude"], gps["GPSLongitude"]

        def deg(v: Any) -> float:
            d, m, s = (float(x) for x in v)
            return d + m / 60 + s / 3600

        la, lo = deg(lat), deg(lon)
        if str(gps.get("GPSLatitudeRef", "N")).upper().startswith("S"):
            la = -la
        if str(gps.get("GPSLongitudeRef", "E")).upper().startswith("W"):
            lo = -lo
        if not (-90 <= la <= 90 and -180 <= lo <= 180):
            return None
        return la, lo
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


def thumb(img: Image.Image, max_side: int) -> Image.Image:
    """Downscaled copy (never upscaled) for analysis speed."""
    scale = max_side / max(img.width, img.height)
    if scale >= 1:
        return img
    size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    return img.resize(size, Image.Resampling.LANCZOS)


def as_array(img: Image.Image) -> np.ndarray:
    """RGB image → float array (h, w, 3) in 0..1."""
    arr: np.ndarray = np.asarray(img, dtype=np.float32) / 255.0
    return arr


def gray(rgb: np.ndarray) -> np.ndarray:
    return rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def laplacian_variance(g: np.ndarray) -> float:
    """Sharpness: variance of the 4-neighbour Laplacian on 0..255 grey."""
    x = g * 255.0
    lap = (x[1:-1, :-2] + x[1:-1, 2:] + x[:-2, 1:-1] + x[2:, 1:-1] - 4 * x[1:-1, 1:-1])
    return float(lap.var()) if lap.size else 0.0


def sobel_magnitude(g: np.ndarray) -> np.ndarray:
    p = np.pad(g, 1, mode="edge")
    gx = (p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[1:-1, :-2]
                                                       + p[2:, :-2])
    gy = (p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[:-2, 1:-1]
                                                       + p[:-2, 2:])
    mag: np.ndarray = np.hypot(gx, gy)
    return mag


def noise_sigma(g: np.ndarray) -> float:
    """Immerkaer's fast noise estimate (0..255 scale)."""
    x = g * 255.0
    if x.shape[0] < 3 or x.shape[1] < 3:
        return 0.0
    k = (x[:-2, :-2] - 2 * x[:-2, 1:-1] + x[:-2, 2:] - 2 * x[1:-1, :-2] + 4 * x[1:-1, 1:-1]
         - 2 * x[1:-1, 2:] + x[2:, :-2] - 2 * x[2:, 1:-1] + x[2:, 2:])
    h, w = x.shape
    return float(np.sqrt(np.pi / 2) * np.abs(k).sum() / (6 * (w - 2) * (h - 2)))


def colorfulness(rgb: np.ndarray) -> float:
    """Hasler & Süsstrunk (2003) colourfulness on 0..255: <15 dull, >80 very colourful."""
    r, g, b = (rgb[..., i] * 255.0 for i in range(3))
    rg, yb = r - g, 0.5 * (r + g) - b
    return float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))


def dominant_colors(img: Image.Image, k: int = 6) -> list[tuple[str, float]]:
    """Median-cut palette → [(hex, share 0..1)], most common first."""
    small = thumb(img, 160)
    q = small.quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette() or []
    counts = sorted(q.getcolors() or [], reverse=True)
    total = sum(c for c, _ in counts) or 1
    out = []
    for count, idx in counts:
        i = int(idx)  # type: ignore[call-overload]  # palette index for "P" images
        r, g, b = pal[i * 3: i * 3 + 3]
        out.append((f"#{r:02x}{g:02x}{b:02x}", count / total))
    return out


# --------------------------------------------------------------------------- colour maths
def hex_to_rgb(value: str) -> tuple[int, int, int]:
    v = value.strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", v):
        raise ValueError(f"not a hex colour: {value!r}")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def rgb_to_hex(rgb: tuple[float, float, float] | np.ndarray) -> str:
    r, g, b = (round(min(255.0, max(0.0, float(c)))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def rgb_to_lab(rgb01: np.ndarray) -> np.ndarray:
    """sRGB (…, 3) in 0..1 → CIE Lab (D65)."""
    lin = srgb_to_linear(np.asarray(rgb01, dtype=np.float64))
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]),
                     200 * (f[..., 1] - f[..., 2])], axis=-1)


def delta_e2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """CIEDE2000 colour difference; inputs broadcast (…, 3)."""
    L1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    L2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    cbar7 = ((c1 + c2) / 2) ** 7
    g = 0.5 * (1 - np.sqrt(cbar7 / (cbar7 + 25.0 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dl, dc = L2 - L1, c2p - c1p
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(c1p * c2p == 0, 0, dh)
    dH = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dh / 2))
    lbar, cbarp = (L1 + L2) / 2, (c1p + c2p) / 2
    hsum = h1p + h2p
    hbar = np.where(c1p * c2p == 0, hsum,
                    np.where(np.abs(h1p - h2p) <= 180, hsum / 2,
                             np.where(hsum < 360, (hsum + 360) / 2, (hsum - 360) / 2)))
    t = (1 - 0.17 * np.cos(np.radians(hbar - 30)) + 0.24 * np.cos(np.radians(2 * hbar))
         + 0.32 * np.cos(np.radians(3 * hbar + 6)) - 0.20 * np.cos(np.radians(4 * hbar - 63)))
    sl = 1 + 0.015 * (lbar - 50) ** 2 / np.sqrt(20 + (lbar - 50) ** 2)
    sc = 1 + 0.045 * cbarp
    sh = 1 + 0.015 * cbarp * t
    rt = (-2 * np.sqrt(cbarp ** 7 / (cbarp ** 7 + 25.0 ** 7))
          * np.sin(np.radians(60 * np.exp(-(((hbar - 275) / 25) ** 2)))))
    return np.asarray(np.sqrt((dl / sl) ** 2 + (dc / sc) ** 2 + (dH / sh) ** 2
                              + rt * (dc / sc) * (dH / sh)))


def relative_luminance(rgb255: tuple[int, int, int]) -> float:
    lin = srgb_to_linear(np.array(rgb255, dtype=np.float64) / 255.0)
    return float(lin @ np.array([0.2126, 0.7152, 0.0722]))


def contrast_ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


_NAMED = {
    "black": "#000000", "white": "#ffffff", "grey": "#808080", "silver": "#c0c0c0",
    "charcoal": "#36454f", "red": "#e53935", "maroon": "#800000", "crimson": "#dc143c",
    "orange": "#fb8c00", "amber": "#ffbf00", "gold": "#d4af37", "yellow": "#fdd835",
    "beige": "#f5f5dc", "cream": "#fffdd0", "brown": "#795548", "tan": "#d2b48c",
    "olive": "#808000", "lime": "#7cb342", "green": "#43a047", "forest green": "#228b22",
    "mint": "#98ff98", "teal": "#008080", "turquoise": "#40e0d0", "cyan": "#00bcd4",
    "sky blue": "#87ceeb", "blue": "#1e88e5", "navy": "#000080", "indigo": "#3f51b5",
    "purple": "#8e24aa", "lavender": "#b39ddb", "magenta": "#d81b60", "pink": "#f48fb1",
    "rose": "#e8a0a8", "coral": "#ff7f50", "salmon": "#fa8072", "peach": "#ffcba4",
    "khaki": "#c3b091", "slate": "#708090", "off-white": "#f4f1ea", "dark grey": "#404040",
    "light grey": "#d3d3d3",
}
_NAMED_LAB = rgb_to_lab(np.array([hex_to_rgb(h) for h in _NAMED.values()]) / 255.0)
_NAMED_KEYS = list(_NAMED)


def color_name(hex_value: str) -> str:
    lab = rgb_to_lab(np.array(hex_to_rgb(hex_value)) / 255.0)
    return _NAMED_KEYS[int(np.argmin(delta_e2000(lab[None, :], _NAMED_LAB)))]


# ============================================================================== audio
@dataclass
class LoadedAudio:
    samples: np.ndarray  # (channels, n) float32 in -1..1
    rate: int
    channels: int

    @property
    def duration_s(self) -> float:
        return float(self.samples.shape[1] / self.rate)

    def mono(self) -> np.ndarray:
        return np.asarray(self.samples.mean(axis=0), dtype=np.float32)


def load_wav(value: str, max_seconds: float = 600) -> LoadedAudio:
    raw = b64_bytes(value, "audio")
    try:
        with wave.open(io.BytesIO(raw), "rb") as w:
            ch, width, rate, n = (w.getnchannels(), w.getsampwidth(), w.getframerate(),
                                  w.getnframes())
            if not (1 <= ch <= 2) or rate < 8000 or rate > 192_000:
                raise ToolError("Send mono or stereo WAV at 8-192 kHz.", code="invalid_media")
            if n / rate > max_seconds:
                raise ToolError(f"Audio longer than {max_seconds:g} s; send a shorter clip.",
                                code="too_large")
            frames = w.readframes(n)
    except ToolError:
        raise
    except (wave.Error, EOFError, ValueError) as exc:
        raise ToolError("The audio must be a PCM WAV file (the app converts other formats in "
                        "the browser).", code="invalid_media") from exc
    if width == 1:
        data = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128) / 128
    elif width == 2:
        data = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768
    elif width == 3:
        b = np.frombuffer(frames[: len(frames) // 3 * 3], dtype=np.uint8).reshape(-1, 3)
        ints = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8)
                | (b[:, 2].astype(np.int32) << 16))
        ints = np.where(ints >= 1 << 23, ints - (1 << 24), ints)
        data = ints.astype(np.float32) / (1 << 23)
    elif width == 4:
        data = np.frombuffer(frames, dtype="<i4").astype(np.float32) / 2 ** 31
    else:
        raise ToolError("Unsupported WAV sample width.", code="invalid_media")
    usable = len(data) // ch * ch
    samples = data[:usable].reshape(-1, ch).T
    if samples.shape[1] < rate:
        raise ToolError("Audio is shorter than one second.", code="invalid_media")
    return LoadedAudio(samples=np.ascontiguousarray(samples), rate=rate, channels=ch)


def wav_bytes(samples: np.ndarray, rate: int) -> bytes:
    """(channels, n) or (n,) float → 16-bit PCM WAV bytes (used by tests and fixtures)."""
    arr = np.atleast_2d(np.asarray(samples, dtype=np.float64))
    pcm = (np.clip(arr, -1, 1) * 32767).astype("<i2").T.tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(arr.shape[0])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()
