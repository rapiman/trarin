"""Pruebas de la grabación (trarin/grabacion.py) con una interfaz de audio
simulada: no abren ningún micrófono ni necesitan sounddevice. Se saltan sin numpy."""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

FS = 48000


class Interfaz:
    """Hace de sounddevice: 4 entradas y 4 salidas. 'senal' (muestras, 4) es lo
    que entra; con eco=N, por la entrada 1 vuelve lo que sale por la 1, N muestras después."""
    default = SimpleNamespace(hostapi=0)

    def __init__(self, senal=None, eco=None, informa=None):
        self.senal, self.eco, self.salio = senal, eco, []
        self.informa = eco if informa is None else informa

    def query_hostapis(self):
        return [{"name": "Simulado", "default_input_device": 0, "default_output_device": 0}]

    def query_devices(self):
        return [{"name": "Mesa de prueba", "hostapi": 0, "max_input_channels": 4, "max_output_channels": 4,
                 "default_samplerate": 48000.0}]

    def InputStream(self, **k):
        return self._flujo(k["callback"], False)

    def Stream(self, **k):
        return self._flujo(k["callback"], True)

    def _flujo(self, callback, doble):
        import numpy as np
        mesa = self
        n = 480

        class Flujo:
            latency = (0.0, 0.0)

            def __enter__(self):
                self.seguir = True
                self.hilo = threading.Thread(target=self.correr, daemon=True)
                self.hilo.start()

            def __exit__(self, *_):
                self.seguir = False
                self.hilo.join()

            def correr(self):
                t = SimpleNamespace(inputBufferAdcTime=1.0, outputBufferDacTime=1.0 + (mesa.informa or 0) / FS)
                salio = np.zeros(mesa.eco or 0)
                k = 0
                while self.seguir and k * n < 60 * FS:
                    ent = np.zeros((n, 4))
                    if mesa.senal is not None:
                        s = mesa.senal[k * n:(k + 1) * n]
                        ent[:len(s)] = s
                    if doble:
                        sal = np.zeros((n, 4), dtype=np.float32)
                        # el eco es más largo que un bloque: lo que vuelve ya había salido
                        if mesa.eco:
                            ent[:, 0] += salio[k * n:(k + 1) * n]
                        callback((ent * (2 ** 31 - 1)).astype(np.int32), sal, n, t, None)
                        salio = np.concatenate([salio, sal[:, 0]])
                        mesa.salio.append(sal)
                    else:
                        callback((ent * (2 ** 31 - 1)).astype(np.int32), n, t, None)
                    k += 1
        return Flujo()


def golpe(nivel, hz=175.0, largo=0.4):
    import numpy as np
    t = np.arange(int(largo * FS)) / FS
    return nivel * np.sin(2 * np.pi * hz * t + 1.5) * np.exp(-t / 0.08)


