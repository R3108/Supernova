"""Computer-vision tools that measure images locally (no AI service, no per-image cost).

| tool                    | technique                                                          |
|-------------------------|--------------------------------------------------------------------|
| image_inspector         | EXIF/GPS privacy, exposure clipping, Laplacian sharpness, noise    |
|                         | (Immerkaer), colourfulness (Hasler-Süsstrunk), median-cut palette, |
|                         | social-platform size fit, optional metadata-free copy              |
| product_photo_audit     | border-sampled background, foreground mask and bounding box,       |
|                         | marketplace rules (Amazon, Shopify, Etsy, eBay, Google Shopping)   |
| brand_color_check       | per-pixel CIEDE2000 distance to the brand palette, on-brand        |
|                         | coverage, off-brand colour clusters                                |
| smart_crop              | frequency-tuned saliency + edges + centre prior, integral-image    |
|                         | search for the best crop per aspect ratio                          |
| duplicate_image_finder  | perceptual hashes (pHash DCT, dHash) + colour histograms,          |
|                         | union-find duplicate clusters                                      |
| creative_scorer         | contrast, colour, clutter, focal strength, thirds, negative space, |
|                         | thumbnail legibility, placement fit and safe zones, ranked         |
| color_palette_designer  | OKLCH harmonies, tint/shade scales, WCAG contrast, colour-vision-  |
|                         | deficiency simulation (Machado 2009), CSS variables                |

The image tools are UI-only (their input is an image file); color_palette_designer works
from hex codes, so the assistant can use it in chat.
"""

from __future__ import annotations

import asyncio
import base64
import io
import math
import re
from fractions import Fraction
from typing import Literal

import numpy as np
from PIL import Image
from pydantic import Field, field_validator, model_validator

from app.media import (
    LoadedImage,
    as_array,
    color_name,
    colorfulness,
    contrast_ratio,
    delta_e2000,
    dominant_colors,
    gps_coordinates,
    gray,
    hex_to_rgb,
    laplacian_variance,
    linear_to_srgb,
    load_image,
    noise_sigma,
    rgb_to_hex,
    rgb_to_lab,
    sobel_magnitude,
    srgb_to_linear,
    thumb,
)
from app.tools.base import Tool, ToolContext, ToolError, ToolInput, ToolOutput

Severity = Literal["pass", "info", "low", "medium", "high", "critical"]
PENALTY = {"pass": 0, "info": 0, "low": 5, "medium": 12, "high": 25, "critical": 40}
IMAGE_FIELD = Field(min_length=20, max_length=16 * 1024 * 1024,
                    description="The image (JPEG, PNG, WEBP or GIF), base64 or a data: URL.")


def _r(x: float, n: int = 2) -> float:
    return round(float(x), n)


class Finding(ToolOutput):
    check: str
    severity: Severity
    detail: str
    recommendation: str


def _grade(findings: list[Finding]) -> tuple[int, str]:
    score = max(0, 100 - sum(PENALTY[f.severity] for f in findings))
    grade = "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 60 else \
        "D" if score >= 40 else "F"
    return score, grade


def _ratio_label(w: int, h: int) -> str:
    common = {"1:1": 1, "4:5": 0.8, "5:4": 1.25, "4:3": 4 / 3, "3:4": 0.75, "3:2": 1.5,
              "2:3": 2 / 3, "16:9": 16 / 9, "9:16": 9 / 16, "1.91:1": 1.91, "21:9": 21 / 9,
              "2:1": 2.0}
    r = w / h
    best = min(common, key=lambda k: abs(common[k] - r) / common[k])
    if abs(common[best] - r) / common[best] <= 0.02:
        return best
    f = Fraction(w, h).limit_denominator(20)
    return f"{f.numerator}:{f.denominator}"


def _sharpness(g: np.ndarray) -> tuple[float, str]:
    v = laplacian_variance(g)
    return v, "blurry" if v < 40 else "soft" if v < 110 else "sharp"


# ============================================================================ image inspector
PLATFORM_SPECS: list[tuple[str, int, int]] = [
    ("Instagram feed (4:5)", 1080, 1350), ("Square post (1:1)", 1080, 1080),
    ("Story / Reel / TikTok (9:16)", 1080, 1920), ("YouTube thumbnail (16:9)", 1280, 720),
    ("LinkedIn / Facebook link (1.91:1)", 1200, 628), ("Pinterest pin (2:3)", 1000, 1500),
    ("Website hero (16:9)", 1920, 1080), ("Marketplace main image (1:1)", 2000, 2000),
]


class InspectorInput(ToolInput):
    image_b64: str = IMAGE_FIELD
    filename: str = Field(default="", max_length=200, description="Original file name.")
    strip_metadata: bool = Field(default=False,
                                 description="Also return a copy with all metadata (EXIF, "
                                             "GPS) removed.")


class Swatch(ToolOutput):
    hex: str
    name: str
    share_pct: float


class PlatformFit(ToolOutput):
    platform: str
    size: str
    ratio_matches: bool
    resolution_ok: bool


class InspectorOutput(ToolOutput):
    filename: str
    format: str
    width: int
    height: int
    megapixels: float
    file_bytes: int
    aspect_ratio: str
    orientation: Literal["landscape", "portrait", "square"]
    has_transparency: bool
    color_mode: str
    camera: str | None
    taken_at: str | None
    software: str | None
    has_gps: bool
    gps_approx: list[float] | None
    brightness_pct: float
    contrast_pct: float
    clipped_shadows_pct: float
    clipped_highlights_pct: float
    sharpness: float
    sharpness_label: str
    noise: float
    colorfulness: float
    palette: list[Swatch]
    platforms: list[PlatformFit]
    findings: list[Finding]
    score: int
    grade: str
    clean_image_b64: str | None
    clean_mime: str | None


class ImageInspectorTool(Tool[InspectorInput, InspectorOutput]):
    name = "image_inspector"
    description = ("Inspect an image for publishing: size and aspect, camera and GPS metadata "
                   "(privacy), exposure and clipping, sharpness, noise, colourfulness, a "
                   "named colour palette, which social and web formats it fits, a quality "
                   "grade, and optionally a copy with all metadata stripped.")
    input_model = InspectorInput
    output_model = InspectorOutput
    category = "vision"
    exposure = "ui"
    timeout_s = 30.0

    async def run(self, args: InspectorInput, ctx: ToolContext) -> InspectorOutput:
        img = load_image(args.image_b64)
        return await asyncio.to_thread(inspect_image, img, args)


def _exif_text(v: object) -> str | None:
    if v is None:
        return None
    if isinstance(v, bytes):
        v = v.decode("utf-8", "ignore")
    t = str(v).replace("\x00", "").strip()
    return t[:80] or None


