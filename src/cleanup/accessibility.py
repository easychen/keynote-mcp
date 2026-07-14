"""Color contrast and color-vision accessibility checks for presentations."""

from itertools import combinations
from math import sqrt
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from PIL import Image

from .models import RGB, DeckSnapshot, SlideObject

SIMULATION_MATRICES = {
    "protanopia": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deuteranopia": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "tritanopia": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.303900),
    ),
}


def _linear_channel(value: int) -> float:
    channel = value / 255.0
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def relative_luminance(color: RGB) -> float:
    r, g, b = (_linear_channel(value) for value in color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(foreground: RGB, background: RGB) -> float:
    lighter, darker = sorted(
        (relative_luminance(foreground), relative_luminance(background)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


def _simulate(color: RGB, matrix: Sequence[Sequence[float]]) -> RGB:
    values = []
    for row in matrix:
        values.append(round(max(0, min(255, sum(row[i] * color[i] for i in range(3))))))
    return tuple(values)  # type: ignore[return-value]


def _distance(left: RGB, right: RGB) -> float:
    return sqrt(sum((a - b) ** 2 for a, b in zip(left, right)))


def _dominant_background(
    image: Image.Image, obj: SlideObject, deck: DeckSnapshot
) -> Optional[RGB]:
    """Estimate the rendered background around an object, excluding likely foreground pixels."""
    if deck.width <= 0 or deck.height <= 0:
        return None
    image = image.convert("RGB")
    scale_x, scale_y = image.width / deck.width, image.height / deck.height
    x0 = max(0, round(obj.x * scale_x))
    y0 = max(0, round(obj.y * scale_y))
    x1 = min(image.width, round((obj.x + obj.width) * scale_x))
    y1 = min(image.height, round((obj.y + obj.height) * scale_y))
    if x1 <= x0 or y1 <= y0:
        return None
    crop = image.crop((x0, y0, x1, y1)).resize((min(80, x1 - x0), min(80, y1 - y0)))
    colors = crop.quantize(colors=12).convert("RGB").getcolors(maxcolors=1000) or []
    candidates = sorted(colors, reverse=True)
    for _, color in candidates:
        rgb = tuple(color)
        if obj.text_color is None or _distance(rgb, obj.text_color) > 35:
            return rgb  # type: ignore[return-value]
    return None


def _slide_image(
    rendered_slide_dir: Optional[str], slide_number: int
) -> Optional[Image.Image]:
    if not rendered_slide_dir:
        return None
    directory = Path(rendered_slide_dir).expanduser()
    candidates = (
        directory / f"slide_{slide_number}.png",
        directory / f"slide-{slide_number}.png",
        directory / f"{slide_number}.png",
    )
    for path in candidates:
        if path.exists():
            with Image.open(path) as image:
                return image.copy()
    return None


def _image_palette(image: Image.Image, colors: int = 8) -> List[RGB]:
    sample = image.convert("RGB")
    sample.thumbnail((320, 180))
    quantized = sample.quantize(colors=colors).convert("RGB")
    counts = quantized.getcolors(maxcolors=sample.width * sample.height) or []
    return [tuple(color) for _, color in sorted(counts, reverse=True)]  # type: ignore[list-item]


def audit_accessibility(
    deck: DeckSnapshot,
    default_background: Optional[RGB] = None,
    rendered_slide_dir: Optional[str] = None,
) -> Dict[str, Any]:
    issues: List[Dict[str, Any]] = []
    slides_with_images = 0
    for slide in deck.slides:
        image = _slide_image(rendered_slide_dir, slide.number)
        if image is not None:
            slides_with_images += 1
        palette = []
        for obj in slide.objects:
            if not obj.text.strip() or obj.text_color is None:
                continue
            background = (
                _dominant_background(image, obj, deck)
                if image is not None
                else default_background
            )
            if background is None:
                issues.append(
                    {
                        "type": "contrast_unverified",
                        "severity": "review",
                        "slide_number": slide.number,
                        "object_id": obj.object_id,
                        "message": "Text background could not be determined; provide rendered slides or default_background",
                    }
                )
                continue
            ratio = contrast_ratio(obj.text_color, background)
            large_text = (obj.font_size or 0) >= 18
            required = 3.0 if large_text else 4.5
            if ratio + 1e-9 < required:
                issues.append(
                    {
                        "type": "text_contrast",
                        "severity": "error",
                        "slide_number": slide.number,
                        "object_id": obj.object_id,
                        "foreground": list(obj.text_color),
                        "background": list(background),
                        "ratio": round(ratio, 2),
                        "required": required,
                        "message": f"Text contrast is {ratio:.2f}:1; expected at least {required:.1f}:1",
                    }
                )
            palette.append(obj.text_color)

        if image is not None:
            palette.extend(_image_palette(image))
        unique_palette = list(dict.fromkeys(palette))[:12]
        for left, right in combinations(unique_palette, 2):
            if _distance(left, right) < 55:
                continue
            failed_modes = []
            for mode, matrix in SIMULATION_MATRICES.items():
                if _distance(_simulate(left, matrix), _simulate(right, matrix)) < 28:
                    failed_modes.append(mode)
            if failed_modes:
                issues.append(
                    {
                        "type": "color_vision_collision",
                        "severity": "review",
                        "slide_number": slide.number,
                        "colors": [list(left), list(right)],
                        "simulations": failed_modes,
                        "message": "Distinct colors become difficult to distinguish; add labels, patterns, borders, or markers",
                    }
                )

    return {
        "deck": deck.name,
        "slides_analyzed": len(deck.slides),
        "rendered_slides_used": slides_with_images,
        "issue_count": len(issues),
        "errors": sum(issue["severity"] == "error" for issue in issues),
        "review_items": sum(issue["severity"] == "review" for issue in issues),
        "issues": issues,
        "standards": {
            "normal_text_contrast": 4.5,
            "large_text_contrast": 3.0,
            "large_text_points": 18,
            "note": "Presentation-oriented WCAG 2.2 baseline; color must not be the sole carrier of meaning.",
        },
    }
