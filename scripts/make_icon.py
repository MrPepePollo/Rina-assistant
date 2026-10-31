#!/usr/bin/env python3
"""Genera el icono de la app: el Rina-chan Board con su cara en puntos. Dibujado aquí, sin usar recursos del modelo."""
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "app" / "icons" / "rina.svg"
SIZE = 512
FACE = [
    "......................",
    "...###..........###...",
    "..#...#........#...#..",
    ".#.....#......#.....#.",
    "......................",
    "......................",
    "......................",
    "....#............#....",
    ".....#..........#.....",
    "......##......##......",
    "........######........",
]
STAR = ["...#...", "...#...", "#######", ".#####.", "..###..", ".##.##.", ".#...#."]


def octagon(inset, chamfer):
    low, high = inset, SIZE - inset
    return " ".join(f"{x},{y}" for x, y in [
        (low + chamfer, low), (high - chamfer, low), (high, low + chamfer), (high, high - chamfer),
        (high - chamfer, high), (low + chamfer, high), (low, high - chamfer), (low, low + chamfer)])


def dots(rows, left, top, dot, color):
    return "".join(f'<rect x="{left + x * dot}" y="{top + y * dot}" width="{dot - 2}" height="{dot - 2}" fill="{color}"/>'
                   for y, row in enumerate(rows) for x, cell in enumerate(row) if cell == "#")


parts = [
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="0 0 {SIZE} {SIZE}">',
    '<defs><linearGradient id="frame" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7fdcfa"/><stop offset=".45" stop-color="#36a9ec"/><stop offset="1" stop-color="#1b7fd8"/></linearGradient></defs>',
    f'<polygon points="{octagon(14, 92)}" fill="url(#frame)"/>',
    f'<polygon points="{octagon(44, 78)}" fill="#f06aa8"/>',
    f'<polygon points="{octagon(56, 72)}" fill="#ffffff"/>',
]
# La cuadrícula termina en el borde del tablero, también en sus esquinas recortadas.
LOW, HIGH, CHAMFER = 56, SIZE - 56, 72
for step in range(84, 440, 24):
    corner = max(0, CHAMFER - min(step - LOW, HIGH - step))
    start, end = LOW + corner, HIGH - corner
    parts.append(f'<path d="M{step} {start}V{end}M{start} {step}H{end}" stroke="#e1e7f2" stroke-width="2"/>')
parts.append(dots(FACE, 58, 150, 18, "#d81f7c"))
parts.append(dots(STAR, 350, 84, 8, "#1d8fe0"))
parts.append("</svg>")
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("\n".join(parts), encoding="utf-8")
print(OUT)