@unittest.skipUnless(importlib.util.find_spec("numpy"), "falta numpy")
class Grabacion(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="trarin_tomas_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _senal(self):
        import numpy as np
        s = np.zeros((4 * FS, 4))
        for en, nivel in ((0.5, 0.3), (1.25, 0.1), (2.0, 0.5)):
            g = golpe(nivel)
            s[int(en * FS):int(en * FS) + len(g), 1] += g
        s[FS:FS + 200, 2] = 1.0                                   # la entrada 3 satura en 1 s
        return s

    def test_graba_mide_y_no_pisa(self):
        import numpy as np
        from trarin import audio, grabacion as G
        s = self._senal()
        lineas = []
        for bits in (16, 24, 32):
            rutas = G.rutas_toma(self.tmp, "kultrun centro", [2, 3], ["cuero", "sala"])
            r = G.grabar(rutas, [2, 3], ["cuero", "sala"], bits=bits, maximo_s=3, espera_s=0,
                         registro=lineas.append, sd=Interfaz(s))
            json.dumps(r)                                         # el resultado viaja como JSON
            x, i = audio.leer(rutas[0])
            self.assertEqual((i["frecuencia"], i["bits"], i["canales"], i["muestras"]), (FS, bits, 1, 3 * FS))
            self.assertLess(np.abs(x[:, 0] - s[:3 * FS, 1]).max(), 2 / 2 ** (bits - 1) + 1e-6)
            cuero, sala = r["pistas"]
            self.assertEqual(cuero["golpes"], 3)
            for (t, _), real in zip(cuero["golpes_s_y_pico_db"], (0.5, 1.25, 2.0)):
                self.assertAlmostEqual(t, real, delta=0.006)
            self.assertEqual(cuero["muestras_saturadas"], 0)
            self.assertEqual(cuero["consejo"], "nivel bien")
            self.assertEqual(sala["muestras_saturadas"], 200)
            self.assertAlmostEqual(sala["satura_en_s"][0], 1.0, delta=0.01)
            self.assertIn("satura", sala["consejo"])
        self.assertTrue(any("¡SATURA!" in x for x in lineas))
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()),
                         sorted(f"kultrun_centro_toma{n}_{q}.wav" for n in (1, 2, 3) for q in ("cuero", "sala")))
        antes = rutas[0].read_bytes()
        with self.assertRaises(FileExistsError):
            G.grabar(rutas, [2, 3], maximo_s=1, espera_s=0, registro=lineas.append, sd=Interfaz(s))
        self.assertEqual(rutas[0].read_bytes(), antes)

    def test_metronomo_y_partida(self):
        """El archivo parte en el primer tiempo después de la cuenta, corregida la latencia."""
        import numpy as np
        from trarin import audio, grabacion as G
        for bpm, compas, tiempos in ((120, "4/4", 4), (171.3, "3/4", 3)):
            rutas = G.rutas_toma(self.tmp, "clic", [1])
            mesa = Interfaz(eco=960)
            r = G.grabar(rutas, [1], maximo_s=4, espera_s=0, registro=lambda *_: None, sd=mesa,
                         metronomo={"bpm": bpm, "compas": compas, "cuenta": 1, "volumen_db": -6}, salidas=[1, 2])
            x, _ = audio.leer(rutas[0])
            m = G.Metronomo(FS, bpm, compas, -6)
            esperado = m.bloque(0, 4 * FS)
            cuenta = m.muestras(1)
            self.assertLess(abs(cuenta - tiempos * 60 / bpm * FS), 1)
            # a lo más una muestra de diferencia por el redondeo de cada tiempo
            corr = [float(np.dot(np.roll(esperado, k), x[:, 0])) for k in range(-3, 4)]
            self.assertLessEqual(abs(int(np.argmax(corr)) - 3), 1)
            self.assertLessEqual(abs(r["pistas"][0]["contra_metronomo"]["desfase_ms"]), 5)
            sal = np.concatenate(mesa.salio)
            self.assertTrue(np.abs(sal[:, 1]).max() > 0.2 and np.abs(sal[:, 2:]).max() == 0)

    def test_solo_cuenta(self):
        import numpy as np
        from trarin import grabacion as G
        mesa = Interfaz()
        G.grabar(G.rutas_toma(self.tmp, "x", [1]), [1], maximo_s=2, espera_s=0, registro=lambda *_: None, sd=mesa,
                 metronomo={"bpm": 120, "solo_cuenta": True})
        sal = np.concatenate(mesa.salio)[:, 0]
        self.assertGreater(np.abs(sal[:2 * FS]).max(), 0)
        self.assertEqual(np.abs(sal[2 * FS:]).max(), 0)

    def test_referencia(self):
        """La toma queda alineada con la referencia, con y sin cuenta previa, y se avisa si se acaba."""
        import numpy as np
        from trarin import audio, grabacion as G
        base = np.zeros((2 * FS, 2))
        for en in (0.0, 0.7, 1.3):
            g = golpe(0.8, largo=0.3)
            base[int(en * FS):int(en * FS) + len(g), 0] += g
        base[:, 1] = -base[:, 0] / 2
        wav = self.tmp / "base.wav"
        audio.escribir(wav, base, FS)
        for met in (None, {"bpm": 120, "solo_cuenta": True}):
            rutas = G.rutas_toma(self.tmp, "sobre_base", [1])
            mesa = Interfaz(eco=960)
            r = G.grabar(rutas, [1], maximo_s=3, espera_s=0, registro=lambda *_: None, sd=mesa, metronomo=met,
                         referencia={"archivo": str(wav), "volumen_db": -6, "desde_s": 0.5})
            json.dumps(r)
            x, _ = audio.leer(rutas[0])
            igual = base[FS // 2:, 0] * 10 ** (-6 / 20)
            self.assertLess(np.abs(x[:len(igual), 0] - igual).max(), 1e-5)
            self.assertEqual(np.abs(x[len(igual) + 1:, 0]).max(), 0)
            sal = np.concatenate(mesa.salio)
            inicio = 2 * FS if met else 0
            self.assertLess(np.abs(sal[inicio:inicio + len(igual), 1] + igual / 2).max(), 1e-5)
            self.assertAlmostEqual(r["referencia"]["segundos"], 1.5)
            self.assertTrue(any("referencia terminó" in a for a in r["avisos"]))
        nota = self.tmp / "nota.wav"
        nota.write_text("no es audio")
        for mala in ({"archivo": str(nota)}, {"archivo": str(wav), "desde_s": 9}):
            with self.assertRaises(audio.ErrorAudio):
                G.grabar([self.tmp / "e.wav"], [1], espera_s=0, registro=lambda *_: None, sd=Interfaz(), referencia=mala)

    def test_ajuste(self):
        """Una latencia que el sistema no informa se corrige con el ajuste."""
        import numpy as np
        from trarin import audio, grabacion as G
        g = np.zeros(FS)
        g[:len(golpe(0.8))] = golpe(0.8)
        wav = self.tmp / "g.wav"
        audio.escribir(wav, g, FS)
        rutas = G.rutas_toma(self.tmp, "a", [1])
        G.grabar(rutas, [1], maximo_s=1, espera_s=0, registro=lambda *_: None, sd=Interfaz(eco=960, informa=480),
                 referencia={"archivo": str(wav), "volumen_db": 0}, ajuste_ms=10)
        self.assertLess(np.abs(audio.leer(rutas[0])[0][:, 0] - g).max(), 1e-5)

    def test_asio_solo_si_la_interfaz_lo_tiene(self):
        from trarin import grabacion as G

        class Varios:
            default = SimpleNamespace(hostapi=0)

            def query_hostapis(self):
                return [{"name": "MME"}, {"name": "ASIO"}, {"name": "Windows WASAPI"}]

            def query_devices(self):
                return [{"name": n, "hostapi": h, "max_input_channels": 2, "max_output_channels": 2}
                        for n, h in (("Mesa", 0), ("Mesa ASIO", 1), ("In 1-2 (Mesa)", 2), ("Otra", 2))]
        for argumentos, api in ((("mesa",), 1), (("mesa", "Mesa"), 1), (("mesa", "otra"), 2), (("otra",), 2), ((), 2)):
            self.assertEqual(G._sistema(Varios(), *argumentos), api, argumentos)

    def test_parar(self):
        from trarin import audio, grabacion as G
        rutas = G.rutas_toma(self.tmp, "larga", [1])
        lineas = []
        G.grabar(rutas, [1], maximo_s=50, espera_s=0, registro=lineas.append, sd=Interfaz(),
                 parar=lambda: len(lineas) >= 3)
        self.assertLess(audio.info(rutas[0])["muestras"], 50 * FS)
        self.assertGreaterEqual(audio.info(rutas[0])["muestras"], 2 * FS)
        otra = G.rutas_toma(self.tmp, "nada", [1])
        r = G.grabar(otra, [1], espera_s=0, registro=lineas.append, sd=Interfaz(), parar=lambda: True)
        self.assertEqual(r["pistas"], [])
        self.assertFalse(otra[0].exists())

    def test_errores_claros(self):
        from trarin import grabacion as G
        r = [self.tmp / "e.wav"]
        for cambios in ({"entradas": [9]}, {"interfaz": "no está"}, {"bits": 20}, {"maximo_s": 0},
                        {"metronomo": {"bpm": 5}}, {"metronomo": {"bpm": 100, "compas": "4x4"}},
                        {"metronomo": {"bpm": 100}, "salidas": [7]}):
            k = {"entradas": [1], "espera_s": 0, "registro": lambda *_: None, "sd": Interfaz(), **cambios}
            with self.assertRaises(G.ErrorGrabacion, msg=str(cambios)):
                G.grabar(r, **k)
        for mal in ([], [0], [1, 1]):
            with self.assertRaises(G.ErrorGrabacion):
                G.rutas_toma(self.tmp, "x", mal)
        self.assertEqual(G.rutas_toma(self.tmp, "../afuera", [1])[0].parent, self.tmp)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_carpeta(self):
        from trarin import grabacion as G
        antes = os.environ.pop("TRARIN_TOMAS", None)
        try:
            self.assertEqual(G.carpeta_tomas(), Path.home() / ".trarin" / "tomas")
            os.environ["TRARIN_TOMAS"] = str(self.tmp / "g")
            self.assertEqual(G.carpeta_tomas(), self.tmp / "g")
            self.assertEqual(G.carpeta_tomas("", str(self.tmp / "tema.ptx")), self.tmp / "trarin" / "tomas")
            self.assertEqual(G.carpeta_tomas("", str(self.tmp)), self.tmp / "trarin" / "tomas")
            self.assertEqual(G.carpeta_tomas(str(self.tmp), "x.ptx"), self.tmp)
        finally:
            os.environ.pop("TRARIN_TOMAS", None)
            if antes is not None:
                os.environ["TRARIN_TOMAS"] = antes


if __name__ == "__main__":
    unittest.main()
