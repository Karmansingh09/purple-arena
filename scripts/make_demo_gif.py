#!/usr/bin/env python3
"""Render docs/replay.json into an animated terminal-style GIF for the README.

Usage: python3 scripts/make_demo_gif.py
Writes assets/demo.gif. Pure Pillow; no screen recorder needed.
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
REPLAY = ROOT / "docs" / "replay.json"
OUT = ROOT / "assets" / "demo.gif"

W, H = 860, 440
BG = (15, 16, 22)
PANEL = (11, 12, 16)
FG = (205, 208, 214)
MUTED = (138, 144, 154)
COLORS = {"red": (255, 92, 108), "blue": (74, 163, 255), "referee": (245, 185, 66)}

MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


f_title = font(BOLD, 22)
f_mono = font(MONO, 15)
f_bold = font(BOLD, 15)
f_small = font(MONO, 13)

LINE_H = 24
LEFT = 24
TOP = 78
WRAP = 78


def draw_frame(events_shown, score):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # header
    d.rectangle([0, 0, W, 58], fill=PANEL)
    for i, c in enumerate(["red", "blue", "referee"]):
        d.ellipse([20 + i * 20, 20, 32 + i * 20, 32], fill=COLORS[c])
    d.text((92, 16), "Purple Arena", font=f_title, fill=FG)
    d.text((92, 40), "agentic red-vs-blue cyber range", font=f_small, fill=MUTED)
    sc = f"RED {score[0]}   BLUE {score[1]}"
    d.text((W - 230, 26), "RED", font=f_bold, fill=COLORS["red"])
    d.text((W - 190, 26), f"{score[0]}", font=f_bold, fill=FG)
    d.text((W - 150, 26), "BLUE", font=f_bold, fill=COLORS["blue"])
    d.text((W - 100, 26), f"{score[1]}", font=f_bold, fill=FG)

    y = TOP
    for ev in events_shown:
        who = ev["actor"]
        color = COLORS.get(who, FG)
        d.text((LEFT, y), who.ljust(8), font=f_bold, fill=color)
        wrapped = textwrap.wrap(ev["text"], WRAP) or [""]
        for j, line in enumerate(wrapped):
            d.text((LEFT + 90, y + j * (LINE_H - 2)), line, font=f_mono, fill=FG)
        y += LINE_H * len(wrapped)
    return img


def main():
    data = json.loads(REPLAY.read_text())
    events = data["events"]
    final = data["final"]
    frames, durations = [], []

    # intro
    frames.append(draw_frame([], (0, 0)))
    durations.append(1100)

    score = [0, 0]
    shown = []
    for ev in events:
        shown = shown + [ev]
        if ev["kind"] == "capture":
            score[0] = final["red"]
        if ev["kind"] == "score":
            score = [final["red"], final["blue"]]
        frames.append(draw_frame(shown, tuple(score)))
        durations.append(760)

    # hold final
    frames.append(draw_frame(shown, (final["red"], final["blue"])))
    durations.append(2600)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        OUT, save_all=True, append_images=frames[1:],
        duration=durations, loop=0, optimize=True,
    )
    print(f"wrote {OUT}  ({len(frames)} frames, {OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
