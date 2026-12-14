"""QR code helpers built on python-qrcode.

Supports text/URL payloads, PNG/JPEG/SVG/TXT output, styled module shapes,
solid/gradient/image colour masks, custom colours and an embedded centre logo.
QR support is optional: the rest of the app works without python-qrcode, and
these functions raise a helpful error if it is missing.
"""

from __future__ import annotations

import base64
import functools
import io
import os
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

INSTALL_HINT = (
    "QR support needs python-qrcode. Install it with:\n"
    "  python3 -m pip install --user -r requirements.txt"
)

try:  # pragma: no cover - exercised by the environment, not unit tests
    import qrcode
    import qrcode.image.svg
except ImportError:  # pragma: no cover
    qrcode = None  # type: ignore[assignment]

ERROR_LEVELS = ("L", "M", "Q", "H")
MODULE_DRAWERS = (
    "square",
    "gapped-square",
    "circle",
    "rounded",
    "vertical-bars",
    "horizontal-bars",
)
COLOR_MASKS = ("solid", "radial", "square", "horizontal", "vertical", "image")
SVG_DRAWERS = ("auto", "path-square", "path-circle", "square", "circle")
MAX_TEXT = 2048
MAX_LOGO_BYTES = 2 * 1024 * 1024
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class QRCodeError(Exception):
    """A friendly error for invalid QR requests or a missing dependency."""


def is_available() -> bool:
    return qrcode is not None


def png_available() -> bool:
    if qrcode is None:
        return False
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False
    return True


def _require() -> Any:
    if qrcode is None:
        raise QRCodeError(INSTALL_HINT)
    return qrcode


def _error_level(level: str) -> int:
    module = _require()
    mapping = {
        "L": module.constants.ERROR_CORRECT_L,
        "M": module.constants.ERROR_CORRECT_M,
        "Q": module.constants.ERROR_CORRECT_Q,
        "H": module.constants.ERROR_CORRECT_H,
    }
    key = str(level or "M").upper()
    if key not in mapping:
        raise QRCodeError("Error correction must be one of L, M, Q or H.")
    return mapping[key]


def _color(value: str | None, default: str) -> str:
    if value is None or value == "":
        return default
    if not isinstance(value, str) or not _HEX_COLOR.match(value.strip()):
        raise QRCodeError("Colours must be six-digit hex values such as #000000.")
    return value.strip().lower()


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[index:index + 2], 16) for index in (1, 3, 5))


def _build(
    data: str,
    *,
    box_size: int = 10,
    border: int = 2,
    error_correction: str = "M",
):
    module = _require()
    text = str(data or "")
    if not text.strip():
        raise QRCodeError("There is nothing to encode in the QR code.")
    if len(text) > MAX_TEXT:
        raise QRCodeError(f"Text is too long for a QR code (limit {MAX_TEXT} characters).")
    box_size = max(1, min(int(box_size or 10), 100))
    raw_border = 2 if border is None else border
    border = max(0, min(int(raw_border), 20))
    qr = module.QRCode(
        version=None,
        error_correction=_error_level(error_correction),
        box_size=box_size,
        border=border,
    )
    qr.add_data(text)
    try:
        qr.make(fit=True)
    except (module.exceptions.DataOverflowError, ValueError) as exc:
        raise QRCodeError(
            "That text is too long for the selected error-correction level."
        ) from exc
    return qr


def _open_picture(raw: bytes | None, label: str):
    if not raw:
        return None
    if not png_available():
        raise QRCodeError(
            f"{label.capitalize()} needs Pillow. Install it with:\n"
            "  python3 -m pip install --user pillow"
        )
    if len(raw) > MAX_LOGO_BYTES:
        raise QRCodeError(f"The {label} must be 2 MB or smaller.")
    from PIL import Image

    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except Exception as exc:
        raise QRCodeError(f"The {label} is not a valid PNG or JPEG image.") from exc
    if image.format not in {"PNG", "JPEG"}:
        raise QRCodeError(f"The {label} must be a PNG or JPEG image.")
    if min(image.size) < 8:
        raise QRCodeError(f"The {label} image is too small.")
    return image


def _logo_image(raw: bytes | None):
    image = _open_picture(raw, "logo")
    if image is None:
        return None
    from PIL import Image

    image.thumbnail((512, 512))
    # Preserve transparency so logos with no background sit cleanly on the QR.
    return image.convert("RGBA")


def _mask_image(raw: bytes | None):
    image = _open_picture(raw, "colour-mask image")
    if image is None:
        return None
    image.thumbnail((1024, 1024))
    return image.convert("RGB")