def inspect_image(img: LoadedImage, a: InspectorInput) -> InspectorOutput:
    w, h = img.width, img.height
    small = thumb(img.image, 1024)
    rgb = as_array(small)
    g = gray(rgb)
    sharp, sharp_label = _sharpness(g)
    noise = noise_sigma(g)
    shadows = float((g <= 2 / 255).mean() * 100)
    highlights = float((g >= 253 / 255).mean() * 100)
    bright, contrast = float(g.mean() * 100), float(g.std() * 100)
    pal = [Swatch(hex=hx, name=color_name(hx), share_pct=_r(s * 100, 1))
           for hx, s in dominant_colors(img.image, 6)]
    ex = img.exif
    make, model = _exif_text(ex.get("Make")), _exif_text(ex.get("Model"))
    camera = " ".join(x for x in (make, model) if x) or None
    if make and model and model.lower().startswith(make.lower()):
        camera = model
    gps = gps_coordinates(ex)
    has_gps = bool(ex.get("_gps"))
    fits: list[PlatformFit] = []
    for name, pw, ph in PLATFORM_SPECS:
        target = pw / ph
        ratio_ok = abs(w / h - target) / target <= 0.03
        cw, ch = (h * target, h) if w / h > target else (w, w / target)
        fits.append(PlatformFit(platform=name, size=f"{pw}x{ph}", ratio_matches=ratio_ok,
                                resolution_ok=cw >= pw * 0.98 and ch >= ph * 0.98))
    f: list[Finding] = []
    if has_gps:
        f.append(Finding(check="Location metadata", severity="high",
                         detail="GPS coordinates are embedded"
                                + (f" (about {gps[0]:.3f}, {gps[1]:.3f})" if gps else "") + ".",
                         recommendation="Strip metadata before publishing; it reveals where "
                                        "the photo was taken."))
    if camera or ex.get("DateTimeOriginal") or ex.get("Software"):
        f.append(Finding(check="Camera metadata", severity="info",
                         detail=f"EXIF present ({camera or 'device info'}).",
                         recommendation="Remove it for privacy if the source should not be "
                                        "identifiable."))
    if sharp_label == "blurry":
        f.append(Finding(check="Sharpness", severity="high", detail=f"Blurry (score "
                         f"{sharp:.0f}).", recommendation="Reshoot with a faster shutter or "
                                                         "check focus."))
    elif sharp_label == "soft":
        f.append(Finding(check="Sharpness", severity="low", detail=f"Slightly soft (score "
                         f"{sharp:.0f}).", recommendation="Apply light sharpening before "
                                                         "export."))
    if highlights > 5:
        f.append(Finding(check="Blown highlights", severity="medium",
                         detail=f"{highlights:.1f}% of pixels are pure white.",
                         recommendation="Lower exposure or recover highlights."))
    if shadows > 8:
        f.append(Finding(check="Crushed shadows", severity="low",
                         detail=f"{shadows:.1f}% of pixels are pure black.",
                         recommendation="Lift shadows unless the black is intentional."))
    if bright < 25:
        f.append(Finding(check="Exposure", severity="medium", detail=f"Dark image "
                         f"(brightness {bright:.0f}%).", recommendation="Brighten by about "
                                                                       "half a stop."))
    elif bright > 82:
        f.append(Finding(check="Exposure", severity="low", detail=f"Very bright image "
                         f"({bright:.0f}%).", recommendation="Check it is not washed out."))
    if contrast < 12:
        f.append(Finding(check="Contrast", severity="low", detail=f"Flat image (contrast "
                         f"{contrast:.0f}%).", recommendation="Add contrast or a tone "
                                                             "curve."))
    if noise > 8:
        f.append(Finding(check="Noise", severity="medium" if noise > 14 else "low",
                         detail=f"Visible noise (sigma {noise:.1f}).",
                         recommendation="Use more light or lower ISO; denoise gently."))
    if max(w, h) < 1080:
        f.append(Finding(check="Resolution", severity="medium",
                         detail=f"Only {w}x{h}px; most platforms want 1080px or more.",
                         recommendation="Use the original, larger file."))
    if img.mode == "CMYK":
        f.append(Finding(check="Colour mode", severity="medium", detail="CMYK image.",
                         recommendation="Convert to sRGB for screens; CMYK shifts colours "
                                        "online."))
    if img.size_bytes > 5 * 1024 * 1024:
        f.append(Finding(check="File size", severity="low",
                         detail=f"{img.size_bytes / 1048576:.1f} MB.",
                         recommendation="Compress (WebP or JPEG quality 80-85) for faster "
                                        "pages."))
    if not [x for x in f if x.severity not in ("info",)]:
        f.append(Finding(check="Quality", severity="pass", detail="No quality problems found.",
                         recommendation=""))
    score, grade = _grade(f)
    clean = clean_mime = None
    if a.strip_metadata:
        buf = io.BytesIO()
        if img.format == "PNG" or img.has_alpha:
            Image.open(io.BytesIO(img.raw)).convert("RGBA" if img.has_alpha else "RGB") \
                .save(buf, "PNG", optimize=True)
            clean_mime = "image/png"
        else:
            img.image.save(buf, "JPEG", quality=92, optimize=True)
            clean_mime = "image/jpeg"
        clean = base64.b64encode(buf.getvalue()).decode("ascii")
    orient: Literal["landscape", "portrait", "square"] = (
        "square" if abs(w - h) <= 0.01 * max(w, h) else "landscape" if w > h else "portrait")
    return InspectorOutput(
        filename=a.filename, format=img.format, width=w, height=h,
        megapixels=_r(w * h / 1e6, 2), file_bytes=img.size_bytes, aspect_ratio=_ratio_label(w, h),
        orientation=orient, has_transparency=img.has_alpha, color_mode=img.mode,
        camera=camera, taken_at=_exif_text(ex.get("DateTimeOriginal") or ex.get("DateTime")),
        software=_exif_text(ex.get("Software")), has_gps=has_gps,
        gps_approx=[_r(gps[0], 2), _r(gps[1], 2)] if gps else None,
        brightness_pct=_r(bright, 1), contrast_pct=_r(contrast, 1),
        clipped_shadows_pct=_r(shadows, 2), clipped_highlights_pct=_r(highlights, 2),
        sharpness=_r(sharp, 1), sharpness_label=sharp_label, noise=_r(noise, 2),
        colorfulness=_r(colorfulness(rgb), 1), palette=pal, platforms=fits, findings=f,
        score=score, grade=grade, clean_image_b64=clean, clean_mime=clean_mime)


# ============================================================================ product photo audit
Marketplace = Literal["amazon", "shopify", "etsy", "ebay", "google_shopping"]


class ProductAuditInput(ToolInput):
    image_b64: str = IMAGE_FIELD
    marketplace: Marketplace = Field(default="amazon", description="Where the photo will be "
                                                                   "listed.")
    main_image: bool = Field(default=True, description="Audit as the main (hero) image; "
                                                       "secondary images have looser rules.")


class ProductAuditOutput(ToolOutput):
    marketplace: str
    width: int
    height: int
    background_hex: str
    background_pure_white_pct: float
    background_uniformity_pct: float
    product_box: list[int] | None
    product_fill_pct: float
    product_area_pct: float
    center_offset_pct: float
    sharpness_label: str
    findings: list[Finding]
    score: int
    grade: str
    requirements: list[str]


class ProductPhotoAuditTool(Tool[ProductAuditInput, ProductAuditOutput]):
    name = "product_photo_audit"
    description = ("Check a product photo against marketplace image rules (Amazon, Shopify, "
                   "Etsy, eBay, Google Shopping): pure-white background, how much of the frame "
                   "the product fills, centring, cropped edges, resolution for zoom, colour "
                   "mode, sharpness and white balance. Returns pass/fail findings and the "
                   "product's bounding box.")
    input_model = ProductAuditInput
    output_model = ProductAuditOutput
    category = "vision"
    exposure = "ui"
    timeout_s = 30.0

    async def run(self, args: ProductAuditInput, ctx: ToolContext) -> ProductAuditOutput:
        img = load_image(args.image_b64)
        return await asyncio.to_thread(audit_product, img, args)


REQUIREMENTS: dict[str, list[str]] = {
    "amazon": ["Main image: pure white background (RGB 255,255,255)",
               "Product fills at least 85% of the frame", "1000 px or more on the longest "
               "side to enable zoom (1600+ recommended)", "JPEG, PNG, TIFF or GIF; sRGB",
               "No text, logos, borders or watermarks"],
    "shopify": ["Square 2048x2048 px recommended", "At least 800 px for zoom",
                "Same aspect ratio and background across a product's images"],
    "etsy": ["At least 2000 px on the shortest side recommended", "4:3 landscape shows best "
             "in search thumbnails", "Natural light, uncluttered background"],
    "ebay": ["At least 500 px on the longest side (1600 recommended)",
             "No borders, text or stock photos for used items", "Plain, light background"],
    "google_shopping": ["At least 100x100 px (250x250 for apparel); 800+ recommended",
                        "No promotional text, watermarks or borders",
                        "Solid white, grey or light background"],
}


