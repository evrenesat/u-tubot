#!/usr/bin/env python3
"""The subtitle inputs of the happy-path film (scripts/happy_path.sh muxes them into film-subs-dark.mkv, with the bottom of the picture blackened).

Writes into the folder given: cs.srt and en.srt, a cue every 10 s over the whole 300 s film (4 s each), so a viewer who looks at any
moment after the picker closes sees one; forced.srt, one Czech cue at the start, as a forced track has; and pgs.sup, one small caption
as a Blu-ray PGS (image) track, which the picker must name unsupported.
"""
import os
import struct
import sys

FILM_S = 300
CUE_EVERY_S = 10
CUE_LENGTH_S = 4
WIDTH, HEIGHT = 640, 360


def clock(seconds):
    ms = int(round(seconds * 1000))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    secs, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, ms)


def spread(text):
    cues = []
    start = 2
    while start + CUE_LENGTH_S <= FILM_S:
        n = len(cues) + 1
        cues.append("%d\n%s --> %s\n%s %d\n" % (n, clock(start), clock(start + CUE_LENGTH_S), text, n))
        start += CUE_EVERY_S
    return "\n".join(cues)


def segment(kind, pts, body):
    return b"PG" + struct.pack(">II", pts, 0) + bytes([kind]) + struct.pack(">H", len(body)) + body


def pgs(path):
    """One caption of a 64 x 24 block (palette colour 1) on a transparent picture, shown from 1 s to 3 s, as a PGS (image) track"""
    width, height = 64, 24
    rle = (bytes([0x00, 0xC0 | (width >> 8), width & 0xFF, 0x01]) + b"\x00\x00") * height
    palette = bytes([0, 0]) + bytes([0, 16, 128, 128, 0]) + bytes([1, 235, 128, 128, 255])
    window = bytes([1, 0]) + struct.pack(">HHHH", 280, 280, width, height)
    presentation = struct.pack(">HHBHBBB", WIDTH, HEIGHT, 0x10, 1, 0x80, 0, 0) + bytes([1]) + struct.pack(">HBBHH", 0, 0, 0, 280, 280)
    picture = struct.pack(">HBB", 0, 0, 0xC0) + struct.pack(">I", len(rle) + 4)[1:] + struct.pack(">HH", width, height) + rle
    empty = struct.pack(">HHBHBBB", WIDTH, HEIGHT, 0x10, 2, 0x80, 0, 0) + bytes([0])
    out = segment(0x16, 90000, presentation) + segment(0x17, 90000, window) + segment(0x14, 90000, palette)
    out += segment(0x15, 90000, picture) + segment(0x80, 90000, b"")
    out += segment(0x16, 270000, empty) + segment(0x80, 270000, b"")
    with open(path, "wb") as handle:
        handle.write(out)


def main(folder):
    os.makedirs(folder, exist_ok=True)
    files = {
        "en.srt": spread("Hello from the embedded English track"),
        "cs.srt": spread("Zdravím z vložené české stopy"),
        "forced.srt": "1\n00:00:02,000 --> 00:00:06,000\nJen cizí řeč\n",
    }
    for name, text in files.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    pgs(os.path.join(folder, "pgs.sup"))


if __name__ == "__main__":
    main(sys.argv[1])
