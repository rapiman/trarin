"""Pruebas de cortar y comparar tomas (trarin/tomas.py) con audio armado aquí. Se saltan sin numpy."""

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

FS = 48000


def golpe(nivel, hz=175.0, largo=0.9, cae=0.07):
    import numpy as np
    t = np.arange(int(largo * FS)) / FS
    return nivel * np.sin(2 * np.pi * hz * t + 1.5) * np.exp(-t / cae)


def toma(golpes, segundos, ruido=1e-4, **k):
    """golpes: [(segundo, nivel)]."""
    import numpy as np
    x = np.random.default_rng(1).normal(0, ruido, int(segundos * FS))
    for en, nivel in golpes:
        g = golpe(nivel, **k)
        a = int(en * FS)
        x[a:a + len(g)] += g[:len(x) - a]
    return np.clip(x, -1, 1)


@unittest.skipUnless(importlib.util.find_spec("numpy"), "falta numpy")
class Tomas(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="trarin_tomas_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _wav(self, nombre, x):
        from trarin import audio
        audio.escribir(self.tmp / nombre, x, FS)
        return self.tmp / nombre

    def test_corta_y_ordena_por_fuerza(self):
        import numpy as np
        from trarin import audio, tomas as T
        niveles = [0.05, 0.055, 0.06, 0.2, 0.21, 0.19, 0.6, 0.65, 0.62]
        x = toma([(0.5 + k * 1.2, n) for k, n in enumerate(niveles)] + [(11.5, 1.6), (12.7, 0.6), (12.85, 0.6)], 14.5)
        ruta = self._wav("cuero_centro_toma1.wav", x)
        p = T.cortar(ruta)
        json.dumps(p)
        self.assertFalse(p["escrito"])
        self.assertEqual([q.name for q in self.tmp.iterdir()], [ruta.name])     # el plan no escribe
        self.assertEqual([g.get("fuerza") for g in p["golpes"][:9]], ["suave"] * 3 + ["medio"] * 3 + ["fuerte"] * 3)
        self.assertEqual(p["golpes"][9]["descartado"], "satura")
        self.assertIn("cola", p["golpes"][10]["descartado"])
        self.assertEqual(p["descartados"], 2)
        for g, n in zip(p["golpes"], niveles):
            self.assertAlmostEqual(g["tono_hz"], 175, delta=2)
            self.assertAlmostEqual(g["pico_db"], 20 * np.log10(n), delta=0.6)
        r = T.cortar(ruta, plan=False)
        d = Path(r["carpeta"])
        self.assertEqual(d, self.tmp / "cuero_centro_toma1_golpes")
        self.assertEqual(sorted(q.name for q in d.glob("*.wav")), sorted(g["archivo"] for g in r["golpes"] if "archivo" in g))
        self.assertTrue((d / "cuero_centro_suave_01.wav").exists())
        g = r["golpes"][6]
        s, i = audio.leer(d / g["archivo"])
        self.assertEqual((i["bits"], i["frecuencia"]), (24, FS))
        a = int((0.5 + 6 * 1.2) * FS)
        self.assertLessEqual(abs(int(np.argmax(np.abs(s[:, 0]) > 0.3)) / FS * 1000 - 3), 6)     # parte pegado al golpe
        self.assertAlmostEqual(np.abs(s).max(), np.abs(x[a:a + 4800]).max(), places=4)          # con su nivel
        self.assertEqual(float(s[-1, 0]), 0.0)
        with self.assertRaises(audio.ErrorAudio):
            T.cortar(ruta, plan=False)                                          # no pisa lo ya cortado

    def test_capas(self):
        from trarin import tomas as T
        self.assertEqual(T.capas_por_fuerza([-10, -10.5, -9.8]), ([0, 0, 0], 1))
        self.assertEqual(T.capas_por_fuerza([-10, -30, -11, -29]), ([1, 0, 1, 0], 2))
        self.assertEqual(T.capas_por_fuerza([-5]), ([0], 1))
        self.assertEqual(len(T.capas_por_fuerza([-(k % 40) for k in range(400)])[0]), 400)

    def test_capas_con_volumen_y_paneo(self):
        import numpy as np
        from trarin import audio, grabacion as G, tomas as T
        a = self._wav("a.wav", toma([(0.2, 0.3)], 2, ruido=0))
        b = self._wav("b.wav", toma([(0.8, 0.3)], 3, ruido=0))
        c = self._wav("c.wav", toma([(0.5, 0.9)], 1, ruido=0))
        xa, xb = audio.leer(a)[0][:, 0], audio.leer(b)[0][:, 0]
        r = T.mezclar_capas([{"archivo": str(a), "db": -6, "paneo": -100}, {"archivo": str(b), "paneo": 50},
                             {"archivo": str(c), "callada": True}], self.tmp / "m.wav")
        json.dumps(r)
        m, i = audio.leer(self.tmp / "m.wav")
        self.assertEqual(m.shape, (3 * FS, 2))
        g = 10 ** (-6 / 20)
        self.assertLess(np.abs(m[:len(xa), 0] - (xa * g + xb[:len(xa)] * 0.5)).max(), 1e-6)
        self.assertLess(np.abs(m[:, 1] - xb).max(), 1e-6)
        # la receta devuelve lo mismo, aunque la carpeta se mueva
        otra = self.tmp.with_name(self.tmp.name + "_movida")
        shutil.copytree(self.tmp, otra)
        try:
            T.mezclar_capas(str(otra / "m.json"), otra / "m2.wav")
            self.assertEqual((otra / "m2.wav").read_bytes(), (self.tmp / "m.wav").read_bytes())
        finally:
            shutil.rmtree(otra, ignore_errors=True)
        fuerte = T.mezclar_capas([{"archivo": str(c)}, {"archivo": str(c)}], self.tmp / "f.wav")
        self.assertTrue(fuerte["avisos"])
        self.assertLess(np.abs(audio.leer(self.tmp / "f.wav")[0]).max(), 0.9)
        for mala in ([], [{"db": 1}], [{"archivo": str(a), "paneo": 200}], [{"archivo": str(a), "volumen": 1}],
                     [{"archivo": str(a), "callada": True}]):
            with self.assertRaises(G.ErrorGrabacion):
                G.leer_capas(mala)
        with self.assertRaises(audio.ErrorAudio):
            T.mezclar_capas([{"archivo": str(a)}], self.tmp / "m.wav")

    def test_loop(self):
        import numpy as np
        from trarin import audio, tomas as T
        # 4/4 a 120: compás de 2 s; un golpe distinto por compás, el del 3 adelantado 4 ms
        x = toma([(0.0, 0.3), (2.0, 0.4), (3.996, 0.5), (6.0, 0.6)], 8, ruido=0, largo=0.5)
        ruta = self._wav("base.wav", x)
        r = T.hacer_loop([{"archivo": str(ruta)}], self.tmp / "l.wav", 2, 3, 3, bpm=120)
        json.dumps(r)
        y, _ = audio.leer(self.tmp / "l.wav")
        self.assertEqual(len(y), 3 * 4 * FS)
        self.assertEqual((r["vuelta_s"], r["bpm"]), (4.0, 120))
        for v in range(3):
            self.assertLess(np.abs(y[v * 4 * FS + 500:v * 4 * FS + 3 * FS, 0] - x[2 * FS + 500:5 * FS]).max(), 1e-6)
        for malo in ({"hasta_compas": 1}, {"hasta_compas": 9}, {"veces": 0}):
            with self.assertRaises(audio.ErrorAudio):
                T.hacer_loop([{"archivo": str(ruta)}], self.tmp / "m.wav",
                             **{"desde_compas": 2, "hasta_compas": 3, "bpm": 120, **malo})

    @staticmethod
    def _libre():
        """Un 3/4 que acelera de 84 a 100, con el «uno» más fuerte."""
        t, pulsos = 0.9, []
        while t < 40:
            pulsos.append(t)
            t += 60 / (84 + 16 * t / 40)
        return pulsos, toma([(t, 0.6 if k % 3 == 0 else 0.25) for k, t in enumerate(pulsos)], 42, largo=0.4)

    @unittest.skipUnless(importlib.util.find_spec("soxr"), "falta soxr")
    def test_sesion_con_el_tempo_de_lo_tocado(self):
        import numpy as np
        from trarin import audio, pulso, sesion_tomas as S
        from trarin.comun import leer_comun
        from trarin.protools import tiempo as TT
        from trarin.revision import revisar
        pulsos, x = self._libre()
        ruta = self._wav("libre.wav", x)
        doble = self._wav("sala.wav", np.stack([x, x * 0.5], 1)[:10 * FS])
        p = pulso.seguir(ruta, compas="3/4")
        self.assertEqual((len(p["pulsos_s"]), p["primero"], p["en_golpe_pct"]), (len(pulsos), 0, 100))
        self.assertLess(np.abs(np.array(p["pulsos_s"]) - pulsos).max(), 0.01)
        r = S.escribir([{"archivo": str(ruta), "nombre": "Cuero", "db": -3, "paneo": -30},
                        {"archivo": str(doble), "callada": True}], self.tmp / "s.ptx", compas="3/4", tempo_de=str(ruta))
        json.dumps(r)
        c = leer_comun(r["salida"])
        self.assertTrue(revisar(r["salida"], c)["ok"])
        self.assertEqual([q["nombre"] for q in c["pistas"]], ["Cuero", "sala"])
        self.assertEqual((c["pistas"][0]["mezcla"]["volumen_db"], c["pistas"][0]["mezcla"]["paneo"]), (-3.0, -0.3))
        self.assertTrue(c["pistas"][1]["mezcla"]["mute"])
        self.assertEqual({q["clips"][0]["muestra"] for q in c["pistas"]}, {round(r["corrido_s"] * FS)})
        self.assertEqual((c["compases"][0]["numerador"], c["compases"][0]["denominador"]), (3, 4))
        m = TT.MapaTempo(c["tempo"])                            # las barras caen en los «unos»
        barras = np.array([m.segundos(k * 3 * TT.TICKS_NEGRA) for k in range(40)]) - r["corrido_s"]
        for uno in pulsos[:-3:3]:
            self.assertLess(np.abs(barras - uno).min(), 0.012)
        self.assertEqual([q.name for q in self.tmp.glob(".*")], [])       # sin temporales
        fijo = S.escribir([{"archivo": str(ruta)}], self.tmp / "f.ptx", bpm=140, compas="6/8")
        self.assertEqual(fijo["tempo"], 70.0)                   # 140 corcheas son 70 negras
        with self.assertRaises(audio.ErrorAudio):
            S.escribir([{"archivo": str(ruta)}], self.tmp / "f.ptx", bpm=100)

    def test_sin_golpes(self):
        from trarin import audio, tomas as T
        with self.assertRaises(audio.ErrorAudio):
            T.cortar(self._wav("silencio.wav", toma([], 3)))

    @unittest.skipUnless(importlib.util.find_spec("soxr"), "falta soxr")
    def test_comparar(self):
        from trarin import tomas as T
        firme = [(0.3 + k * 0.5, 0.4) for k in range(58)]
        t, cae = 0.3, []
        for k in range(56):                                     # desde los 20 s va un 8 % más lento
            cae.append((t, 0.4))
            t += 0.5 if t < 20 else 0.54
        buena = self._wav("buena.wav", toma(firme, 30, largo=0.4))
        lenta = self._wav("lenta.wav", toma(cae, 30, largo=0.4))
        satura = self._wav("satura.wav", toma([(a, 1.5 if k == 8 else 0.4) for k, (a, _) in enumerate(firme)], 30, largo=0.4))
        r = T.comparar([str(lenta), str(satura), str(buena)])
        json.dumps(r)
        self.assertEqual(r["mejor"], "buena.wav")
        por = {x["toma"]: x for x in r["tomas"]}
        self.assertEqual(por["buena.wav"]["razones"], ["sin problemas"])
        self.assertIn("se cae", " ".join(por["lenta.wav"]["razones"]))
        self.assertGreaterEqual(por["lenta.wav"]["pulso"]["mas_se_aparta"]["desde_s"], 18)
        self.assertIn("satura (primera vez a los 4.3 s)", por["satura.wav"]["razones"])
        corrida = self._wav("suelta.wav", toma([(a + (0.03 if k % 2 else -0.03), n) for k, (a, n) in enumerate(firme)], 30, largo=0.4))
        r = T.comparar([str(corrida), str(buena)], bpm=120)
        self.assertEqual(r["mejor"], "buena.wav")
        self.assertIn("metrónomo", " ".join(r["tomas"][1]["razones"]))


if __name__ == "__main__":
    unittest.main()