def foreground_box(rgb255: np.ndarray, bg: np.ndarray, tol: float = 18.0
                   ) -> tuple[np.ndarray, tuple[int, int, int, int] | None]:
    diff = np.abs(rgb255 - bg[None, None, :]).max(axis=2)
    mask = diff > tol
    h, w = mask.shape
    rows = np.where(mask.sum(axis=1) > max(1, 0.004 * w))[0]
    cols = np.where(mask.sum(axis=0) > max(1, 0.004 * h))[0]
    if rows.size == 0 or cols.size == 0:
        return mask, None
    return mask, (int(cols[0]), int(rows[0]), int(cols[-1] - cols[0] + 1),
                  int(rows[-1] - rows[0] + 1))


def audit_product(img: LoadedImage, a: ProductAuditInput) -> ProductAuditOutput:
    w, h = img.width, img.height
    small = thumb(img.image, 800)
    sw, sh = small.size
    rgb255 = np.asarray(small, dtype=np.float32)
    band = max(2, round(0.02 * min(sw, sh)))
    border = np.concatenate([rgb255[:band].reshape(-1, 3), rgb255[-band:].reshape(-1, 3),
                             rgb255[:, :band].reshape(-1, 3), rgb255[:, -band:].reshape(-1, 3)])
    bg = np.median(border, axis=0)
    pure = float((border >= 254.5).all(axis=1).mean() * 100)
    near_white = float((border >= 245).all(axis=1).mean() * 100)
    uniform = float((np.abs(border - bg).max(axis=1) <= 12).mean() * 100)
    mask, box = foreground_box(rgb255, bg)
    scale = w / sw
    fill = area = offset = 0.0
    obox = None
    touches = False
    if box:
        bx, by, bw, bh = box
        fill = max(bw / sw, bh / sh) * 100
        area = float(mask.mean() * 100)
        cx, cy = bx + bw / 2, by + bh / 2
        offset = math.hypot((cx - sw / 2) / sw, (cy - sh / 2) / sh) * 100
        touches = bx <= 1 or by <= 1 or bx + bw >= sw - 1 or by + bh >= sh - 1
        obox = [round(bx * scale), round(by * scale), round(bw * scale), round(bh * scale)]
    _, sharp_label = _sharpness(gray(as_array(thumb(img.image, 1024))))
    mp, main = a.marketplace, a.main_image
    f: list[Finding] = []
    longest, shortest = max(w, h), min(w, h)
    if box is None:
        f.append(Finding(check="Product detection", severity="high",
                         detail="No product stands out from the background.",
                         recommendation="Shoot the product against a contrasting, plain "
                                        "background."))
    if mp == "amazon" and main:
        if pure >= 97:
            f.append(Finding(check="White background", severity="pass",
                             detail=f"{pure:.0f}% of the border is pure white.",
                             recommendation=""))
        elif near_white >= 90:
            f.append(Finding(check="White background", severity="medium",
                             detail=f"Near-white but not pure (background {rgb_to_hex(bg)}).",
                             recommendation="Set the background to exactly RGB 255,255,255 "
                                            "(levels or a white-point adjustment)."))
        else:
            f.append(Finding(check="White background", severity="high",
                             detail=f"Background is {rgb_to_hex(bg)} ({color_name(rgb_to_hex(bg))})"
                                    ", not white.",
                             recommendation="Amazon rejects main images without a pure white "
                                            "background: remove the background."))
        if box is not None and fill < 85:
            f.append(Finding(check="Product fill", severity="medium",
                             detail=f"Product spans {fill:.0f}% of the frame (needs 85%+).",
                             recommendation="Crop tighter around the product."))
        if longest < 1000:
            f.append(Finding(check="Zoom resolution", severity="high",
                             detail=f"Longest side {longest}px; zoom needs 1000px+.",
                             recommendation="Export at 1600-2000px."))
        elif longest < 1600:
            f.append(Finding(check="Zoom resolution", severity="low",
                             detail=f"Longest side {longest}px (1600+ recommended).",
                             recommendation="Export larger for a crisper zoom."))
        if longest > 10000:
            f.append(Finding(check="Maximum size", severity="medium",
                             detail="Longer than 10,000px.", recommendation="Resize down."))
        if img.format == "WEBP":
            f.append(Finding(check="File format", severity="medium", detail="WEBP upload.",
                             recommendation="Amazon accepts JPEG, PNG, TIFF or GIF."))
    elif mp == "shopify":
        if abs(w - h) > 0.02 * longest:
            f.append(Finding(check="Aspect ratio", severity="low",
                             detail=f"{_ratio_label(w, h)}, not square.",
                             recommendation="Use 1:1 (2048x2048) so the product grid lines "
                                            "up."))
        if longest < 800:
            f.append(Finding(check="Zoom resolution", severity="medium",
                             detail=f"{longest}px; zoom needs 800px+.",
                             recommendation="Export at 2048px."))
    elif mp == "etsy":
        if shortest < 2000:
            f.append(Finding(check="Resolution", severity="low" if shortest >= 1000
                             else "medium", detail=f"Shortest side {shortest}px (2000+ "
                                                   "recommended).",
                             recommendation="Upload the full-resolution original."))
        if main and not (1.2 <= w / h <= 1.45):
            f.append(Finding(check="Thumbnail crop", severity="info",
                             detail="Etsy search crops thumbnails towards 4:3.",
                             recommendation="Keep the product centred with space around it."))
    elif mp == "ebay":
        if longest < 500:
            f.append(Finding(check="Minimum size", severity="high",
                             detail=f"{longest}px; eBay requires 500px+.",
                             recommendation="Use a larger photo (1600px recommended)."))
        elif longest < 1600:
            f.append(Finding(check="Zoom resolution", severity="low",
                             detail=f"{longest}px (1600 recommended).",
                             recommendation="Upload a larger photo."))
    elif mp == "google_shopping":
        if shortest < 100:
            f.append(Finding(check="Minimum size", severity="high",
                             detail=f"{w}x{h}px is below 100x100.",
                             recommendation="Upload at least 800x800."))
        elif shortest < 800:
            f.append(Finding(check="Resolution", severity="low", detail=f"{w}x{h}px.",
                             recommendation="800px+ is recommended."))
    if mp != "amazon" or not main:
        if uniform < 70:
            f.append(Finding(check="Background", severity="low",
                             detail=f"Busy background ({uniform:.0f}% uniform edge).",
                             recommendation="A plain light background converts better."))
    if touches and box is not None:
        f.append(Finding(check="Cropped product", severity="medium",
                         detail="The product touches the edge of the frame.",
                         recommendation="Leave a small margin so nothing looks cut off."))
    if offset > 10 and box is not None:
        f.append(Finding(check="Centring", severity="low",
                         detail=f"Product is {offset:.0f}% off centre.",
                         recommendation="Centre the product for consistent grids."))
    if area and area < 15 and box is not None:
        f.append(Finding(check="Product size", severity="medium",
                         detail=f"Product covers only {area:.0f}% of the image.",
                         recommendation="Fill more of the frame; small products look cheap "
                                        "in search results."))
    if sharp_label != "sharp":
        f.append(Finding(check="Sharpness", severity="high" if sharp_label == "blurry"
                         else "low", detail=f"Image is {sharp_label}.",
                         recommendation="Use a tripod and focus on the product label."))
    cast = float(bg.max() - bg.min())
    if near_white >= 60 and cast > 6:
        f.append(Finding(check="White balance", severity="low",
                         detail=f"Background has a colour cast ({rgb_to_hex(bg)}).",
                         recommendation="Correct white balance so whites are neutral."))
    if img.mode == "CMYK":
        f.append(Finding(check="Colour mode", severity="medium", detail="CMYK file.",
                         recommendation="Convert to sRGB."))
    if not [x for x in f if x.severity not in ("pass", "info")]:
        f.append(Finding(check="Marketplace rules", severity="pass",
                         detail="Meets the measurable requirements.", recommendation=""))
    score, grade = _grade(f)
    return ProductAuditOutput(
        marketplace=mp, width=w, height=h, background_hex=rgb_to_hex(bg),
        background_pure_white_pct=_r(pure, 1), background_uniformity_pct=_r(uniform, 1),
        product_box=obox, product_fill_pct=_r(fill, 1), product_area_pct=_r(area, 1),
        center_offset_pct=_r(offset, 1), sharpness_label=sharp_label, findings=f, score=score,
        grade=grade, requirements=REQUIREMENTS[mp])


