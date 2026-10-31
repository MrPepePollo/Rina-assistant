"""Pruebas del filtro de voz. Las de integración requieren VOICEVOX en el puerto 50021."""
import io
import sys
import unittest
import urllib.request
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "tts"))
from voicevox import (  # noqa: E402
    NO_STYLE, RINA_STYLE, VoicevoxClient, apply_style, mouth_timeline, normalize_text, split_pauses,
)

SPEAKER = 47


def mora(vowel, pitch, consonant=None):
    return {"text": "ア", "consonant": consonant, "consonant_length": 0.05 if consonant else None,
            "vowel": vowel, "vowel_length": 0.1, "pitch": pitch}


def fake_query():
    return {
        "accent_phrases": [
            {"moras": [mora("a", 5.0), mora("o", 6.0, "k")], "accent": 1, "is_interrogative": False,
             "pause_mora": mora("pau", 0.0)},
            {"moras": [mora("I", 0.0, "k"), mora("N", 4.0)], "accent": 1, "is_interrogative": True,
             "pause_mora": None},
        ],
        "speedScale": 1.0, "volumeScale": 1.0, "prePhonemeLength": 0.1, "postPhonemeLength": 0.1,
    }


class PureTests(unittest.TestCase):
    def test_terminos_conocidos(self):
        terms = {"璃奈": "りな", "pnpm": "ピーエヌピーエム"}
        self.assertEqual(normalize_text("璃奈のpnpm", terms), "りなのピーエヌピーエム")
        self.assertEqual(normalize_text("xpnpmx", terms), "xpnpmx")

    def test_pausas_y_puntos_suspensivos(self):
        text, kinds, leading, trailing = split_pauses("……えっと、ログ……見せて。直そう。")
        self.assertEqual(text, "えっと、ログ、見せて。直そう。")
        self.assertEqual(kinds, ["comma", "ellipsis", "sentence"])
        self.assertTrue(leading)
        self.assertFalse(trailing)
        self.assertTrue(split_pauses("そうなの……")[3])

    def test_filtro_reduce_el_rango_y_no_altera_el_original(self):
        original = fake_query()
        styled = apply_style(original, ["comma"], False, False, RINA_STYLE)
        self.assertEqual(original["accent_phrases"][0]["moras"][0]["pitch"], 5.0)
        pitches = [m["pitch"] for p in styled["accent_phrases"] for m in p["moras"] if m["pitch"] > 0]
        self.assertLess(max(pitches) - min(pitches), 2.0)
        self.assertEqual(styled["accent_phrases"][0]["pause_mora"]["vowel_length"], RINA_STYLE.comma_pause_s)

    def test_linea_de_tiempo(self):
        timeline, duration = mouth_timeline(fake_query())
        mouths = [m for _, m in timeline]
        self.assertEqual(mouths, [None, "あ", "お", None, "い", "ん", None])
        self.assertEqual([t for t, _ in timeline], sorted(t for t, _ in timeline))
        self.assertAlmostEqual(duration, 0.1 + 0.1 + 0.15 + 0.1 + 0.15 + 0.1 + 0.15 + 0.1)


def engine_up():
    try:
        urllib.request.urlopen("http://127.0.0.1:50021/version", timeout=1)
        return True
    except OSError:
        return False


@unittest.skipUnless(engine_up(), "VOICEVOX no está disponible")
class EngineTests(unittest.TestCase):
    CASES = ["うん。", "えっと……ログ、見せて。一緒に直そう。", "璃奈ちゃんボード、むんっ。", "……そうなの？ buildは大丈夫？", "FPSが上がったの……"]

    def test_la_boca_coincide_con_el_audio(self):
        client = VoicevoxClient()
        for style in (RINA_STYLE, NO_STYLE):
            for text in self.CASES:
                wav, _, duration, _ = client.speak(text, SPEAKER, style)
                with wave.open(io.BytesIO(wav)) as f:
                    real = f.getnframes() / f.getframerate()
                self.assertLess(abs(real - duration), 0.06, f"{text}: {real} frente a {duration}")

    def test_lee_el_nombre(self):
        kana = VoicevoxClient().speak("璃奈ちゃんボード", SPEAKER)[3]["kana"]
        self.assertIn("リナ", kana.replace("'", ""))


if __name__ == "__main__":
    unittest.main()
