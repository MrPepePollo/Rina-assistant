#!/usr/bin/env python3
"""Dibuja desde el PMX todas las piezas del Rina-chan Board en una hoja SVG.

Cada expresión del modelo es un material con geometría propia, así que basta
con proyectar sus triángulos de frente. No requiere Blender.
Uso: board_sheet.py modelo.pmx salida.html
"""
import html
import struct
import sys


class Reader:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, n):
        value = self.data[self.pos:self.pos + n]
        self.pos += n
        return value

    def unpack(self, fmt):
        size = struct.calcsize("<" + fmt)
        value = struct.unpack("<" + fmt, self.take(size))
        return value[0] if len(value) == 1 else value


def load(path):
    r = Reader(open(path, "rb").read())
    assert r.take(4) == b"PMX "
    r.unpack("f")
    globals_ = list(r.take(r.unpack("B")))
    encoding = "utf-16-le" if globals_[0] == 0 else "utf-8"
    add_uv, vertex_size, texture_size, bone_size = globals_[1], globals_[2], globals_[3], globals_[5]

    def text():
        return r.take(r.unpack("i")).decode(encoding, "replace")

    for _ in range(4):
        text()

    vertices = []
    for _ in range(r.unpack("i")):
        x, y, z = r.unpack("3f")
        r.take(12 + 8 + 16 * add_uv)
        weight = r.unpack("B")
        r.take({0: bone_size, 1: bone_size * 2 + 4, 2: bone_size * 4 + 16,
                3: bone_size * 2 + 40, 4: bone_size * 4 + 16}[weight])
        r.take(4)
        vertices.append((x, y, z))

    index_code = {1: "B", 2: "H", 4: "i"}[vertex_size]
    count = r.unpack("i")
    indices = struct.unpack(f"<{count}{index_code}", r.take(count * vertex_size))

    for _ in range(r.unpack("i")):
        text()

    materials, offset = [], 0
    for _ in range(r.unpack("i")):
        name = text()
        text()
        r.take(16 + 12 + 4 + 12 + 1 + 16 + 4)
        r.take(texture_size * 2 + 1)
        if r.unpack("B") == 0:
            r.take(texture_size)
        else:
            r.take(1)
        text()
        faces = r.unpack("i")
        materials.append((name, indices[offset:offset + faces]))
        offset += faces
    return vertices, materials


def bounds(vertices, tris):
    pts = [vertices[i] for i in tris]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), max(xs), min(ys), max(ys)


def svg(vertices, layers, frame, size=150):
    x0, x1, y0, y1 = frame
    scale = (size - 16) / max(x1 - x0, y1 - y0)
    width, height = (x1 - x0) * scale, (y1 - y0) * scale
    ox, oy = (size - width) / 2, (size - height) / 2
    body = []
    for tris in layers:
        for t in range(0, len(tris) - 2, 3):
            pts = " ".join(
                f"{ox + (x1 - vertices[i][0]) * scale:.1f},{oy + (y1 - vertices[i][1]) * scale:.1f}"
                for i in tris[t:t + 3]
            )
            body.append(f'<polygon points="{pts}"/>')
    return (f'<svg viewBox="0 0 {size} {size}" role="img" width="{size}" height="{size}">'
            f'<rect width="{size}" height="{size}" rx="14" class="bg"/>'
            f'<g class="led">{"".join(body)}</g></svg>')


def main(path, out):
    vertices, materials = load(path)
    parts = {name: tris for name, tris in materials if name.startswith(("Eye ", "Mouth "))}
    every = [i for name, tris in parts.items() if "Rinablank" not in name for i in tris]
    frame = bounds(vertices, every)
    neutral_eye, neutral_mouth = parts["Eye Neutral"], parts["Mouth Neutral"]

    def card(title, layers):
        return f'<figure>{svg(vertices, layers, frame)}<figcaption>{html.escape(title)}</figcaption></figure>'

    eyes = [card(n.removeprefix("Eye "), [t, neutral_mouth]) for n, t in parts.items() if n.startswith("Eye ")]
    mouths = [card(n.removeprefix("Mouth "), [neutral_eye, t]) for n, t in parts.items() if n.startswith("Mouth ")]
    page = f"""<!doctype html><html lang="es"><meta charset="utf-8"><title>Tablero de Rina</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>:root{{color-scheme:dark}}body{{background:#17151c;color:#eee;font:15px system-ui;margin:0;padding:16px}}
h2{{font-weight:600;margin:20px 0 10px}}section{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px}}
figure{{margin:0;text-align:center}}figcaption{{margin-top:6px;color:#c9c5d2}}svg{{max-width:100%;height:auto}}
.bg{{fill:#fafafd}}.led polygon{{fill:#e0529c;stroke:#e0529c;stroke-width:.3}}</style>
<h1>Tablero de Rina: piezas del modelo</h1>
<p>Geometría real del PMX, vista de frente. Ojos combinados con la boca neutral y bocas con los ojos neutrales.</p>
<h2>Ojos ({len(eyes)})</h2><section>{"".join(eyes)}</section>
<h2>Bocas ({len(mouths)})</h2><section>{"".join(mouths)}</section></html>"""
    open(out, "w", encoding="utf-8").write(page)
    print(len(eyes), "ojos,", len(mouths), "bocas ->", out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