# ============================================================================ brand colour check
HEX_RE = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


class BrandColor(ToolInput):
    name: str = Field(default="", max_length=60, description="Colour name, e.g. 'Primary'.")
    hex: str = Field(min_length=3, max_length=7, description="Hex value, e.g. #1E88E5.")

    @field_validator("hex")
    @classmethod
    def _hex(cls, v: str) -> str:
        if not HEX_RE.match(v):
            raise ValueError("use a hex colour like #1E88E5")
        return rgb_to_hex(hex_to_rgb(v))


class BrandInput(ToolInput):
    image_b64: str = IMAGE_FIELD
    brand_colors: list[BrandColor] = Field(min_length=1, max_length=12,
                                           description="The brand palette.")
    tolerance_delta_e: float = Field(default=10, ge=1, le=40,
                                     description="Max CIEDE2000 distance that still counts as "
                                                 "on-brand (5 strict, 10 normal, 15 loose).")
    ignore_neutrals: bool = Field(default=True,
                                  description="Ignore white, grey and black pixels (paper, "
                                              "backgrounds, text).")


class BrandUse(ToolOutput):
    name: str
    hex: str
    coverage_pct: float


class OffBrand(ToolOutput):
    hex: str
    name: str
    share_pct: float
    nearest_brand: str
    delta_e: float


class BrandOutput(ToolOutput):
    on_brand_pct: float
    pixels_considered_pct: float
    brand_usage: list[BrandUse]
    off_brand_colors: list[OffBrand]
    unused_brand_colors: list[str]
    score: int
    verdict: Literal["on brand", "mostly on brand", "off brand"]
    insights: list[str]


class BrandColorCheckTool(Tool[BrandInput, BrandOutput]):
    name = "brand_color_check"
    description = ("Check whether a design, ad, packaging shot or social post uses the brand "
                   "palette: perceptual (CIEDE2000) distance of every pixel to the brand "
                   "colours, on-brand coverage, which brand colours are used or missing, and "
                   "the off-brand colours to fix.")
    input_model = BrandInput
    output_model = BrandOutput
    category = "vision"
    exposure = "ui"
    timeout_s = 30.0

    async def run(self, args: BrandInput, ctx: ToolContext) -> BrandOutput:
        img = load_image(args.image_b64)
        return await asyncio.to_thread(check_brand, img, args)


def check_brand(img: LoadedImage, a: BrandInput) -> BrandOutput:
    px = as_array(thumb(img.image, 180)).reshape(-1, 3).astype(np.float64)
    lab = rgb_to_lab(px)
    brand_rgb = np.array([hex_to_rgb(c.hex) for c in a.brand_colors]) / 255.0
    brand_lab = rgb_to_lab(brand_rgb)
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    brand_neutral = np.hypot(brand_lab[:, 1], brand_lab[:, 2]) < 8
    keep = np.ones(len(px), dtype=bool)
    if a.ignore_neutrals:
        keep = chroma >= 8
        # Neutral pixels still count when the brand itself defines that neutral.
        if brand_neutral.any():
            d_neutral = delta_e2000(lab[:, None, :], brand_lab[None, brand_neutral, :])
            keep |= (d_neutral.min(axis=1) <= a.tolerance_delta_e / 2) & (chroma < 8)
    considered = lab[keep]
    names = [c.name or c.hex for c in a.brand_colors]
    if considered.size == 0:
        raise ToolError("The image is entirely neutral (white, grey, black); there is no "
                        "colour to compare. Turn off ignore_neutrals.", code="invalid_media")
    d = delta_e2000(considered[:, None, :], brand_lab[None, :, :])
    nearest = d.argmin(axis=1)
    dmin = d.min(axis=1)
    on = dmin <= a.tolerance_delta_e
    on_pct = float(on.mean() * 100)
    usage = [BrandUse(name=names[i], hex=a.brand_colors[i].hex,
                      coverage_pct=_r(float(((nearest == i) & on).mean() * 100), 1))
             for i in range(len(names))]
    off_px = px[keep][~on]
    off: list[OffBrand] = []
    if off_px.size:
        bins = np.floor(off_px * 7.999).astype(int)
        codes = bins[:, 0] * 64 + bins[:, 1] * 8 + bins[:, 2]
        uniq, counts = np.unique(codes, return_counts=True)
        for code, cnt in sorted(zip(uniq, counts, strict=True), key=lambda t: -t[1])[:5]:
            share = cnt / len(considered) * 100
            if share < 1:
                break
            mean = off_px[codes == code].mean(axis=0)
            mlab = rgb_to_lab(mean)
            dd = delta_e2000(mlab[None, :], brand_lab)
            j = int(dd.argmin())
            hx = rgb_to_hex(mean * 255)
            off.append(OffBrand(hex=hx, name=color_name(hx), share_pct=_r(share, 1),
                                nearest_brand=names[j], delta_e=_r(float(dd[j]), 1)))
    unused = [u.name for u in usage if u.coverage_pct < 0.5]
    score = round(on_pct)
    verdict: Literal["on brand", "mostly on brand", "off brand"] = (
        "on brand" if on_pct >= 85 else "mostly on brand" if on_pct >= 60 else "off brand")
    tips = [f"{on_pct:.0f}% of the coloured area is within ΔE {a.tolerance_delta_e:g} of the "
            "brand palette."]
    for o in off[:3]:
        tips.append(f"Off-brand {o.name} {o.hex} covers {o.share_pct:.0f}%: closest brand "
                    f"colour is {o.nearest_brand} (ΔE {o.delta_e:.0f}).")
    if unused and len(unused) < len(names):
        tips.append("Not used: " + ", ".join(unused) + ".")
    return BrandOutput(on_brand_pct=_r(on_pct, 1),
                       pixels_considered_pct=_r(float(keep.mean() * 100), 1),
                       brand_usage=usage, off_brand_colors=off, unused_brand_colors=unused,
                       score=score, verdict=verdict, insights=tips)