def _ratio(value: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise QRCodeError("Gap size must be a number between 0.1 and 1.") from None
    return max(0.1, min(number, 1.0))


def _choice(value: str | None, allowed: tuple[str, ...], default: str, label: str) -> str:
    key = str(value or default).strip().lower()
    if key not in allowed:
        raise QRCodeError(
            f"{label} must be one of: {', '.join(allowed)}."
        )
    return key


def _pil_drawer(name: str, size_ratio: float):
    from qrcode.image.styles.moduledrawers.pil import (
        CircleModuleDrawer,
        GappedSquareModuleDrawer,
        HorizontalBarsDrawer,
        RoundedModuleDrawer,
        SquareModuleDrawer,
        VerticalBarsDrawer,
    )

    key = _choice(name, MODULE_DRAWERS, "square", "Module style")
    ratio = _ratio(size_ratio)
    if key == "gapped-square":
        return GappedSquareModuleDrawer(size_ratio=ratio)
    if key == "circle":
        return CircleModuleDrawer()
    if key == "rounded":
        return RoundedModuleDrawer()
    if key == "vertical-bars":
        return VerticalBarsDrawer(horizontal_shrink=ratio)
    if key == "horizontal-bars":
        return HorizontalBarsDrawer(vertical_shrink=ratio)
    return SquareModuleDrawer()


def _svg_drawer(name: str, module_drawer: str, size_ratio: float):
    from qrcode.image.styles.moduledrawers.svg import (
        SvgCircleDrawer,
        SvgPathCircleDrawer,
        SvgPathSquareDrawer,
        SvgSquareDrawer,
    )

    module_key = _choice(module_drawer, MODULE_DRAWERS, "square", "Module style")
    key = _choice(name, SVG_DRAWERS, "auto", "SVG module shape")
    ratio = _ratio(size_ratio)
    if key == "auto":
        key = "path-circle" if module_key in {"circle", "rounded"} else "path-square"
    # Only the gapped/bar styles need a reduced SVG module size; otherwise
    # draw full-size shapes so a hidden default gap does not create holes.
    if module_key not in {"gapped-square", "vertical-bars", "horizontal-bars"}:
        ratio = 1.0
    mapping = {
        "path-square": SvgPathSquareDrawer,
        "path-circle": SvgPathCircleDrawer,
        "square": SvgSquareDrawer,
        "circle": SvgCircleDrawer,
    }
    return mapping[key](size_ratio=Decimal(str(ratio)))


def _gradient_mask(name: str, back: tuple[int, ...], fill: tuple[int, ...], accent: tuple[int, ...]):
    from qrcode.image.styles import colormasks

    def find(*names: str):
        for candidate in names:
            cls = getattr(colormasks, candidate, None)
            if cls is not None:
                return cls
        return None

    if name == "radial":
        cls = find("RadialGradientColorMask", "RadialGradiantColorMask")
        if cls:
            return cls(back_color=back, center_color=fill, edge_color=accent)
    elif name == "square":
        cls = find("SquareGradientColorMask", "SquareGradiantColorMask")
        if cls:
            return cls(back_color=back, center_color=fill, edge_color=accent)
    elif name == "horizontal":
        cls = find("HorizontalGradientColorMask", "HorizontalGradiantColorMask")
        if cls:
            return cls(back_color=back, left_color=fill, right_color=accent)
    elif name == "vertical":
        cls = find("VerticalGradientColorMask", "VerticalGradiantColorMask")
        if cls:
            return cls(back_color=back, top_color=fill, bottom_color=accent)
    raise QRCodeError("That colour mask is not available in this python-qrcode version.")


def _color_mask(
    name: str,
    back: tuple[int, ...],
    fill: tuple[int, ...],
    accent: tuple[int, ...],
    mask_image,
):
    from qrcode.image.styles.colormasks import ImageColorMask, SolidFillColorMask

    if name == "image":
        if mask_image is None:
            raise QRCodeError("The image colour mask needs a PNG or JPEG image.")
        return ImageColorMask(back_color=back, color_mask_image=mask_image)
    if name == "solid":
        return SolidFillColorMask(front_color=fill, back_color=back)
    return _gradient_mask(name, back, fill, accent)


def _blacken_mask_sentinel(image, sentinel: tuple[int, int, int]):
    """Turn the near-black sentinel used for a black background into pure black."""
    from PIL import Image, ImageChops

    mode = "RGBA" if image.mode == "RGBA" else "RGB"
    image = image.convert(mode)
    # Build an exact-match mask in C instead of looping over every pixel; a
    # large box size can otherwise mean tens of millions of Python iterations.
    mask = None
    for channel, value in zip(image.split()[:3], sentinel):
        flat = Image.new("L", image.size, value)
        equal = ImageChops.difference(channel, flat).point(
            lambda pixel: 255 if pixel == 0 else 0
        )
        mask = equal if mask is None else ImageChops.multiply(mask, equal)
    black = Image.new(mode, image.size, (0, 0, 0, 255) if mode == "RGBA" else (0, 0, 0))
    image.paste(black, (0, 0), mask)
    return image


# --------------------------------------------------------------- studio styles

PATTERNS = (
    "square",
    "dots",
    "small-squares",
    "two-size-dots",
    "smooth-square",
    "horizontal-pills",
    "vertical-pills",
    "horizontal-bars",
    "vertical-bars",
    "triangles",
)
SHAPES = ("square", "circle", "triangle", "hexagon")
EYES = ("square", "rounded", "circle")
FRAMES = (
    "none",
    "simple",
    "rounded",
    "double",
    "dashed",
    "dotted",
    "label",
    "circle",
    "corners",
)
_RUN_PATTERNS = {
    "horizontal-pills",
    "vertical-pills",
    "horizontal-bars",
    "vertical-bars",
}


def _custom_requested(
    pattern: str,
    shape: str,
    eyes: str,
    frame: str,
) -> bool:
    return bool(pattern) or shape != "square" or eyes != "square" or frame != "none"


def _finder_cells(size: int) -> set[tuple[int, int]]:
    cells: set[tuple[int, int]] = set()
    for row, col in ((0, 0), (0, size - 7), (size - 7, 0)):
        for y in range(row, row + 7):
            for x in range(col, col + 7):
                cells.add((y, x))
    return cells


def _lerp(start: tuple[int, int, int], end: tuple[int, int, int], ratio: float):
    ratio = max(0.0, min(1.0, ratio))
    return tuple(round(start[index] + (end[index] - start[index]) * ratio) for index in range(3))


def _module_colour(
    row: int,
    col: int,
    size: int,
    fill: tuple[int, int, int],
    accent: tuple[int, int, int],
    color_mask: str,
    mask_image,
):
    if color_mask == "image" and mask_image is not None:
        width, height = mask_image.size
        x = min(width - 1, max(0, int((col + 0.5) / size * width)))
        y = min(height - 1, max(0, int((row + 0.5) / size * height)))
        return mask_image.getpixel((x, y))[:3]
    if color_mask == "solid":
        return fill
    x = (col + 0.5) / max(1, size)
    y = (row + 0.5) / max(1, size)
    if color_mask == "horizontal":
        return _lerp(fill, accent, x)
    if color_mask == "vertical":
        return _lerp(fill, accent, y)
    if color_mask == "square":
        return _lerp(fill, accent, max(abs(x - 0.5), abs(y - 0.5)) * 2)
    # radial
    return _lerp(fill, accent, min(1.0, ((x - 0.5) ** 2 + (y - 0.5) ** 2) ** 0.5 * 2))


def _shape_points(x: float, y: float, width: float, height: float, shape: str):
    if shape == "triangle":
        return [(x + width / 2, y), (x, y + height), (x + width, y + height)]
    if shape == "hexagon":
        return [
            (x + width * 0.25, y),
            (x + width * 0.75, y),
            (x + width, y + height * 0.5),
            (x + width * 0.75, y + height),
            (x + width * 0.25, y + height),
            (x, y + height * 0.5),
        ]
    return []


def _draw_shape(
    draw,
    x: float,
    y: float,
    width: float,
    height: float,
    shape: str,
    colour,
) -> None:
    if width <= 0 or height <= 0:
        return
    if shape == "circle":
        draw.ellipse([x, y, x + width, y + height], fill=colour)
    elif shape == "triangle":
        draw.polygon(_shape_points(x, y, width, height, shape), fill=colour)
    elif shape == "hexagon":
        draw.polygon(_shape_points(x, y, width, height, shape), fill=colour)
    else:
        draw.rectangle([x, y, x + width, y + height], fill=colour)


def _draw_module(
    draw,
    x: float,
    y: float,
    scale: float,
    pattern: str,
    shape: str,
    colour,
    row: int,
    col: int,
) -> None:
    if pattern == "smooth-square":
        inset = scale * 0.02
        draw.rounded_rectangle(
            [x + inset, y + inset, x + scale - inset, y + scale - inset],
            radius=max(1, scale * 0.30),
            fill=colour,
        )
        return
    if pattern == "triangles":
        flip = (row + col) % 2 == 1
        inset = scale * 0.05
        if flip:
            points = [
                (x + inset, y + inset),
                (x + scale - inset, y + inset),
                (x + scale / 2, y + scale - inset),
            ]
        else:
            points = [
                (x + scale / 2, y + inset),
                (x + inset, y + scale - inset),
                (x + scale - inset, y + scale - inset),
            ]
        draw.polygon(points, fill=colour)
        return
    if pattern == "dots":
        # Circles need to nearly fill the module for the bundled jsQR scanner
        # to read them reliably at the default size.
        inset = scale * 0.04
    elif pattern == "small-squares":
        inset = scale * 0.13
    elif pattern == "two-size-dots":
        inset = scale * (0.02 if (row + col) % 3 == 0 else 0.14)
    else:
        inset = scale * 0.02
    module_shape = "circle" if pattern in {"dots", "two-size-dots"} else shape
    if shape == "circle":
        inset = max(scale * 0.02, inset * 0.55)
    elif shape in {"triangle", "hexagon"}:
        inset = max(scale * 0.01, inset * 0.55)
    _draw_shape(
        draw,
        x + inset,
        y + inset,
        scale - inset * 2,
        scale - inset * 2,
        module_shape,
        colour,
    )


def _horizontal_runs(matrix, finders, size: int):
    for row in range(size):
        col = 0
        while col < size:
            if matrix[row][col] and (row, col) not in finders:
                start = col
                while col < size and matrix[row][col] and (row, col) not in finders:
                    col += 1
                yield row, start, col
            else:
                col += 1


def _vertical_runs(matrix, finders, size: int):
    for col in range(size):
        row = 0
        while row < size:
            if matrix[row][col] and (row, col) not in finders:
                start = row
                while row < size and matrix[row][col] and (row, col) not in finders:
                    row += 1
                yield col, start, row
            else:
                row += 1


def _draw_run(
    draw,
    x,
    y,
    length,
    thickness,
    colour,
    rounded: bool,
    vertical: bool = False,
) -> None:
    box = (
        [x, y, x + thickness, y + length]
        if vertical
        else [x, y, x + length, y + thickness]
    )
    draw.rounded_rectangle(
        box,
        radius=max(1, thickness / 2 if rounded else thickness * 0.12),
        fill=colour,
    )


def _draw_eyes_raster(
    draw,
    offset: float,
    scale: float,
    size: int,
    eyes: str,
    fill,
    colour_at,
    back,
) -> None:
    for row, col in ((0, 0), (0, size - 7), (size - 7, 0)):
        x = offset + col * scale
        y = offset + row * scale
        span = scale * 7
        colour = colour_at(row + 3, col + 3)
        inset = scale
        if eyes == "circle":
            draw.ellipse([x, y, x + span, y + span], fill=colour)
            draw.ellipse(
                [x + inset, y + inset, x + span - inset, y + span - inset],
                fill=back,
            )
            draw.ellipse(
                [x + inset * 2, y + inset * 2, x + span - inset * 2, y + span - inset * 2],
                fill=colour,
            )
        else:
            radius = span * 0.22 if eyes == "rounded" else 0
            draw.rounded_rectangle([x, y, x + span, y + span], radius=radius, fill=colour)
            draw.rounded_rectangle(
                [x + inset, y + inset, x + span - inset, y + span - inset],
                radius=max(0, radius - inset),
                fill=back,
            )
            draw.rounded_rectangle(
                [x + inset * 2, y + inset * 2, x + span - inset * 2, y + span - inset * 2],
                radius=max(0, radius - inset * 2),
                fill=colour,
            )


def _rounded_rect_points(x0, y0, x1, y1, radius: float):
    import math

    radius = max(0.0, min(radius, (x1 - x0) / 2, (y1 - y0) / 2))
    points = []
    for cx, cy, start, end in (
        (x1 - radius, y0 + radius, -90, 0),
        (x1 - radius, y1 - radius, 0, 90),
        (x0 + radius, y1 - radius, 90, 180),
        (x0 + radius, y0 + radius, 180, 270),
    ):
        for index in range(9):
            angle = math.radians(start + (end - start) * index / 8)
            points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    points.append(points[0])
    return points


def _dashed_polyline(draw, points, colour, width: int, dash: float, gap: float) -> None:
    import math

    drawing = True
    remaining = dash
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        length = math.hypot(x2 - x1, y2 - y1)
        position = 0.0
        while position < length:
            step = min(remaining, length - position)
            if drawing:
                start = position / length if length else 0
                end = (position + step) / length if length else 0
                draw.line(
                    [
                        (x1 + (x2 - x1) * start, y1 + (y2 - y1) * start),
                        (x1 + (x2 - x1) * end, y1 + (y2 - y1) * end),
                    ],
                    fill=colour,
                    width=width,
                )
            position += step
            remaining -= step
            if remaining <= 0.01:
                drawing = not drawing
                remaining = dash if drawing else gap


def _dotted_polyline(draw, points, colour, width: int, spacing: float) -> None:
    import math

    radius = max(1.0, width / 2)
    distance = 0.0
    next_dot = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        length = math.hypot(x2 - x1, y2 - y1)
        if not length:
            continue
        while next_dot <= distance + length:
            ratio = (next_dot - distance) / length
            cx = x1 + (x2 - x1) * ratio
            cy = y1 + (y2 - y1) * ratio
            draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=colour)
            next_dot += spacing
        distance += length


