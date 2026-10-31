#!/usr/bin/env python3
"""Genera variantes de tono de la voz elegida para compararlas por oído."""
import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend" / "tts"))
import io  # noqa: E402
import wave  # noqa: E402

from voice_samples import LINE_GAP_S, LINES, to_data_uri  # noqa: E402
from voicevox import NO_STYLE, VoicevoxClient  # noqa: E402

SPEAKER = 47
PITCHES = [0.0, 0.02, 0.04, 0.06, 0.08, 0.10]
OUT = ROOT / "docs" / "voz-tono.html"


def combine(client, pitch):
    frames, rate = [], 24000
    for text, _ in LINES:
        wav = client.speak(text, SPEAKER, NO_STYLE, pitch_scale=pitch)[0]
        with wave.open(io.BytesIO(wav)) as f:
            rate = f.getframerate()
            frames.append(f.readframes(f.getnframes()))
            frames.append(b"\0\0" * int(rate * LINE_GAP_S))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"".join(frames))
    return buffer.getvalue()


def main():
    client = VoicevoxClient()
    cards = []
    for pitch in PITCHES:
        label = "Original" if pitch == 0 else f"+{pitch:.2f}"
        cards.append(
            f'<article><h2>{label}</h2><audio controls preload="none" src="{to_data_uri(combine(client, pitch))}"></audio></article>'
        )
    lines = "".join(f'<li><span lang="ja">{html.escape(ja)}</span><small>{html.escape(es)}</small></li>' for ja, es in LINES)
    OUT.write_text(f"""<!doctype html><html lang="es"><meta charset="utf-8"><title>Tono de la voz</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{{color-scheme:dark;--bg:#17151c;--card:#221f2a;--text:#f1eff5;--muted:#b5b0c0;--accent:#e0529c}}
body{{margin:0;padding:24px 16px 48px;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,sans-serif}}
main{{max-width:760px;margin:auto}}h1{{margin:0 0 4px;font-size:28px}}p{{color:var(--muted);margin:0 0 16px}}
ol{{padding-left:20px;margin:0 0 24px}}li{{margin-bottom:8px}}li small{{display:block;color:var(--muted)}}
section{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px}}
article{{background:var(--card);border-radius:12px;padding:16px}}h2{{margin:0 0 8px;color:var(--accent);font-size:20px}}audio{{width:100%;height:36px}}
</style><main><h1>Tono de la voz</h1>
<p>Nurse Robo Type T, sin filtro. Sube el tono hasta justo antes de que empiece a sonar robótica y dime el valor.</p>
<ol>{lines}</ol><section>{"".join(cards)}</section></main>
<script>document.querySelectorAll("audio").forEach(a=>a.addEventListener("play",()=>document.querySelectorAll("audio").forEach(o=>{{if(o!==a)o.pause()}})));</script></html>""", encoding="utf-8")
    print(OUT, f"{OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
