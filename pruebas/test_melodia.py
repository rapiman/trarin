"""De un tarareo (sintético, con vibrato, deslizamientos, desafinado y ruido) a sus
notas, y de un .mid a una sesión de Pro Tools."""

import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from trarin import componer          # noqa: E402

MELODIA = "D4:1/4 F4 A4:1/2 | A4:1/4 G4 F4 E4 | F4:1/2 D4 | C4:1/4 D4 D4:1/2"


def tararear(ruta, texto=MELODIA, bpm=100, cents=-30, inicio_s=0.0, semilla=3):
    """Una voz de mentira: armónicos, vibrato, llegada deslizada a cada nota, una
    consonante corta entre notas, desafinado parejo y al azar, y ruido de sala."""
    import numpy as np
    from trarin import audio
    fs, azar = 48000, np.random.default_rng(semilla)
    notas = componer.planear({"bpm": bpm, "pistas": [{"notas": texto}]})["pistas"][0]["notas"]
    s = 60 / bpm / 960
    x = np.zeros(int((inicio_s + (notas[-1][0] + notas[-1][1]) * s + 0.5) * fs))
    antes = notas[0][2]
    for t, d, n, _ in notas:
        a = int((inicio_s + t * s + azar.normal(0, 0.012)) * fs) if t else int(inicio_s * fs)
        m = int((d * s - 0.05) * fs)
        k = np.arange(m) / fs
        altura = n + (cents + azar.normal(0, 8)) / 100 + 0.25 * np.sin(2 * np.pi * 5.5 * k) * np.minimum(k / 0.3, 1)
        altura += (antes - n) * 0.5 * np.exp(-k / 0.015)
        fase = 2 * np.pi * np.cumsum(440 * 2 ** ((altura - 69) / 12)) / fs
        voz = sum(np.sin(h * fase) / h ** 1.2 for h in range(1, 9))
        borde = np.minimum(1, np.minimum(k / 0.03, (k[-1] - k) / 0.04))
        x[a:a + m] += 0.2 * voz * borde
        antes = n
    audio.escribir(ruta, x + azar.normal(0, 0.0015, len(x)), fs, 24)


@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("soxr"), "falta numpy o soxr")
class Melodia(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="trarin_melodia_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.wav = self.tmp / "tarareo.wav"

    def _notas(self, r):
        from trarin import melodia
        return [n[:3] for n in componer.planear(melodia.receta(r))["pistas"][0]["notas"]]

    def test_con_metronomo(self):
        from trarin import melodia
        tararear(self.wav)
        r = melodia.transcribir(self.wav, 100)
        pedidas = [n[:3] for n in componer.planear({"bpm": 100, "pistas": [{"notas": MELODIA}]})["pistas"][0]["notas"]]
        self.assertEqual([(t, n) for t, _, n in self._notas(r)], [(t, n) for t, _, n in pedidas])
        self.assertEqual(r["compases"], 4)
        self.assertAlmostEqual(r["afinacion_cents"], -30, delta=12)

    def test_libre(self):
        from trarin import melodia
        tararear(self.wav, bpm=92, inicio_s=1.3, semilla=5)
        r = melodia.transcribir(self.wav)
        self.assertAlmostEqual(r["bpm"], 92, delta=4)
        self.assertEqual([n["midi"] for n in r["notas"]], [62, 65, 69, 69, 67, 65, 64, 65, 62, 60, 62, 62])
        self.assertTrue(any("se dedujo" in x for x in r["avisos"]))

    def test_escribe_el_mid(self):
        from trarin import melodia, midi_smf
        tararear(self.wav)
        e = melodia.a_midi(melodia.transcribir(self.wav, 100), self.tmp / "idea.mid")
        self.assertEqual(len(midi_smf.leer(e["archivo"])["pistas"][1]["notas"]), 12)

    def test_lo_que_no_es_una_melodia(self):
        import numpy as np
        from trarin import audio, melodia
        audio.escribir(self.wav, np.random.default_rng(1).normal(0, 0.1, 96000), 48000)
        with self.assertRaisesRegex(audio.ErrorAudio, "altura clara|notas claras"):
            melodia.seguir(self.wav)
        audio.escribir(self.wav, np.zeros(96000), 48000)
        with self.assertRaisesRegex(audio.ErrorAudio, "no hay sonido"):
            melodia.seguir(self.wav)


class MidiASesion(unittest.TestCase):
    def test_ida_y_vuelta(self):
        from trarin.comun import a_comun, leer_nativo
        from trarin.convertir import ErrorConversion, midi_a_protools
        from trarin.revision import revisar
        tmp = Path(tempfile.mkdtemp(prefix="trarin_midi_a_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        componer.escribir({"bpm": 198, "compas": "6/8", "pistas": [
            {"nombre": "Melodia", "notas": "A4:1/4 D5:1/8 F5:1/4. | D5:1/2.", "curvas": {"expresion": "50>100:3/4"}},
            {"nombre": "Bombo", "grilla": "1/8", "golpes": {"36": "X..x.."}, "veces": 2}]}, tmp / "a.mid")
        r = midi_a_protools(tmp / "a.mid", tmp / "a.ptx")
        self.assertEqual([(p["nombre"], p["notas"]) for p in r["pistas"]], [("Melodia", 4), ("Bombo", 4)])
        self.assertTrue(any("expresión" in x and "Melodia" in x for x in r["avisos"]))
        m = a_comun(leer_nativo(str(tmp / "a.ptx")))
        self.assertEqual([p["nombre"] for p in m["pistas"]], ["Melodia", "Bombo"])
        self.assertAlmostEqual(m["tempo"][0]["bpm"], 99, places=3)
        self.assertEqual((m["compases"][0]["numerador"], m["compases"][0]["denominador"]), (6, 8))
        notas = m["pistas"][0]["clips"][0]["notas"]
        self.assertEqual([(n["tick"], n["nota"]) for n in notas], [(0, 69), (960000, 74), (1440000, 77), (2880000, 74)])
        self.assertTrue(revisar(str(tmp / "a.ptx"))["ok"])
        with self.assertRaisesRegex(ErrorConversion, "ya existe"):
            midi_a_protools(tmp / "a.mid", tmp / "a.ptx")


if __name__ == "__main__":
    unittest.main()