def _font_dirs() -> list[Path]:
    """Return likely font folders for the current platform."""
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        dirs = [Path(windir) / "Fonts"]
        local = os.environ.get("LOCALAPPDATA")
        if local:
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
        return dirs
    if sys.platform == "darwin":
        return [
            Path("/System/Library/Fonts"),
            Path("/System/Library/Fonts/Supplemental"),
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ]
    return [
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        Path.home() / ".local" / "share" / "fonts",
        Path.home() / ".fonts",
    ]


@functools.lru_cache(maxsize=1)
def _font_paths() -> tuple[str, ...]:
    """Find bold sans-serif fonts once, then reuse the absolute paths."""
    names = (
        "DejaVuSans-Bold.ttf",
        "Arial Bold.ttf",
        "Arial_Bold.ttf",
        "arialbd.ttf",
        "LiberationSans-Bold.ttf",
        "Helvetica.ttc",
        "HelveticaNeue.ttc",
        "segoeuib.ttf",
        "calibrib.ttf",
    )
    found: list[str] = []
    for directory in _font_dirs():
        for name in names:
            candidate = directory / name
            if candidate.is_file():
                found.append(str(candidate))
        if not directory.is_dir():
            continue
        # Fonts on Linux live in vendor subfolders; scan those for a bold face.
        try:
            for pattern in ("*.ttf", "*.otf", "*.ttc"):
                for candidate in sorted(directory.rglob(pattern)):
                    if "bold" in candidate.name.lower():
                        found.append(str(candidate))
                        break
        except OSError:
            continue
    # De-duplicate while keeping order.
    return tuple(dict.fromkeys(found))


