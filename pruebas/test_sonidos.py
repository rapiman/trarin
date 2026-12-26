"""Pasar un .mid a sonido: los instrumentos van en la copia y no en el .mid, y los
errores dicen qué falta. La prueba con sonido se salta sin FluidSynth o sin banco."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from trarin import componer, midi_smf, sonidos          # noqa: E402

RECETA = {"bpm": 120, "pistas": [
    {"nombre": "Melodia", "notas": "A4:1", "instrumento": "Flauta", "db": -6, "paneo": -100},
    {"nombre": "Bajo", "notas": "A2:1"},
    {"nombre": "Bombo", "golpes": {"36": "x..............."}}]}


def _hay_sonido():
    try:
        import lameenc  # noqa: F401
        import numpy  # noqa: F401
        return bool(sonidos.programa() and sonidos.banco())
    except (ImportError, sonidos.ErrorSonidos):
        return False


class Sonidos(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="trarin_sonidos_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.mid = self.tmp / "idea.mid"
        componer.escribir(RECETA, self.mid)

    def test_el_mid_queda_limpio_y_la_copia_no(self):
        self.assertEqual([p["controles"] for p in midi_smf.leer(self.mid)["pistas"]], [[], [], [], []])
        datos, tocan, avisos = sonidos.preparar(self.mid)
        self.assertIn(b"\x00\xc0\x49", datos)                              # flauta (73) en el canal 1
        copia = self.tmp / "copia.mid"
        copia.write_bytes(datos)
        a, b = midi_smf.leer(self.mid), midi_smf.leer(copia)
        self.assertEqual(b["pistas"][0]["controles"], [(0, 7, 71, 0), (0, 10, 0, 0)])
        self.assertEqual([p["notas"] for p in b["pistas"][1:]], [p["notas"] for p in a["pistas"]])
        self.assertEqual(([x["suena"] for x in tocan][::2], avisos), (["Flauta", "percusión"], []))

    def test_cambiar_sin_tocar_la_receta(self):
        datos, _, _ = sonidos.preparar(self.mid, {"Melodia": {"instrumento": 71}})
        self.assertIn(b"\x00\xc0\x47", datos)
        with self.assertRaisesRegex(sonidos.ErrorSonidos, "no hay una pista 'Voz'"):
            sonidos.preparar(self.mid, {"Voz": {"db": 0}})

    def test_instrumento_desconocido(self):
        with self.assertRaisesRegex(componer.ErrorReceta, "Pista 1: no se reconoce el instrumento 'serrucho'"):
            componer.planear({"bpm": 90, "pistas": [{"notas": "C4:1", "instrumento": "serrucho"}]})

    def test_sin_programa_el_mid_queda_igual(self):
        with mock.patch.dict(os.environ, {"TRARIN_FLUIDSYNTH": str(self.tmp / "no_esta")}):
            r = componer.escribir(RECETA, self.tmp / "otra.mid", mp3=True)
        self.assertIsNone(r["mp3"])
        self.assertTrue((self.tmp / "otra.mid").exists())
        self.assertTrue(any(x.startswith("sin MP3") for x in r["avisos"]))

    def test_duracion(self):
        self.assertAlmostEqual(sonidos.duracion({"ppq": 100, "tempo": [(0, 60), (200, 120)],
                                                 "pistas": [{"notas": [(0, 400, 60, 90, 0)]}]}), 3.0)

    @unittest.skipUnless(_hay_sonido(), "falta FluidSynth, un banco .sf2, numpy o lameenc")
    def test_suena(self):
        import numpy as np
        from trarin import audio
        r = componer.escribir(RECETA, self.tmp / "otra.mid", mp3=True)
        self.assertGreater(Path(r["mp3"]).stat().st_size, 10_000)
        sonidos.sonar(self.mid, str(self.tmp / "a.wav"))
        x, i = audio.leer(self.tmp / "a.wav")
        self.assertEqual((i["frecuencia"], i["canales"]), (48000, 2))
        self.assertAlmostEqual(float(np.abs(x).max()), 10 ** (-1 / 20), places=3)
        with self.assertRaisesRegex(sonidos.ErrorSonidos, "ya existe"):
            sonidos.sonar(self.mid, str(self.tmp / "a.wav"))


if __name__ == "__main__":
    unittest.main()
