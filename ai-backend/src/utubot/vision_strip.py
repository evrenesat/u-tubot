"""The strip of frames a research question looks at: the offsets around the paused moment, and one contact sheet of them."""

from __future__ import annotations

import io

JPEG_QUALITY = 80
LABEL_FILL = (255, 255, 255)
SHEET_FILL = (0, 0, 0)


def strip_times(
    offsets: list[float], position: float, duration: float | None
) -> list[tuple[float, float, bool]]:
    """(offset, seconds, is_moment) for the moment and each offset from `position`, clamped to 0 and to `duration`.

    Clamped duplicates are dropped (the moment wins). The result is in time order.
    """
    top = duration if duration and duration > 0 else None

    def clamp(seconds: float) -> float:
        seconds = max(0.0, seconds)
        return seconds if top is None else min(seconds, top)

    moment = clamp(position)
    out = [(round(moment - position, 1), moment, True)]
    seen = {round(moment, 3)}
    for offset in offsets:
        at = clamp(position + offset)
        if round(at, 3) not in seen:
            seen.add(round(at, 3))
            out.append((round(at - position, 1), at, False))
    return sorted(out, key=lambda item: item[1])


def offset_label(offset: float) -> str:
    if offset == 0:
        return "0 s (the pause)"
    return f"{offset:+g} s"


def contact_sheet(frames: list[tuple[str, bytes]], width: int) -> bytes:
    """One JPEG of the frames side by side in the given order, each labelled, no wider than `width`.

    Needs Pillow (the `watched` extra); the caller checks it is importable.
    """
    from PIL import Image, ImageDraw

    tile_w = max(1, width // len(frames))
    tiles = []
    for label, data in frames:
        with Image.open(io.BytesIO(data)) as picture:
            picture.load()
            rgb = picture.convert("RGB")
        tiles.append((label, rgb.resize((tile_w, max(1, round(rgb.height * tile_w / rgb.width))))))
    band = max(16, tile_w // 12)
    sheet = Image.new(
        "RGB", (tile_w * len(tiles), max(tile.height for _, tile in tiles) + band), SHEET_FILL
    )
    draw = ImageDraw.Draw(sheet)
    for index, (label, tile) in enumerate(tiles):
        left = index * tile_w
        draw.text((left + 4, band // 4), label, fill=LABEL_FILL)
        sheet.paste(tile, (left, band))
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=JPEG_QUALITY)
    return out.getvalue()


def pillow_available() -> bool:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False
    return True