@functools.lru_cache(maxsize=64)
def _frame_font(size: int):
    from PIL import ImageFont

    for name in ("DejaVuSans-Bold.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    for path in _font_paths():
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # pragma: no cover - older Pillow
        return ImageFont.load_default()


def _draw_frame_raster(draw, size: int, pad: float, colour, style: str, label: str, back) -> None:
    width = max(2, int(pad * 0.16))
    margin = pad * 0.30
    box = (margin, margin, size - margin, size - margin)
    radius = pad * 0.55
    if style == "simple":
        draw.rounded_rectangle(box, radius=radius, outline=colour, width=width)
    elif style == "rounded":
        draw.rounded_rectangle(box, radius=pad * 0.95, outline=colour, width=int(width * 1.7))
    elif style == "double":
        draw.rounded_rectangle(box, radius=radius, outline=colour, width=width)
        inner = (margin + pad * 0.22, margin + pad * 0.22, size - margin - pad * 0.22, size - margin - pad * 0.22)
        draw.rounded_rectangle(inner, radius=radius * 0.8, outline=colour, width=max(1, int(width * 0.6)))
    elif style in {"dashed", "dotted"}:
        points = _rounded_rect_points(*box, radius=radius)
        if style == "dashed":
            _dashed_polyline(draw, points, colour, width, dash=pad * 0.32, gap=pad * 0.20)
        else:
            _dotted_polyline(draw, points, colour, width, spacing=max(3, pad * 0.24))
    elif style == "label":
        draw.rounded_rectangle(box, radius=radius, outline=colour, width=width)
        font = _frame_font(max(9, int(pad * 0.30)))
        text = label or "SCAN ME"
        try:
            left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
            text_width = right - left
            text_height = bottom - top
        except Exception:
            text_width, text_height = len(text) * pad * 0.18, pad * 0.28
        pill_width = text_width + pad * 0.55
        pill_height = text_height + pad * 0.30
        pill_bottom = size - margin - width
        pill = (
            (size - pill_width) / 2,
            pill_bottom - pill_height,
            (size + pill_width) / 2,
            pill_bottom,
        )
        draw.rounded_rectangle(pill, radius=pill_height / 2, fill=colour)
        draw.text(
            ((size - text_width) / 2, pill[1] + (pill_height - text_height) / 2 - top),
            text,
            font=font,
            fill=back,
        )
    elif style == "circle":
        centre = size / 2
        outer = size / 2 - margin
        ring = max(2, int(pad * 0.045))
        draw.ellipse(
            [centre - outer, centre - outer, centre + outer, centre + outer],
            outline=colour,
            width=ring,
        )
        inner = outer - pad * 0.22
        draw.ellipse(
            [centre - inner, centre - inner, centre + inner, centre + inner],
            outline=colour,
            width=max(1, int(ring * 0.6)),
        )
    elif style == "corners":
        length = pad * 0.95
        inset = margin
        for x, y, dx, dy in (
            (inset, inset, 1, 1),
            (size - inset, inset, -1, 1),
            (inset, size - inset, 1, -1),
            (size - inset, size - inset, -1, -1),
        ):
            draw.line([(x, y), (x + dx * length, y)], fill=colour, width=width)
            draw.line([(x, y), (x, y + dy * length)], fill=colour, width=width)


def _custom_raster(
    data: str,
    output_format: str,
    *,
    box_size: int,
    border: int,
    error_correction: str,
    fill_color: str,
    back_color: str,
    color_mask: str,
    accent_color: str,
    mask_image: bytes | None,
    logo: bytes | None,
    pattern: str,
    shape: str,
    eyes: str,
    frame: str,
    frame_label: str,
) -> bytes:
    if not png_available():
        raise QRCodeError(
            "PNG and JPEG output need Pillow. Install it with:\n"
            "  python3 -m pip install --user pillow"
        )
    from PIL import Image, ImageDraw

    pattern_key = _choice(pattern or "square", PATTERNS, "square", "Pattern")
    shape_key = _choice(shape, SHAPES, "square", "Shape")
    eyes_key = _choice(eyes, EYES, "square", "Eye style")
    frame_key = _choice(frame, FRAMES, "none", "Frame")
    mask_key = _choice(color_mask, COLOR_MASKS, "solid", "Colour style")
    mask_img = _mask_image(mask_image) if mask_key == "image" else None
    if mask_key == "image" and mask_img is None:
        raise QRCodeError("The image colour mask needs a PNG or JPEG image.")
    logo_image = _logo_image(logo)
    fill = _rgb(_color(fill_color, "#000000"))
    back = _rgb(_color(back_color, "#ffffff"))
    accent = _rgb(_color(accent_color, "#60a5fa"))
    level = "H" if logo_image is not None else error_correction
    qr = _build(data, box_size=1, border=0, error_correction=level)
    matrix = qr.get_matrix()
    size = len(matrix)
    scale = max(3, int(box_size or 10))
    quiet = max(0, int(border or 0))
    qr_px = size * scale
    pad = max(scale * 2, 12) if frame_key != "none" else 0
    if frame_key == "circle":
        # A circular frame has to clear the square code's corners, so give it
        # enough room to enclose the whole symbol instead of cutting the eyes.
        pad = max(pad, int(qr_px * 0.44))
    offset = pad + quiet * scale
    total = qr_px + offset * 2
    # Draw at a higher resolution and downsample so circles (eyes, dots and
    # frames) get proper anti-aliased edges instead of visible stair-steps.
    supersample = 3 if total <= 700 else 2 if total <= 1200 else 1
    if supersample > 1:
        scale *= supersample
        quiet *= supersample
        pad *= supersample
        offset *= supersample
        qr_px *= supersample
        total *= supersample
    if frame_key == "circle":
        # A circular frame gets a circular backdrop: an inscribed disc of the
        # background colour with transparent corners, so the square canvas
        # does not show as a coloured tile around the ring.
        image = Image.new("RGBA", (total, total), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse([0, 0, total, total], fill=back + (255,))
    else:
        image = Image.new("RGB", (total, total), back)
        draw = ImageDraw.Draw(image)
    finders = _finder_cells(size)

    def colour_at(row: int, col: int):
        return _module_colour(row, col, size, fill, accent, mask_key, mask_img)

    if pattern_key in _RUN_PATTERNS:
        horizontal = pattern_key.startswith("horizontal")
        rounded = pattern_key.endswith("pills")
        if horizontal:
            for row, start, end in _horizontal_runs(matrix, finders, size):
                thickness = scale * (0.72 if rounded else 0.62)
                y = offset + row * scale + (scale - thickness) / 2
                x = offset + start * scale
                colour = colour_at(row, (start + end) // 2)
                _draw_run(draw, x, y, (end - start) * scale, thickness, colour, rounded)
        else:
            for col, start, end in _vertical_runs(matrix, finders, size):
                thickness = scale * (0.72 if rounded else 0.62)
                x = offset + col * scale + (scale - thickness) / 2
                y = offset + start * scale
                colour = colour_at((start + end) // 2, col)
                _draw_run(
                    draw,
                    x,
                    y,
                    (end - start) * scale,
                    thickness,
                    colour,
                    rounded,
                    vertical=True,
                )
    else:
        for row in range(size):
            for col in range(size):
                if not matrix[row][col] or (row, col) in finders:
                    continue
                colour = colour_at(row, col)
                _draw_module(
                    draw,
                    offset + col * scale,
                    offset + row * scale,
                    scale,
                    pattern_key,
                    shape_key,
                    colour,
                    row,
                    col,
                )

    _draw_eyes_raster(draw, offset, scale, size, eyes_key, fill, colour_at, back)

    if logo_image is not None:
        logo_size = max(8, int(qr_px * 0.24))
        logo_image = logo_image.copy()
        ratio = min(logo_size / logo_image.width, logo_size / logo_image.height)
        logo_image = logo_image.resize(
            (
                max(1, int(logo_image.width * ratio)),
                max(1, int(logo_image.height * ratio)),
            ),
            Image.LANCZOS,
        )
        image.paste(
            logo_image,
            (
                offset + (qr_px - logo_image.width) // 2,
                offset + (qr_px - logo_image.height) // 2,
            ),
            logo_image,
        )

    if frame_key != "none":
        _draw_frame_raster(draw, total, pad, fill, frame_key, frame_label, back)

    if supersample > 1:
        image = image.resize((total // supersample, total // supersample), Image.LANCZOS)

    buffer = io.BytesIO()
    if output_format.upper() == "JPEG":
        if image.mode == "RGBA":
            flat = Image.new("RGB", image.size, (255, 255, 255))
            flat.paste(image, mask=image.getchannel("A"))
            image = flat
        image.convert("RGB").save(buffer, format="JPEG", quality=95, subsampling=0)
    else:
        image.save(buffer, format="PNG")
    return buffer.getvalue()


def _svg_rect(x, y, width, height, radius, fill) -> str:
    rx = f' rx="{radius:.2f}"' if radius else ""
    return (
        f'<rect x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{height:.2f}"'
        f'{rx} fill="{fill}"/>'
    )


def _svg_shape(x, y, width, height, shape: str, fill: str, radius: float = 0) -> str:
    if shape == "circle":
        return (
            f'<circle cx="{x + width / 2:.2f}" cy="{y + height / 2:.2f}"'
            f' r="{min(width, height) / 2:.2f}" fill="{fill}"/>'
        )
    if shape in {"triangle", "hexagon"}:
        points = " ".join(f"{px:.2f},{py:.2f}" for px, py in _shape_points(x, y, width, height, shape))
        return f'<polygon points="{points}" fill="{fill}"/>'
    return _svg_rect(x, y, width, height, radius, fill)


def _svg_module(x, y, scale, pattern: str, shape: str, fill: str, row: int, col: int) -> str:
    if pattern in {"dots", "two-size-dots"}:
        shape = "circle"
    if pattern == "smooth-square":
        inset = scale * 0.02
        return _svg_rect(
            x + inset,
            y + inset,
            scale - inset * 2,
            scale - inset * 2,
            scale * 0.30,
            fill,
        )
    if pattern == "triangles":
        flip = (row + col) % 2 == 1
        inset = scale * 0.05
        if flip:
            points = [(x + inset, y + inset), (x + scale - inset, y + inset), (x + scale / 2, y + scale - inset)]
        else:
            points = [(x + scale / 2, y + inset), (x + inset, y + scale - inset), (x + scale - inset, y + scale - inset)]
        return '<polygon points="' + " ".join(f"{px:.2f},{py:.2f}" for px, py in points) + f'" fill="{fill}"/>'
    if pattern == "dots":
        inset = scale * 0.04
    elif pattern == "small-squares":
        inset = scale * 0.23
    elif pattern == "two-size-dots":
        inset = scale * (0.02 if (row + col) % 3 == 0 else 0.14)
    else:
        inset = scale * 0.03
    return _svg_shape(
        x + inset,
        y + inset,
        scale - inset * 2,
        scale - inset * 2,
        shape,
        fill,
        0,
    )


def _custom_svg(
    data: str,
    *,
    box_size: int,
    border: int,
    error_correction: str,
    fill_color: str,
    back_color: str,
    color_mask: str,
    accent_color: str,
    mask_image: bytes | None,
    logo: bytes | None,
    pattern: str,
    shape: str,
    eyes: str,
    frame: str,
    frame_label: str,
) -> bytes:
    from xml.sax.saxutils import escape

    pattern_key = _choice(pattern or "square", PATTERNS, "square", "Pattern")
    shape_key = _choice(shape, SHAPES, "square", "Shape")
    eyes_key = _choice(eyes, EYES, "square", "Eye style")
    frame_key = _choice(frame, FRAMES, "none", "Frame")
    mask_key = _choice(color_mask, COLOR_MASKS, "solid", "Colour style")
    fill = _color(fill_color, "#000000")
    back = _color(back_color, "#ffffff")
    accent = _color(accent_color, "#60a5fa")
    logo_image = _logo_image(logo)
    level = "H" if logo_image is not None else error_correction
    qr = _build(data, box_size=1, border=0, error_correction=level)
    matrix = qr.get_matrix()
    size = len(matrix)
    scale = max(3, int(box_size or 10))
    quiet = max(0, int(border or 0))
    qr_px = size * scale
    pad = max(scale * 2, 12) if frame_key != "none" else 0
    if frame_key == "circle":
        # A circular frame has to clear the square code's corners, so give it
        # enough room to enclose the whole symbol instead of cutting the eyes.
        pad = max(pad, int(qr_px * 0.44))
    offset = pad + quiet * scale
    total = qr_px + offset * 2
    finders = _finder_cells(size)

    defs = []
    paint = fill
    if mask_key in {"radial", "square", "horizontal", "vertical"}:
        if mask_key == "radial":
            defs.append(
                f'<radialGradient id="qrFill" cx="50%" cy="50%" r="70%">'
                f'<stop offset="0%" stop-color="{fill}"/><stop offset="100%" stop-color="{accent}"/>'
                f"</radialGradient>"
            )
        else:
            coords = {
                "square": 'x1="0" y1="0" x2="1" y2="1"',
                "horizontal": 'x1="0" y1="0" x2="1" y2="0"',
                "vertical": 'x1="0" y1="0" x2="0" y2="1"',
            }[mask_key]
            defs.append(
                f'<linearGradient id="qrFill" {coords}>'
                f'<stop offset="0%" stop-color="{fill}"/><stop offset="100%" stop-color="{accent}"/>'
                f"</linearGradient>"
            )
        paint = "url(#qrFill)"

    if frame_key == "circle":
        # Match the raster circle frame: the backdrop is an inscribed disc so
        # the corners stay transparent instead of showing a square tile.
        elements = [
            f'<circle cx="{total / 2:.2f}" cy="{total / 2:.2f}"'
            f' r="{total / 2:.2f}" fill="{back}"/>'
        ]
    else:
        elements = [f'<rect width="100%" height="100%" fill="{back}"/>']
    if pattern_key in _RUN_PATTERNS:
        horizontal = pattern_key.startswith("horizontal")
        rounded = pattern_key.endswith("pills")
        if horizontal:
            for row, start, end in _horizontal_runs(matrix, finders, size):
                thickness = scale * (0.72 if rounded else 0.62)
                y = offset + row * scale + (scale - thickness) / 2
                x = offset + start * scale
                elements.append(_svg_rect(x, y, (end - start) * scale, thickness, thickness / 2 if rounded else thickness * 0.12, paint))
        else:
            for col, start, end in _vertical_runs(matrix, finders, size):
                thickness = scale * (0.72 if rounded else 0.62)
                x = offset + col * scale + (scale - thickness) / 2
                y = offset + start * scale
                elements.append(_svg_rect(x, y, thickness, (end - start) * scale, thickness / 2 if rounded else thickness * 0.12, paint))
    else:
        for row in range(size):
            for col in range(size):
                if not matrix[row][col] or (row, col) in finders:
                    continue
                elements.append(
                    _svg_module(
                        offset + col * scale,
                        offset + row * scale,
                        scale,
                        pattern_key,
                        shape_key,
                        paint,
                        row,
                        col,
                    )
                )

    for row, col in ((0, 0), (0, size - 7), (size - 7, 0)):
        x = offset + col * scale
        y = offset + row * scale
        span = scale * 7
        inset = scale
        if eyes_key == "circle":
            elements.append(_svg_shape(x, y, span, span, "circle", paint))
            elements.append(_svg_shape(x + inset, y + inset, span - inset * 2, span - inset * 2, "circle", back))
            elements.append(_svg_shape(x + inset * 2, y + inset * 2, span - inset * 4, span - inset * 4, "circle", paint))
        else:
            radius = span * 0.22 if eyes_key == "rounded" else 0
            elements.append(_svg_rect(x, y, span, span, radius, paint))
            elements.append(_svg_rect(x + inset, y + inset, span - inset * 2, span - inset * 2, max(0, radius - inset), back))
            elements.append(_svg_rect(x + inset * 2, y + inset * 2, span - inset * 4, span - inset * 4, max(0, radius - inset * 2), paint))

    if logo_image is not None and logo:
        mime = "image/jpeg" if logo[:2] == b"\xff\xd8" else "image/png"
        encoded = base64.b64encode(logo).decode("ascii")
        image_size = qr_px * 0.24
        image_x = offset + (qr_px - image_size) / 2
        elements.append(
            f'<image x="{image_x:.2f}" y="{image_x:.2f}" width="{image_size:.2f}" height="{image_size:.2f}"'
            f' preserveAspectRatio="xMidYMid meet" href="data:{mime};base64,{encoded}"/>'
        )

    if frame_key != "none":
        width = max(2, int(pad * 0.16))
        margin = pad * 0.30
        box = (margin, margin, total - margin, total - margin)
        radius = pad * 0.55
        common = f'fill="none" stroke="{fill}" stroke-width="{width}"'
        common_no_width = f'fill="none" stroke="{fill}"'
        if frame_key == "simple":
            elements.append(f'<rect x="{box[0]:.2f}" y="{box[1]:.2f}" width="{box[2] - box[0]:.2f}" height="{box[3] - box[1]:.2f}" rx="{radius:.2f}" {common}/>')
        elif frame_key == "rounded":
            elements.append(f'<rect x="{box[0]:.2f}" y="{box[1]:.2f}" width="{box[2] - box[0]:.2f}" height="{box[3] - box[1]:.2f}" rx="{pad * 0.95:.2f}" {common_no_width} stroke-width="{width * 1.7:.2f}"/>')
        elif frame_key == "double":
            elements.append(f'<rect x="{box[0]:.2f}" y="{box[1]:.2f}" width="{box[2] - box[0]:.2f}" height="{box[3] - box[1]:.2f}" rx="{radius:.2f}" {common}/>')
            inset = pad * 0.22
            elements.append(f'<rect x="{box[0] + inset:.2f}" y="{box[1] + inset:.2f}" width="{box[2] - box[0] - inset * 2:.2f}" height="{box[3] - box[1] - inset * 2:.2f}" rx="{radius * 0.8:.2f}" {common_no_width} stroke-width="{max(1, int(width * 0.6))}"/>')
        elif frame_key in {"dashed", "dotted"}:
            dash = f' stroke-dasharray="{pad * 0.32:.2f} {pad * 0.20:.2f}"' if frame_key == "dashed" else f' stroke-dasharray="{max(2, pad * 0.02):.2f} {max(4, pad * 0.20):.2f}" stroke-linecap="round"'
            elements.append(f'<rect x="{box[0]:.2f}" y="{box[1]:.2f}" width="{box[2] - box[0]:.2f}" height="{box[3] - box[1]:.2f}" rx="{radius:.2f}" {common}{dash}/>')
        elif frame_key == "label":
            elements.append(f'<rect x="{box[0]:.2f}" y="{box[1]:.2f}" width="{box[2] - box[0]:.2f}" height="{box[3] - box[1]:.2f}" rx="{radius:.2f}" {common}/>')
            text = escape((frame_label or "SCAN ME")[:24])
            font_size = max(9, int(pad * 0.30))
            pill_width = max(pad * 2.5, len(text) * font_size * 0.62 + pad * 0.55)
            pill_height = font_size + pad * 0.30
            pill_x = (total - pill_width) / 2
            pill_y = total - margin - pill_height - width
            elements.append(f'<rect x="{pill_x:.2f}" y="{pill_y:.2f}" width="{pill_width:.2f}" height="{pill_height:.2f}" rx="{pill_height / 2:.2f}" fill="{fill}"/>')
            elements.append(f'<text x="{total / 2:.2f}" y="{pill_y + pill_height / 2:.2f}" text-anchor="middle" dominant-baseline="central" font-family="ui-sans-serif, system-ui, sans-serif" font-size="{font_size}" font-weight="700" fill="{back}">{text}</text>')
        elif frame_key == "circle":
            centre = total / 2
            outer = total / 2 - margin
            inner = outer - pad * 0.22
            ring = max(2, int(pad * 0.045))
            elements.append(f'<circle cx="{centre:.2f}" cy="{centre:.2f}" r="{outer:.2f}" fill="none" stroke="{fill}" stroke-width="{ring}"/>')
            elements.append(f'<circle cx="{centre:.2f}" cy="{centre:.2f}" r="{inner:.2f}" fill="none" stroke="{fill}" stroke-width="{max(1, int(ring * 0.6))}"/>')
        elif frame_key == "corners":
            length = pad * 0.95
            inset = margin
            for x, y, dx, dy in (
                (inset, inset, 1, 1),
                (total - inset, inset, -1, 1),
                (inset, total - inset, 1, -1),
                (total - inset, total - inset, -1, -1),
            ):
                elements.append(f'<path d="M {x:.2f} {y:.2f} L {x + dx * length:.2f} {y:.2f} M {x:.2f} {y:.2f} L {x:.2f} {y + dy * length:.2f}" fill="none" stroke="{fill}" stroke-width="{width}" stroke-linecap="round"/>')

    raw = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="{total}" viewBox="0 0 {total} {total}">'
        + ("<defs>" + "".join(defs) + "</defs>" if defs else "")
        + "".join(elements)
        + "</svg>"
    )
    return raw.encode("utf-8")


def svg_bytes(
    data: str,
    *,
    box_size: int = 10,
    border: int = 2,
    error_correction: str = "M",
    fill_color: str = "#000000",
    back_color: str = "#ffffff",
    module_drawer: str = "square",
    size_ratio: float = 0.8,
    svg_drawer: str = "auto",
    color_mask: str = "solid",
    accent_color: str = "#60a5fa",
    mask_image: bytes | None = None,
    rounded: bool = False,
    logo: bytes | None = None,
    pattern: str = "",
    shape: str = "square",
    eyes: str = "square",
    frame: str = "none",
    frame_label: str = "SCAN ME",
) -> bytes:
    """Return a standalone SVG with a solid plate behind the modules.

    A centre logo is embedded as a base64 ``<image>``.  Gradient and image
    colour masks are raster-only, so SVG output uses the module colour.
    """
    module = _require()
    if _custom_requested(pattern, shape, eyes, frame):
        return _custom_svg(
            data,
            box_size=box_size,
            border=border,
            error_correction=error_correction,
            fill_color=fill_color,
            back_color=back_color,
            color_mask=color_mask,
            accent_color=accent_color,
            mask_image=mask_image,
            logo=logo,
            pattern=pattern,
            shape=shape,
            eyes=eyes,
            frame=frame,
            frame_label=frame_label,
        )
    logo_image = _logo_image(logo)
    fill = _color(fill_color, "#000000")
    back = _color(back_color, "#ffffff")
    if rounded and module_drawer == "square":
        module_drawer = "rounded"
    qr = _build(
        data,
        box_size=box_size,
        border=border,
        error_correction="H" if logo_image is not None else error_correction,
    )
    options: dict[str, Any] = {}
    try:
        options["module_drawer"] = _svg_drawer(
            svg_drawer, module_drawer, size_ratio
        )
    except ImportError:  # older qrcode builds only ship raster drawers
        pass
    image = qr.make_image(
        image_factory=module.image.svg.SvgPathImage, **options
    )
    buffer = io.BytesIO()
    image.save(buffer)
    raw = buffer.getvalue()
    overlay = b""
    if logo_image is not None:
        mime = "image/jpeg" if (logo and logo[:2] == b"\xff\xd8") else "image/png"
        encoded = base64.b64encode(logo or b"").decode("ascii")
        # Leave a white margin around the logo so the code stays readable.
        overlay = (
            b'<rect x="36%" y="36%" width="28%" height="28%" rx="3%" fill="'
            + back.encode("ascii")
            + b'"/>'
            + b'<image x="39%" y="39%" width="22%" height="22%" '
            + b'preserveAspectRatio="xMidYMid meet" href="data:'
            + mime.encode("ascii")
            + b";base64,"
            + encoded.encode("ascii")
            + b'"/>'
        )
    # Recolour module shapes before adding the background, so the background
    # rect is not overwritten.  Path drawers emit one <path>; rect/circle
    # drawers emit one element per module (with an svg: namespace prefix).
    fill_bytes = fill.encode("ascii")

    def recolour(match: re.Match[bytes]) -> bytes:
        name, attrs = match.group(1), match.group(2)
        if re.search(rb'\bfill="[^"]*"', attrs):
            attrs = re.sub(
                rb'\bfill="[^"]*"',
                b'fill="' + fill_bytes + b'"',
                attrs,
                count=1,
            )
        else:
            attrs = b' fill="' + fill_bytes + b'"' + attrs
        return b"<" + name + attrs + b">"

    raw = re.sub(
        rb"<((?:svg:)?(?:path|rect|circle|ellipse|polygon|polyline))\b([^>]*)>",
        recolour,
        raw,
    )
    raw = re.sub(
        rb"(<svg\b[^>]*>)",
        rb'\1<rect width="100%" height="100%" fill="'
        + back.encode("ascii")
        + rb'"/>',
        raw,
        count=1,
    )
    if overlay:
        # Draw the logo after the modules; otherwise the code covers it.
        raw = re.sub(rb"</svg>\s*$", overlay + b"</svg>", raw, count=1)
    return raw


def _raster_bytes(
    data: str,
    output_format: str,
    *,
    box_size: int = 10,
    border: int = 2,
    error_correction: str = "M",
    fill_color: str = "#000000",
    back_color: str = "#ffffff",
    module_drawer: str = "square",
    size_ratio: float = 0.8,
    svg_drawer: str = "auto",
    color_mask: str = "solid",
    accent_color: str = "#60a5fa",
    mask_image: bytes | None = None,
    rounded: bool = False,
    logo: bytes | None = None,
    pattern: str = "",
    shape: str = "square",
    eyes: str = "square",
    frame: str = "none",
    frame_label: str = "SCAN ME",
) -> bytes:
    if not png_available():
        raise QRCodeError(
            "PNG and JPEG output need Pillow. Install it with:\n"
            "  python3 -m pip install --user pillow"
        )
    if _custom_requested(pattern, shape, eyes, frame):
        return _custom_raster(
            data,
            output_format,
            box_size=box_size,
            border=border,
            error_correction=error_correction,
            fill_color=fill_color,
            back_color=back_color,
            color_mask=color_mask,
            accent_color=accent_color,
            mask_image=mask_image,
            logo=logo,
            pattern=pattern,
            shape=shape,
            eyes=eyes,
            frame=frame,
            frame_label=frame_label,
        )
    drawer_key = _choice(module_drawer, MODULE_DRAWERS, "square", "Module style")
    mask_key = _choice(color_mask, COLOR_MASKS, "solid", "Colour style")
    if rounded and drawer_key == "square":
        drawer_key = "rounded"
    logo_image = _logo_image(logo)
    fill = _color(fill_color, "#000000")
    back = _color(back_color, "#ffffff")
    accent = _color(accent_color, "#60a5fa")
    # A centre logo hides modules, so use the strongest correction available.
    chosen_level = "H" if logo_image is not None else error_correction
    qr = _build(
        data,
        box_size=box_size,
        border=border,
        error_correction=chosen_level,
    )

    # python-qrcode's colour masks treat a pure-black background as if it were
    # the (black) module colour and skip recolouring the modules.  Rendering
    # against a near-black sentinel and cleaning it up afterwards supports any
    # palette, including #000000 backgrounds with gradients or logos.
    back_rgb = _rgb(back)
    sentinel = None
    render_back = back_rgb
    if back_rgb == (0, 0, 0):
        # Pick a sentinel that is not one of the requested colours, so a
        # near-black module colour is not mistaken for the background.
        used = {_rgb(fill), _rgb(accent)}
        for value in range(1, 32):
            candidate = (value, value, value)
            if candidate not in used:
                sentinel = candidate
                break
        render_back = sentinel or (1, 1, 1)

    simple = (
        drawer_key == "square"
        and mask_key == "solid"
        and logo_image is None
    )
    if simple:
        image = qr.make_image(fill_color=fill, back_color=back)
    else:
        from qrcode.image.styledpil import StyledPilImage

        options: dict[str, Any] = {
            "module_drawer": _pil_drawer(drawer_key, size_ratio),
            "color_mask": _color_mask(
                mask_key,
                render_back,
                _rgb(fill),
                _rgb(accent),
                _mask_image(mask_image) if mask_key == "image" else None,
            ),
        }
        if logo_image is not None:
            options["embedded_image"] = logo_image
            options["embedded_image_ratio"] = 0.24
        image = qr.make_image(image_factory=StyledPilImage, **options)
        if sentinel:
            image = _blacken_mask_sentinel(image, sentinel)

    buffer = io.BytesIO()
    if output_format.upper() == "JPEG":
        image.convert("RGB").save(
            buffer, format="JPEG", quality=95, subsampling=0
        )
    else:
        image.save(buffer, format="PNG")
    return buffer.getvalue()


def png_bytes(
    data: str,
    *,
    box_size: int = 10,
    border: int = 2,
    error_correction: str = "M",
    fill_color: str = "#000000",
    back_color: str = "#ffffff",
    module_drawer: str = "square",
    size_ratio: float = 0.8,
    svg_drawer: str = "auto",
    color_mask: str = "solid",
    accent_color: str = "#60a5fa",
    mask_image: bytes | None = None,
    rounded: bool = False,
    logo: bytes | None = None,
    pattern: str = "",
    shape: str = "square",
    eyes: str = "square",
    frame: str = "none",
    frame_label: str = "SCAN ME",
) -> bytes:
    """Return a PNG QR code (requires Pillow)."""
    return _raster_bytes(
        data,
        "PNG",
        box_size=box_size,
        border=border,
        error_correction=error_correction,
        fill_color=fill_color,
        back_color=back_color,
        module_drawer=module_drawer,
        size_ratio=size_ratio,
        svg_drawer=svg_drawer,
        color_mask=color_mask,
        accent_color=accent_color,
        mask_image=mask_image,
        rounded=rounded,
        logo=logo,
        pattern=pattern,
        shape=shape,
        eyes=eyes,
        frame=frame,
        frame_label=frame_label,
    )


def jpeg_bytes(
    data: str,
    *,
    box_size: int = 10,
    border: int = 2,
    error_correction: str = "M",
    fill_color: str = "#000000",
    back_color: str = "#ffffff",
    module_drawer: str = "square",
    size_ratio: float = 0.8,
    svg_drawer: str = "auto",
    color_mask: str = "solid",
    accent_color: str = "#60a5fa",
    mask_image: bytes | None = None,
    rounded: bool = False,
    logo: bytes | None = None,
    pattern: str = "",
    shape: str = "square",
    eyes: str = "square",
    frame: str = "none",
    frame_label: str = "SCAN ME",
) -> bytes:
    """Return a JPEG QR code (requires Pillow)."""
    return _raster_bytes(
        data,
        "JPEG",
        box_size=box_size,
        border=border,
        error_correction=error_correction,
        fill_color=fill_color,
        back_color=back_color,
        module_drawer=module_drawer,
        size_ratio=size_ratio,
        svg_drawer=svg_drawer,
        color_mask=color_mask,
        accent_color=accent_color,
        mask_image=mask_image,
        rounded=rounded,
        logo=logo,
        pattern=pattern,
        shape=shape,
        eyes=eyes,
        frame=frame,
        frame_label=frame_label,
    )


def ascii_art(
    data: str,
    *,
    border: int = 2,
    error_correction: str = "M",
    ansi: bool = False,
) -> str:
    """Render a QR code for a terminal."""
    qr = _build(
        data,
        box_size=1,
        border=border,
        error_correction=error_correction,
    )
    matrix = qr.get_matrix()
    if ansi:
        dark = "\033[40m  \033[0m"
        light = "\033[47m  \033[0m"
        return "\n".join(
            "".join(dark if cell else light for cell in row) for row in matrix
        )
    return "\n".join(
        "".join("██" if cell else "  " for cell in row) for row in matrix
    )


def render(
    data: str,
    fmt: str,
    *,
    box_size: int = 10,
    border: int = 2,
    error_correction: str = "M",
    fill_color: str = "#000000",
    back_color: str = "#ffffff",
    module_drawer: str = "square",
    size_ratio: float = 0.8,
    svg_drawer: str = "auto",
    color_mask: str = "solid",
    accent_color: str = "#60a5fa",
    mask_image: bytes | None = None,
    rounded: bool = False,
    logo: bytes | None = None,
    pattern: str = "",
    shape: str = "square",
    eyes: str = "square",
    frame: str = "none",
    frame_label: str = "SCAN ME",
    ansi: bool = False,
) -> bytes:
    """Render a QR code in ``svg``, ``png``, ``jpeg`` or ``txt`` format."""
    key = str(fmt or "png").lower().lstrip(".")
    if key in {"txt", "ascii", "text"} and color_mask == "image":
        raise QRCodeError("Colour-mask images need PNG or JPEG output.")
    options = {
        "box_size": box_size,
        "border": border,
        "error_correction": error_correction,
        "fill_color": fill_color,
        "back_color": back_color,
        "module_drawer": module_drawer,
        "size_ratio": size_ratio,
        "svg_drawer": svg_drawer,
        "color_mask": color_mask,
        "accent_color": accent_color,
        "mask_image": mask_image,
        "rounded": rounded,
        "logo": logo,
        "pattern": pattern,
        "shape": shape,
        "eyes": eyes,
        "frame": frame,
        "frame_label": frame_label,
    }
    if key == "svg":
        return svg_bytes(data, **options)
    if key == "png":
        return png_bytes(data, **options)
    if key in {"jpg", "jpeg"}:
        return jpeg_bytes(data, **options)
    if key in {"txt", "ascii", "text"}:
        if logo:
            raise QRCodeError("Centre logos need PNG, JPEG or SVG output.")
        return ascii_art(
            data,
            border=border,
            error_correction=error_correction,
            ansi=ansi,
        ).encode("utf-8")
    raise QRCodeError("Choose a PNG, JPEG, SVG or TXT output format.")


def save(
    data: str,
    path: str | Path,
    *,
    box_size: int = 10,
    border: int = 2,
    error_correction: str = "M",
    fill_color: str = "#000000",
    back_color: str = "#ffffff",
    module_drawer: str = "square",
    size_ratio: float = 0.8,
    svg_drawer: str = "auto",
    color_mask: str = "solid",
    accent_color: str = "#60a5fa",
    mask_image: bytes | None = None,
    rounded: bool = False,
    logo: bytes | None = None,
    pattern: str = "",
    shape: str = "square",
    eyes: str = "square",
    frame: str = "none",
    frame_label: str = "SCAN ME",
) -> Path:
    """Write a QR code to ``path``, choosing the format from the extension."""
    target = Path(path).expanduser()
    if not target.suffix:
        target = target.with_suffix(".png")
    suffix = target.suffix.lower().lstrip(".")
    if suffix not in {"svg", "png", "jpg", "jpeg", "txt"}:
        raise QRCodeError("Use a .png, .jpg, .jpeg, .svg or .txt output file.")
    payload = render(
        data,
        suffix,
        box_size=box_size,
        border=border,
        error_correction=error_correction,
        fill_color=fill_color,
        back_color=back_color,
        module_drawer=module_drawer,
        size_ratio=size_ratio,
        svg_drawer=svg_drawer,
        color_mask=color_mask,
        accent_color=accent_color,
        mask_image=mask_image,
        rounded=rounded,
        logo=logo,
        pattern=pattern,
        shape=shape,
        eyes=eyes,
        frame=frame,
        frame_label=frame_label,
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return target