# ============================================================================ saliency
def saliency_map(img: Image.Image, side: int = 256) -> np.ndarray:
    """Frequency-tuned saliency (Achanta 2009) + edge energy + a mild centre prior, 0..1."""
    small = thumb(img, side)
    rgb = as_array(small).astype(np.float64)
    lab = rgb_to_lab(rgb)
    k = 5
    pad = np.pad(lab, ((k // 2, k // 2), (k // 2, k // 2), (0, 0)), mode="edge")
    cs = pad.cumsum(axis=0).cumsum(axis=1)
    cs = np.pad(cs, ((1, 0), (1, 0), (0, 0)))
    h, w = lab.shape[:2]
    blur = (cs[k:k + h, k:k + w] - cs[:h, k:k + w] - cs[k:k + h, :w] + cs[:h, :w]) / (k * k)
    ft = np.linalg.norm(blur - lab.reshape(-1, 3).mean(axis=0), axis=2)
    edges = sobel_magnitude(gray(rgb.astype(np.float32)))
    yy, xx = np.mgrid[0:h, 0:w]
    centre = np.exp(-(((xx - w / 2) / (0.6 * w)) ** 2 + ((yy - h / 2) / (0.6 * h)) ** 2))

    def norm(x: np.ndarray) -> np.ndarray:
        rng = float(x.max() - x.min())
        return (x - x.min()) / rng if rng > 1e-9 else np.zeros_like(x)

    s = 0.6 * norm(ft) + 0.3 * norm(edges) + 0.1 * centre
    return norm(s)


# ============================================================================ smart crop
PRESET_RATIOS = {"1:1": (1, 1), "4:5": (4, 5), "9:16": (9, 16), "16:9": (16, 9),
                 "1.91:1": (191, 100), "2:3": (2, 3), "3:2": (3, 2), "4:3": (4, 3),
                 "3:1": (3, 1)}
TARGET_SIZES = {"1:1": (1080, 1080), "4:5": (1080, 1350), "9:16": (1080, 1920),
                "16:9": (1920, 1080), "1.91:1": (1200, 628), "2:3": (1000, 1500),
                "3:2": (1500, 1000), "4:3": (1600, 1200), "3:1": (1500, 500)}
RATIO_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s*$")


class CropInput(ToolInput):
    image_b64: str = IMAGE_FIELD
    ratios: list[str] = Field(default_factory=lambda: ["1:1", "4:5", "9:16", "16:9",
                                                       "1.91:1"],
                              min_length=1, max_length=10,
                              description="Aspect ratios as W:H, e.g. 4:5 or 1.91:1.")
    zoom: float = Field(default=1.0, ge=0.4, le=1.0,
                        description="1 = largest possible crop; lower zooms in on the "
                                    "subject.")

    @field_validator("ratios")
    @classmethod
    def _ratios(cls, v: list[str]) -> list[str]:
        for r in v:
            m = RATIO_RE.match(r)
            if not m or float(m.group(1)) <= 0 or float(m.group(2)) <= 0:
                raise ValueError(f"bad ratio {r!r}; use W:H such as 4:5")
            q = float(m.group(1)) / float(m.group(2))
            if not 0.2 <= q <= 6:
                raise ValueError(f"ratio {r!r} is too extreme")
        return v


class CropBox(ToolOutput):
    ratio: str
    x: int
    y: int
    width: int
    height: int
    saliency_kept_pct: float
    export_size: str
    upscale_needed: bool


class CropOutput(ToolOutput):
    width: int
    height: int
    focal_point: list[float]
    crops: list[CropBox]
    insights: list[str]


class SmartCropTool(Tool[CropInput, CropOutput]):
    name = "smart_crop"
    description = ("Reframe one image for every channel: finds the visually important area "
                   "(saliency, edges) and returns the best crop box for each aspect ratio "
                   "(1:1, 4:5, 9:16, 16:9, 1.91:1 or custom) with how much of the subject "
                   "each crop keeps and whether it needs upscaling.")
    input_model = CropInput
    output_model = CropOutput
    category = "vision"
    exposure = "ui"
    timeout_s = 30.0

    async def run(self, args: CropInput, ctx: ToolContext) -> CropOutput:
        img = load_image(args.image_b64)
        return await asyncio.to_thread(smart_crop, img, args)


def smart_crop(img: LoadedImage, a: CropInput) -> CropOutput:
    sal = saliency_map(img.image)
    sh, sw = sal.shape
    total = float(sal.sum()) or 1.0
    ii = np.pad(sal.cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    ys, xs = np.mgrid[0:sh, 0:sw]
    fx, fy = float((sal * xs).sum() / total / sw), float((sal * ys).sum() / total / sh)
    W, H = img.width, img.height
    crops: list[CropBox] = []
    for label in a.ratios:
        m = RATIO_RE.match(label)
        assert m
        rw, rh = float(m.group(1)), float(m.group(2))
        q = rw / rh
        cw, ch = (sh * q, float(sh)) if sw / sh > q else (float(sw), sw / q)
        cw, ch = max(1, int(cw * a.zoom)), max(1, int(ch * a.zoom))
        best, bx, by = -1.0, 0, 0
        step_x = max(1, (sw - cw) // 200 or 1)
        step_y = max(1, (sh - ch) // 200 or 1)
        for y in range(0, sh - ch + 1, step_y):
            row = ii[y + ch, cw:sw + 1] - ii[y, cw:sw + 1] - ii[y + ch, 0:sw - cw + 1] \
                + ii[y, 0:sw - cw + 1]
            row = row[::step_x]
            j = int(row.argmax())
            if row[j] > best:
                best, bx, by = float(row[j]), j * step_x, y
        sx, sy = W / sw, H / sh
        ox, oy = round(bx * sx), round(by * sy)
        ow = min(W - ox, round(cw * sx))
        oh = min(H - oy, round(ch * sy))
        tw, th = TARGET_SIZES.get(label.replace(" ", "")) or (
            (1080, round(1080 / q)) if q <= 1 else (round(1080 * q), 1080))
        crops.append(CropBox(ratio=label, x=ox, y=oy, width=ow, height=oh,
                             saliency_kept_pct=_r(100 * best / total, 1),
                             export_size=f"{tw}x{th}", upscale_needed=ow < tw * 0.98))
    tips = []
    weak = [c for c in crops if c.saliency_kept_pct < 60]
    if weak:
        tips.append("Tight formats lose the subject: " + ", ".join(
            f"{c.ratio} keeps {c.saliency_kept_pct:.0f}%" for c in weak)
            + ". Consider a different shot or extending the background.")
    up = [c.ratio for c in crops if c.upscale_needed]
    if up:
        tips.append("Upscaling needed for " + ", ".join(up) + ": use a larger original.")
    thirds = min(math.hypot(fx - tx, fy - ty) for tx in (1 / 3, 2 / 3) for ty in (1 / 3, 2 / 3))
    if thirds < 0.08:
        tips.append("The subject sits on a rule-of-thirds point: a strong composition.")
    return CropOutput(width=W, height=H, focal_point=[_r(fx, 3), _r(fy, 3)], crops=crops,
                      insights=tips)


# ============================================================================ duplicates
class NamedImage(ToolInput):
    name: str = Field(min_length=1, max_length=200, description="File name or ID.")
    image_b64: str = IMAGE_FIELD


class DupInput(ToolInput):
    images: list[NamedImage] = Field(min_length=2, max_length=60,
                                     description="Images to compare (the app sends small "
                                                 "previews).")
    threshold: int = Field(default=10, ge=0, le=32,
                           description="Max pHash bit difference (of 64) to call two images "
                                       "near-duplicates.")


class HashedImage(ToolOutput):
    name: str
    width: int
    height: int
    phash: str
    dhash: str


class ImagePair(ToolOutput):
    a: str
    b: str
    phash_distance: int
    dhash_distance: int
    color_similarity: float
    similarity_pct: float
    relation: Literal["identical", "near duplicate", "similar"]


class DupOutput(ToolOutput):
    images: list[HashedImage]
    pairs: list[ImagePair]
    clusters: list[list[str]]
    redundant: list[str]
    insights: list[str]


class DuplicateImageFinderTool(Tool[DupInput, DupOutput]):
    name = "duplicate_image_finder"
    description = ("Find duplicate and near-duplicate images in a set (product catalogs, "
                   "asset libraries, user uploads): perceptual hashes survive resizing, "
                   "recompression and small edits. Returns similar pairs, duplicate clusters "
                   "and which copies are redundant.")
    input_model = DupInput
    output_model = DupOutput
    category = "vision"
    exposure = "ui"
    timeout_s = 40.0

    async def run(self, args: DupInput, ctx: ToolContext) -> DupOutput:
        names = [i.name for i in args.images]
        if len({n.lower() for n in names}) != len(names):
            raise ToolError("Image names must be unique.", code="invalid_arguments")
        loaded = [load_image(i.image_b64) for i in args.images]
        return await asyncio.to_thread(find_duplicates, loaded, names, args.threshold)


_DCT = np.array([[math.cos(math.pi * (2 * x + 1) * u / 64) for x in range(32)]
                 for u in range(32)])


def phash(img: Image.Image) -> int:
    g = np.asarray(img.convert("L").resize((32, 32), Image.Resampling.LANCZOS),
                   dtype=np.float64)
    low = (_DCT @ g @ _DCT.T)[:8, :8].flatten()
    med = np.median(low[1:])
    return int("".join("1" if v > med else "0" for v in low), 2)


def dhash(img: Image.Image) -> int:
    g = np.asarray(img.convert("L").resize((9, 8), Image.Resampling.LANCZOS),
                   dtype=np.float64)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def _hist(img: Image.Image) -> np.ndarray:
    a = (np.asarray(thumb(img, 64), dtype=np.int64) // 32).reshape(-1, 3)
    h = np.bincount(a[:, 0] * 64 + a[:, 1] * 8 + a[:, 2], minlength=512).astype(np.float64)
    return h / (np.linalg.norm(h) or 1)


def find_duplicates(imgs: list[LoadedImage], names: list[str], threshold: int) -> DupOutput:
    ph = [phash(i.image) for i in imgs]
    dh = [dhash(i.image) for i in imgs]
    hs = [_hist(i.image) for i in imgs]
    n = len(imgs)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    pairs: list[ImagePair] = []
    for i in range(n):
        for j in range(i + 1, n):
            pd = bin(ph[i] ^ ph[j]).count("1")
            dd = bin(dh[i] ^ dh[j]).count("1")
            cs = float(hs[i] @ hs[j])
            relation: Literal["identical", "near duplicate", "similar"] | None = None
            if pd <= 2 and dd <= 4:
                relation = "identical"
            elif pd <= threshold or (dd <= threshold and pd <= threshold + 4):
                relation = "near duplicate"
            elif pd <= threshold + 8 and cs >= 0.9:
                relation = "similar"
            if relation is None:
                continue
            if relation != "similar":
                parent[find(i)] = find(j)
            pairs.append(ImagePair(a=names[i], b=names[j], phash_distance=pd,
                                   dhash_distance=dd, color_similarity=_r(cs, 3),
                                   similarity_pct=_r(100 * (1 - (pd + dd) / 128), 1),
                                   relation=relation))
    pairs.sort(key=lambda p: (p.phash_distance + p.dhash_distance, p.a))
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    clusters = [[names[i] for i in g] for g in groups.values() if len(g) > 1]
    redundant: list[str] = []
    for g in groups.values():
        if len(g) > 1:
            keep = max(g, key=lambda i: (imgs[i].width * imgs[i].height, imgs[i].size_bytes))
            redundant += [names[i] for i in g if i != keep]
    tips = [f"{len(clusters)} duplicate group(s) across {n} images; {len(redundant)} "
            "redundant cop(ies) could be removed (keeping the largest of each)."]
    if not clusters:
        tips = [f"No duplicates among {n} images at threshold {threshold}."]
    if any(p.relation == "similar" for p in pairs):
        tips.append("'Similar' pairs share composition and colours but differ in content: "
                    "review them by eye (variants, burst shots).")
    return DupOutput(images=[HashedImage(name=names[i], width=imgs[i].width,
                                         height=imgs[i].height, phash=f"{ph[i]:016x}",
                                         dhash=f"{dh[i]:016x}") for i in range(n)],
                     pairs=pairs[:200], clusters=clusters, redundant=redundant, insights=tips)


# ============================================================================ creative scorer
PLACEMENT_RATIOS = {"feed": [1.0, 0.8], "story": [9 / 16], "thumbnail": [16 / 9],
                    "display_banner": [300 / 250, 728 / 90, 160 / 600, 1.91],
                    "print": [210 / 297, 297 / 210]}


class CreativeInput(ToolInput):
    images: list[NamedImage] = Field(min_length=1, max_length=6,
                                     description="One to six creatives to score and rank.")
    placement: Literal["feed", "story", "thumbnail", "display_banner", "print"] = Field(
        default="feed", description="Where the creative will run.")


class CreativeScore(ToolOutput):
    name: str
    rank: int
    score: int
    factors: dict[str, int]
    metrics: dict[str, float]
    focal_point: list[float]
    strengths: list[str]
    fixes: list[str]


class CreativeOutput(ToolOutput):
    placement: str
    creatives: list[CreativeScore]
    winner: str
    insights: list[str]


class CreativeScorerTool(Tool[CreativeInput, CreativeOutput]):
    name = "creative_scorer"
    description = ("Score ad creatives, thumbnails and social posts before spending on them: "
                   "contrast, colour, clutter, focal point strength, rule of thirds, space "
                   "for copy, legibility at thumbnail size, aspect fit and platform safe "
                   "zones. Ranks up to six variants and lists fixes for each.")
    input_model = CreativeInput
    output_model = CreativeOutput
    category = "vision"
    exposure = "ui"
    timeout_s = 40.0

    async def run(self, args: CreativeInput, ctx: ToolContext) -> CreativeOutput:
        loaded = [load_image(i.image_b64) for i in args.images]
        return await asyncio.to_thread(score_creatives, loaded, args)


def _band(v: float, lo: float, hi: float, soft: float) -> int:
    """100 inside [lo, hi], falling linearly to 0 at `soft` outside it."""
    if lo <= v <= hi:
        return 100
    d = lo - v if v < lo else v - hi
    return max(0, round(100 * (1 - d / soft)))


def score_creatives(imgs: list[LoadedImage], a: CreativeInput) -> CreativeOutput:
    out: list[CreativeScore] = []
    for named, img in zip(a.images, imgs, strict=True):
        small = thumb(img.image, 512)
        rgb = as_array(small)
        g = gray(rgb)
        contrast = float(g.std() * 100)
        bright = float(g.mean() * 100)
        colour = colorfulness(rgb)
        edges = sobel_magnitude(g)
        clutter = float((edges > 0.35).mean() * 100)
        sal = saliency_map(img.image, 192)
        flat = np.sort(sal.flatten())[::-1]
        focal = float(flat[: max(1, flat.size // 10)].sum() / (flat.sum() or 1) * 100)
        hh, ww = sal.shape
        ys, xs = np.mgrid[0:hh, 0:ww]
        tot = float(sal.sum()) or 1.0
        fx, fy = float((sal * xs).sum() / tot / ww), float((sal * ys).sum() / tot / hh)
        thirds = min(math.hypot(fx - tx, fy - ty) for tx in (1 / 3, 2 / 3)
                     for ty in (1 / 3, 2 / 3))
        centred = math.hypot(fx - 0.5, fy - 0.5)
        comp = max(0, round(100 * (1 - min(thirds, centred) / 0.25)))
        space = float((sal < 0.15).mean() * 100)
        tiny = np.asarray(thumb(small, 96).convert("L"), dtype=np.float32) / 255
        legible = float(tiny.std() * 100) / max(contrast, 1e-6) * 100
        r = img.width / img.height
        fit_err = min(abs(r - t) / t for t in PLACEMENT_RATIOS[a.placement])
        safe_pen = 0.0
        if a.placement == "story":
            top, bottom = sal[: int(hh * 0.14)].sum(), sal[int(hh * 0.8):].sum()
            safe_pen = float((top + bottom) / tot * 100)
        factors = {
            "contrast": _band(contrast, 18, 32, 15),
            "colour": _band(colour, 30, 90, 30),
            "exposure": _band(bright, 30, 75, 25),
            "clutter": _band(clutter, 2, 14, 15),
            "focal_point": _band(focal, 22, 60, 18),
            "composition": comp,
            "copy_space": _band(space, 20, 60, 25) if a.placement != "thumbnail" else
            _band(space, 10, 50, 25),
            "thumbnail_legibility": _band(legible, 80, 200, 40),
            "aspect_fit": 100 if fit_err <= 0.03 else max(0, round(100 * (1 - fit_err))),
        }
        if a.placement == "story":
            factors["safe_zones"] = _band(safe_pen, 0, 20, 30)
        weights = {"contrast": 1.2, "colour": 0.8, "exposure": 0.8, "clutter": 1.0,
                   "focal_point": 1.3, "composition": 0.8, "copy_space": 0.6,
                   "thumbnail_legibility": 1.2 if a.placement in ("thumbnail", "feed") else 0.6,
                   "aspect_fit": 1.0, "safe_zones": 1.0}
        score = round(sum(factors[k] * weights[k] for k in factors)
                      / sum(weights[k] for k in factors))
        fixes, strengths = [], []
        msgs = {
            "contrast": ("Increase contrast between subject and background.",
                         "Strong contrast."),
            "colour": ("Colours are dull or garish; use one saturated accent colour.",
                       "Balanced, eye-catching colour."),
            "exposure": ("Fix exposure: the image is too dark or too bright.",
                         "Good exposure."),
            "clutter": ("Too busy: remove background detail or secondary elements."
                        if clutter > 14 else "Very plain: add texture or a clearer subject.",
                        "Clean layout."),
            "focal_point": ("No clear focal point: make one subject dominant (scale, colour, "
                            "isolation).", "Clear focal point."),
            "composition": ("Move the subject to the centre or a rule-of-thirds point.",
                            "Good subject placement."),
            "copy_space": ("Leave calm space for headline and CTA.",
                           "Room for copy."),
            "thumbnail_legibility": ("Gets lost at small sizes: enlarge the subject and "
                                     "simplify.", "Reads well as a small thumbnail."),
            "aspect_fit": (f"Aspect {_ratio_label(img.width, img.height)} does not suit "
                           f"{a.placement}; crop it (try smart_crop).",
                           "Right shape for the placement."),
            "safe_zones": ("Important content sits under the app's top or bottom overlays; "
                           "keep it in the middle 66%.", "Content clear of app overlays."),
        }
        for k, v in factors.items():
            if v < 60:
                fixes.append(msgs[k][0])
            elif v >= 90:
                strengths.append(msgs[k][1])
        out.append(CreativeScore(
            name=named.name, rank=0, score=score, factors=factors,
            metrics={"contrast_pct": _r(contrast, 1), "brightness_pct": _r(bright, 1),
                     "colorfulness": _r(colour, 1), "edge_density_pct": _r(clutter, 1),
                     "focal_concentration_pct": _r(focal, 1),
                     "copy_space_pct": _r(space, 1), "legibility_pct": _r(legible, 1)},
            focal_point=[_r(fx, 3), _r(fy, 3)], strengths=strengths[:4], fixes=fixes))
    out.sort(key=lambda c: -c.score)
    for i, c in enumerate(out):
        c.rank = i + 1
    tips = [f"{out[0].name} scores highest ({out[0].score}/100) for {a.placement}."]
    if len(out) > 1 and out[0].score - out[1].score < 5:
        tips.append("The top two are within 5 points: A/B test both rather than picking by "
                    "score.")
    tips.append("Heuristic visual scoring; it predicts attention, not message or offer "
                "quality.")
    return CreativeOutput(placement=a.placement, creatives=out, winner=out[0].name,
                          insights=tips)


# ============================================================================ palette designer
def oklab_from_rgb(rgb01: np.ndarray) -> np.ndarray:
    lin = srgb_to_linear(np.asarray(rgb01, dtype=np.float64))
    m1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                   [0.2119034982, 0.6806995451, 0.1073969566],
                   [0.0883024619, 0.2817188376, 0.6299787005]])
    m2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                   [1.9779984951, -2.4285922050, 0.4505937099],
                   [0.0259040371, 0.7827717662, -0.8086757660]])
    return np.asarray(np.cbrt(lin @ m1.T) @ m2.T)


def rgb_from_oklab(lab: np.ndarray) -> tuple[np.ndarray, bool]:
    """OKLab → sRGB 0..1 and whether it was inside the sRGB gamut."""
    m2i = np.array([[1.0, 0.3963377774, 0.2158037573], [1.0, -0.1055613458, -0.0638541728],
                    [1.0, -0.0894841775, -1.2914855480]])
    m1i = np.array([[4.0767416621, -3.3077115913, 0.2309699292],
                    [-1.2684380046, 2.6097574011, -0.3413193965],
                    [-0.0041960863, -0.7034186147, 1.7076147010]])
    lms = (np.asarray(lab) @ m2i.T) ** 3
    lin = lms @ m1i.T
    inside = bool(np.all(lin >= -1e-4) and np.all(lin <= 1 + 1e-4))
    return np.asarray(linear_to_srgb(lin)), inside


def oklch_to_hex(L: float, C: float, H: float) -> str:
    """Gamut-map by reducing chroma until the colour fits sRGB."""
    c = C
    for _ in range(40):
        rgb, ok = rgb_from_oklab(np.array([L, c * math.cos(math.radians(H)),
                                           c * math.sin(math.radians(H))]))
        if ok:
            return rgb_to_hex(rgb * 255)
        c *= 0.9
    rgb, _ = rgb_from_oklab(np.array([L, 0.0, 0.0]))
    return rgb_to_hex(rgb * 255)


def hex_to_oklch(hx: str) -> tuple[float, float, float]:
    L, a, b = oklab_from_rgb(np.array(hex_to_rgb(hx)) / 255.0)
    return float(L), float(math.hypot(a, b)), float(math.degrees(math.atan2(b, a)) % 360)


CVD = {  # Machado, Oliveira & Fernandes (2009), severity 1.0, linear RGB
    "protanopia": np.array([[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216],
                            [-0.003882, -0.048116, 1.051998]]),
    "deuteranopia": np.array([[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413],
                              [-0.011820, 0.042940, 0.968881]]),
    "tritanopia": np.array([[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602],
                            [0.004733, 0.691367, 0.303900]]),
}
HARMONY = {"complementary": [0, 180], "analogous": [0, -30, 30], "triadic": [0, 120, 240],
           "split_complementary": [0, 150, 210], "tetradic": [0, 90, 180, 270],
           "monochromatic": [0]}
SCALE_STEPS = [(50, 0.97), (100, 0.93), (200, 0.87), (300, 0.79), (400, 0.70), (500, 0.62),
               (600, 0.54), (700, 0.46), (800, 0.37), (900, 0.28)]


class PaletteInput(ToolInput):
    base_colors: list[str] = Field(min_length=1, max_length=5,
                                   description="Starting brand colour(s) as hex, e.g. "
                                               "['#1E88E5'].")
    harmony: Literal["complementary", "analogous", "triadic", "split_complementary",
                     "tetradic", "monochromatic"] = Field(default="complementary",
                                                          description="Colour scheme.")
    size: int = Field(default=5, ge=2, le=8, description="Colours in the palette.")
    include_scales: bool = Field(default=True,
                                 description="Generate 50-900 tint/shade scales per colour.")

    @field_validator("base_colors")
    @classmethod
    def _hexes(cls, v: list[str]) -> list[str]:
        out = []
        for c in v:
            if not HEX_RE.match(c.strip()):
                raise ValueError(f"{c!r} is not a hex colour")
            out.append(rgb_to_hex(hex_to_rgb(c)))
        return out

    @model_validator(mode="after")
    def _size(self) -> PaletteInput:
        if self.size < len(self.base_colors):
            self.size = len(self.base_colors)
        return self


class PaletteColor(ToolOutput):
    role: str
    hex: str
    name: str
    oklch: list[float]
    contrast_on_white: float
    contrast_on_black: float
    text_color: Literal["#ffffff", "#000000"]
    wcag_text: str


class ScaleStep(ToolOutput):
    step: int
    hex: str


class ColorScale(ToolOutput):
    role: str
    steps: list[ScaleStep]


class PairCheck(ToolOutput):
    foreground: str
    background: str
    ratio: float
    rating: Literal["AAA", "AA", "AA large", "fail"]


class CvdCheck(ToolOutput):
    vision: str
    min_delta_e: float
    hardest_pair: list[str]
    ok: bool


class PaletteOutput(ToolOutput):
    harmony: str
    colors: list[PaletteColor]
    ui_roles: dict[str, str]
    scales: list[ColorScale]
    accessible_pairs: list[PairCheck]
    color_blindness: list[CvdCheck]
    css: str
    insights: list[str]


class ColorPaletteDesignerTool(Tool[PaletteInput, PaletteOutput]):
    name = "color_palette_designer"
    description = ("Design a brand or UI colour system from one to five base colours: "
                   "perceptual (OKLCH) harmonies, 50-900 tint/shade scales, WCAG contrast for "
                   "every colour and accessible text pairs, colour-blindness checks "
                   "(protanopia, deuteranopia, tritanopia) and ready-to-paste CSS variables.")
    input_model = PaletteInput
    output_model = PaletteOutput
    category = "vision"

    async def run(self, args: PaletteInput, ctx: ToolContext) -> PaletteOutput:
        return design_palette(args)


def _rating(r: float) -> Literal["AAA", "AA", "AA large", "fail"]:
    return "AAA" if r >= 7 else "AA" if r >= 4.5 else "AA large" if r >= 3 else "fail"


def design_palette(a: PaletteInput) -> PaletteOutput:
    L0, C0, H0 = hex_to_oklch(a.base_colors[0])
    hexes = list(a.base_colors)
    offsets = HARMONY[a.harmony]
    k = 1
    guard = 0
    while len(hexes) < a.size and guard < 50:
        guard += 1
        if a.harmony == "monochromatic":
            L = [0.35, 0.82, 0.5, 0.92, 0.25, 0.7, 0.6][(k - 1) % 7]
            cand = oklch_to_hex(L, C0 * (0.6 if L > 0.85 else 1.0), H0)
        else:
            # Walk the harmony's hues; each further ring varies lightness so the palette
            # has light and dark members, not just hue rotations.
            off = offsets[k % len(offsets)]
            ring = k // len(offsets)
            shift = [0.0, 0.22, -0.18, 0.32, -0.3][min(ring, 4)] * (1 if L0 < 0.6 else -1)
            L = min(0.93, max(0.22, L0 + shift))
            cand = oklch_to_hex(L, max(0.03, C0 * (1 - 0.15 * ring)), (H0 + off) % 360)
        k += 1
        if all(float(delta_e2000(rgb_to_lab(np.array(hex_to_rgb(cand)) / 255),
                                 rgb_to_lab(np.array(hex_to_rgb(h)) / 255))) > 6
               for h in hexes):
            hexes.append(cand)
    while len(hexes) < a.size:  # fill with tinted neutrals if the harmony ran out
        hexes.append(oklch_to_hex(0.3 + 0.6 * (len(hexes) % 2), 0.02, H0))
    roles = ["primary", "secondary", "accent", "highlight", "support"] + [
        f"extra {i}" for i in range(1, 4)]
    white, black = (255, 255, 255), (0, 0, 0)
    colors = []
    for role, hx in zip(roles, hexes, strict=False):
        rgb = hex_to_rgb(hx)
        cw, cb = contrast_ratio(rgb, white), contrast_ratio(rgb, black)
        text: Literal["#ffffff", "#000000"] = "#ffffff" if cw >= cb else "#000000"
        L, C, H = hex_to_oklch(hx)
        colors.append(PaletteColor(role=role, hex=hx, name=color_name(hx),
                                   oklch=[_r(L, 3), _r(C, 3), _r(H, 1)],
                                   contrast_on_white=_r(cw, 2), contrast_on_black=_r(cb, 2),
                                   text_color=text, wcag_text=_rating(max(cw, cb))))
    ui = {"background": oklch_to_hex(0.985, min(0.012, C0), H0),
          "surface": oklch_to_hex(0.955, min(0.02, C0), H0),
          "border": oklch_to_hex(0.86, min(0.03, C0), H0),
          "text": oklch_to_hex(0.22, min(0.03, C0), H0),
          "muted_text": oklch_to_hex(0.48, min(0.03, C0), H0),
          "primary": hexes[0], "on_primary": colors[0].text_color,
          "accent": hexes[min(2, len(hexes) - 1)]}
    scales: list[ColorScale] = []
    if a.include_scales:
        for c in colors:
            _, C, H = hex_to_oklch(c.hex)
            steps = []
            for step, L in SCALE_STEPS:
                taper = 1 - abs(L - 0.62) * 0.9  # less chroma at the extremes
                steps.append(ScaleStep(step=step, hex=oklch_to_hex(L, C * max(0.15, taper), H)))
            scales.append(ColorScale(role=c.role, steps=steps))
    pairs: list[PairCheck] = []
    bg_cands = [("background", ui["background"]), ("text", ui["text"])] + [
        (c.role, c.hex) for c in colors]
    for i, (rn, fg) in enumerate(bg_cands):
        for rn2, bgc in bg_cands[i + 1:]:
            r = contrast_ratio(hex_to_rgb(fg), hex_to_rgb(bgc))
            if r >= 3:
                pairs.append(PairCheck(foreground=f"{rn} {fg}", background=f"{rn2} {bgc}",
                                       ratio=_r(r, 2), rating=_rating(r)))
    pairs.sort(key=lambda p: -p.ratio)
    lin = srgb_to_linear(np.array([hex_to_rgb(h) for h in hexes]) / 255.0)
    cvd: list[CvdCheck] = []
    for vision, mat in CVD.items():
        sim = linear_to_srgb(np.clip(lin @ mat.T, 0, 1))
        lab = rgb_to_lab(sim)
        best, pair = math.inf, ["", ""]
        for i in range(len(hexes)):
            for j in range(i + 1, len(hexes)):
                d = float(delta_e2000(lab[i], lab[j]))
                if d < best:
                    best, pair = d, [hexes[i], hexes[j]]
        cvd.append(CvdCheck(vision=vision, min_delta_e=_r(best, 1), hardest_pair=pair,
                            ok=best >= 10))
    css_lines = [":root {"]
    for c in colors:
        var = c.role.replace(" ", "-")
        css_lines.append(f"  --color-{var}: {c.hex};")
    for role, hx in ui.items():
        css_lines.append(f"  --ui-{role.replace('_', '-')}: {hx};")
    for s in scales:
        for st in s.steps:
            css_lines.append(f"  --{s.role.replace(' ', '-')}-{st.step}: {st.hex};")
    css_lines.append("}")
    tips = [f"{a.harmony.replace('_', ' ').title()} palette built around {hexes[0]} "
            f"({colors[0].name})."]
    weak = [c for c in colors if c.wcag_text == "fail"]
    if weak:
        tips.append("No text colour passes on " + ", ".join(c.hex for c in weak)
                    + ": use them for fills and icons, not behind text.")
    if colors[0].wcag_text in ("AA large", "fail"):
        tips.append(f"Primary {hexes[0]} only reaches {colors[0].wcag_text} with "
                    f"{colors[0].text_color} text; use the 600-700 step for buttons with "
                    "small text.")
    for cv in cvd:
        if not cv.ok:
            tips.append(f"Under {cv.vision}, {cv.hardest_pair[0]} and {cv.hardest_pair[1]} look "
                        f"alike (ΔE {cv.min_delta_e:.0f}): never rely on colour alone; add "
                        "labels, icons or patterns.")
    return PaletteOutput(harmony=a.harmony, colors=colors, ui_roles=ui, scales=scales,
                         accessible_pairs=pairs[:40], color_blindness=cvd,
                         css="\n".join(css_lines), insights=tips)
