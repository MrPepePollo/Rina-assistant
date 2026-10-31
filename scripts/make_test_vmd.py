#!/usr/bin/env python3
"""Genera un VMD propio de saludo para probar animaciones sin depender de terceros."""
import math
import struct
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "assets" / "motions" / "prueba_saludo.vmd"
INTERPOLATION = bytes(([20, 20, 0, 0, 20, 20, 20, 20, 107, 107, 107, 107, 107, 107, 107, 107] * 4))
ARM_REST, ELBOW_REST = 0.42, -0.3
WAVE_FRAMES = 15
TOTAL_FRAMES = 90


def z_rotation(angle):
    return (0.0, 0.0, math.sin(angle / 2), math.cos(angle / 2))


def y_z_rotation(y, z):
    cy, sy, cz, sz = math.cos(y / 2), math.sin(y / 2), math.cos(z / 2), math.sin(z / 2)
    return (sy * sz, sy * cz, cy * sz, cy * cz)


def key(name, frame, rotation):
    return (
        name.encode("shift_jis").ljust(15, b"\0")
        + struct.pack("<I", frame)
        + struct.pack("<3f", 0, 0, 0)
        + struct.pack("<4f", *rotation)
        + INTERPOLATION
    )


def main():
    keys = [
        key("右腕", 0, z_rotation(ARM_REST)),
        key("右腕", 12, z_rotation(-0.75)),
        key("右腕", TOTAL_FRAMES - 12, z_rotation(-0.75)),
        key("右腕", TOTAL_FRAMES, z_rotation(ARM_REST)),
        key("右ひじ", 0, y_z_rotation(ELBOW_REST, 0)),
        key("右ひじ", TOTAL_FRAMES, y_z_rotation(ELBOW_REST, 0)),
    ]
    for index, frame in enumerate(range(12, TOTAL_FRAMES - 12, WAVE_FRAMES)):
        keys.append(key("右ひじ", frame, y_z_rotation(-0.3, -1.1 if index % 2 == 0 else -0.55)))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    data = (
        b"Vocaloid Motion Data 0002".ljust(30, b"\0")
        + b"Rina".ljust(20, b"\0")
        + struct.pack("<I", len(keys))
        + b"".join(keys)
        + struct.pack("<5I", 0, 0, 0, 0, 0)
    )
    OUT.write_bytes(data)
    print(OUT, len(keys), "claves,", len(data), "bytes")


if __name__ == "__main__":
    main()
