#!/usr/bin/env python3
"""Genera una página de escucha a ciegas con las voces candidatas, con y sin filtro."""
import base64
import html
import io
import json
import random
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "tts"))
from voicevox import NO_STYLE, RINA_STYLE, VoicevoxClient  # noqa: E402

OUT = ROOT / "docs" / "voces.html"
SHUFFLE_SEED = 20261031
LINE_GAP_S = 0.55

CANDIDATES = [
    ("ナースロボ＿タイプＴ", "ノーマル", 47), ("ナースロボ＿タイプＴ", "内緒話", 50),
    ("琴詠ニア", "ノーマル", 74), ("猫使ビィ", "人見知り", 60), ("猫使ビィ", "おちつき", 59),
    ("暁記ミタマ", "ノーマル", 122), ("暁記ミタマ", "ささやき", 125), ("Voidoll", "ノーマル", 89),
    ("ユーレイちゃん", "ささやき", 105), ("あんこもん", "けだるげ", 116),
]

LINES = [
    ("おかえり。お疲れ様。", "Qué bueno que volviste. Buen trabajo."),
    ("いいよ。……勝つからね。璃奈ちゃんボード、むんっ。", "Acepto. ...Voy a ganar. Rina-chan Board: ¡mun!"),
    ("……四十分も、無駄になったね。", "...40 minutos desperdiciados."),
    ("うん、絶対、見つけるよ。", "Sí, seguro que lo encontramos."),
]


def combine(client, speaker, style):
    frames, rate = [], 24000
    for text, _ in LINES:
        wav = client.speak(text, speaker, style)[0]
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


def to_data_uri(wav):
    with tempfile.TemporaryDirectory() as tmp:
        source, target = Path(tmp) / "a.wav", Path(tmp) / "a.ogg"
        source.write_bytes(wav)
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-i", str(source), "-c:a", "libopus", "-b:a", "48k", str(target)],
            check=True,
        )
        return "data:audio/ogg;base64," + base64.b64encode(target.read_bytes()).decode()


def main():
    client = VoicevoxClient()
    order = CANDIDATES[:]
    random.Random(SHUFFLE_SEED).shuffle(order)
    cards, key = [], {}
    for index, (name, style_name, speaker) in enumerate(order):
        letter = chr(ord("A") + index)
        start = time.perf_counter()
        styled = to_data_uri(combine(client, speaker, RINA_STYLE))
        plain = to_data_uri(combine(client, speaker, NO_STYLE))
        print(f"{letter}: {time.perf_counter() - start:.1f} s", flush=True)
        key[letter] = f"{name} · {style_name} (ID {speaker})"
        cards.append(
            f'<article><h2>{letter}<span class="name" data-letter="{letter}"></span></h2>'
            f'<label>Con filtro<audio controls preload="none" src="{styled}"></audio></label>'
            f'<label>Sin filtro<audio controls preload="none" src="{plain}"></audio></label></article>'
        )
    lines = "".join(f"<li><span lang=\"ja\">{html.escape(ja)}</span><small>{html.escape(es)}</small></li>" for ja, es in LINES)
    page = f"""<!doctype html><html lang="es"><meta charset="utf-8"><title>Voces de Rina</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{{color-scheme:dark;--bg:#17151c;--card:#221f2a;--text:#f1eff5;--muted:#b5b0c0;--accent:#e0529c}}
body{{margin:0;padding:24px 16px 48px;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,sans-serif}}
main{{max-width:960px;margin:auto}}h1{{margin:0 0 4px;font-size:28px}}p{{color:var(--muted);margin:0 0 16px}}
ol{{padding-left:20px;margin:0 0 24px}}li{{margin-bottom:8px}}li small{{display:block;color:var(--muted)}}
section{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px}}
article{{background:var(--card);border-radius:12px;padding:16px}}h2{{margin:0 0 10px;color:var(--accent);font-size:24px}}
.name{{display:block;color:var(--text);font-size:14px;font-weight:500}}label{{display:block;font-size:13px;color:var(--muted);margin-top:8px}}
audio{{width:100%;height:36px;margin-top:4px}}button{{margin-top:24px;padding:10px 16px;border:0;border-radius:8px;background:var(--accent);color:#fff;font:inherit;cursor:pointer}}
</style><main>
<h1>Voces de Rina</h1>
<p>Escucha sin ver los nombres y elige por su forma de hablar. Todas son voces con licencia de VOICEVOX. Dime la letra, y si prefieres con o sin filtro.</p>
<ol>{lines}</ol><section>{"".join(cards)}</section>
<button id="reveal">Mostrar nombres</button>
<p style="margin-top:12px">Créditos: VOICEVOX y el nombre de cada voz al revelarla.</p>
</main><script>
const key={json.dumps(key, ensure_ascii=False)};
document.getElementById("reveal").onclick=()=>document.querySelectorAll(".name").forEach(e=>e.textContent=key[e.dataset.letter]);
document.querySelectorAll("audio").forEach(a=>a.addEventListener("play",()=>document.querySelectorAll("audio").forEach(o=>{{if(o!==a)o.pause()}})));
</script></html>"""
    OUT.write_text(page, encoding="utf-8")
    print(f"{OUT} {OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
