"""Conversión de FL Studio a Pro Tools sobre un proyecto .flp armado aquí mismo
(dos canales, un patrón puesto dos veces en la playlist, la segunda cortada, un
marcador, 90 bpm en 3/4): pistas de instrumento con sus clips y notas, tempo,
compás y marcador; la sesión queda limpia en la revisión y no se pisa nada.
Sin dependencias: `python -m unittest discover -s pruebas`."""

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["TRARIN_SIN_CACHE"] = "1"

from trarin.comun import leer_comun                              # noqa: E402
from trarin.convertir import ErrorConversion, a_protools         # noqa: E402
from trarin.flstudio.proyecto import escribir_eventos            # noqa: E402
from trarin.revision import revisar                              # noqa: E402

PULSO = 10000           # ticks de trarin por pulso de un .flp de 96 pulsos por negra


def _nota(pos, canal, largo, tecla):
    return struct.pack("<IHHIHH", pos, 0x4000, canal, largo, tecla, 0) + bytes([120, 0, 64, 0, 64, 100, 128, 128])


def _item(pos, patron, largo, pista, desde=-1, hasta=-1):
    return (struct.pack("<IHHIH", pos, 20480, 20480 + patron, largo, 500 - pista) + bytes(10)
            + struct.pack("<ii", desde, hasta) + bytes(28))


def _texto(s):
    return (s + "\0").encode("utf-16-le")


def proyecto():
    """Bytes de un .flp mínimo, como los guarda FL Studio 21."""
    eventos = [
        (199, b"21.2.2.3914\0"), (156, struct.pack("<I", 90000)), (17, bytes([3])), (18, bytes([4])),
        (64, struct.pack("<H", 0)), (21, bytes([0])), (203, _texto("Bombo")),
        (64, struct.pack("<H", 1)), (21, bytes([2])), (203, _texto("Sinte")),
        (65, struct.pack("<H", 1)),
        (224, _nota(0, 0, 24, 36) + _nota(96, 0, 24, 36) + _nota(192, 0, 24, 36)
              + _nota(0, 1, 96, 60) + _nota(240, 1, 96, 64)),
        (99, struct.pack("<H", 0)),
        (233, _item(0, 1, 288, 1) + _item(288, 1, 96, 1, 192, 288)),      # entero, y cortado al último tiempo
        (148, struct.pack("<I", 288)), (205, _texto("Parte B")),
    ]
    return escribir_eventos({"formato": 0, "canales": 2, "ppq": 96}, eventos)


class Convertir(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="trarin_conv_"))
        self.flp = self.tmp / "tema.flp"
        self.flp.write_bytes(proyecto())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_lee_el_corte_de_un_clip(self):
        clips = {p["nombre"]: p["clips"] for p in leer_comun(str(self.flp))["pistas"]}
        self.assertNotIn("desde_ticks", clips["Bombo"][0])
        self.assertEqual(clips["Bombo"][1]["desde_ticks"], 192 * PULSO)

    def test_a_protools(self):
        salida = self.tmp / "tema.ptx"
        informe = a_protools(self.flp, salida)
        self.assertEqual([(p["nombre"], p["tipo"], p["clips"]) for p in informe["pistas"]],
                         [("Bombo", "instrumento", 2), ("Sinte", "instrumento", 2)])
        c = leer_comun(str(salida))
        self.assertEqual([(p["id"], p["tipo"]) for p in c["pistas"]],
                         [("Bombo", "instrumento"), ("Sinte", "instrumento")])      # sin las pistas de la plantilla
        self.assertEqual([(t["tick"], t["bpm"]) for t in c["tempo"]], [(0, 90.0)])
        self.assertEqual([(x["numerador"], x["denominador"]) for x in c["compases"]], [(3, 4)])
        self.assertEqual([(m["nombre"], m["tick"]) for m in c["marcadores"]], [("Parte B", 288 * PULSO)])
        notas = {p["id"]: sorted((x["tick"] + n["tick"], n["nota"], n["largo_ticks"])
                                 for x in p["clips"] for n in x["notas"]) for p in c["pistas"]}
        self.assertEqual(notas["Bombo"], [(0, 36, 24 * PULSO), (96 * PULSO, 36, 24 * PULSO),
                                          (192 * PULSO, 36, 24 * PULSO), (288 * PULSO, 36, 24 * PULSO)])
        # del clip cortado solo pasa la nota de su tramo, y recortada al final del clip
        self.assertEqual(notas["Sinte"], [(0, 60, 96 * PULSO), (240 * PULSO, 64, 48 * PULSO),
                                          (336 * PULSO, 64, 48 * PULSO)])
        r = revisar(str(salida))
        self.assertTrue(r["ok"], r["errores"])
        self.assertTrue(any("plugins" in a for a in informe["avisos"]))
        self.assertEqual(sorted(x.name for x in self.tmp.iterdir()), ["tema.flp", "tema.ptx"])     # sin temporales

    def test_no_pisa_ni_acepta_otra_cosa(self):
        salida = self.tmp / "tema.ptx"
        salida.write_bytes(b"algo")
        with self.assertRaises(ErrorConversion):
            a_protools(self.flp, salida)
        self.assertEqual(salida.read_bytes(), b"algo")
        with self.assertRaises(ErrorConversion):
            a_protools(RAIZ / "pruebas" / "sesiones" / "trarin_pistas_48k.ptx", self.tmp / "otra.ptx")
        vacio = self.tmp / "vacio.flp"
        vacio.write_bytes(escribir_eventos({"formato": 0, "canales": 1, "ppq": 96}, [(199, b"21.2.2.3914\0")]))
        with self.assertRaises(ErrorConversion):
            a_protools(vacio, self.tmp / "vacio.ptx")
        self.assertFalse((self.tmp / "vacio.ptx").exists())

    def test_repartir_inserts(self):
        from trarin.convertir import repartir_inserts
        from trarin.flstudio import leer
        # tres canales: dos comparten el insert 1 (con nombre) y uno está solo en el 3
        eventos = [(199, b"21.2.2.3914\0")]
        for k, insert in enumerate((1, 1, 3)):
            eventos += [(64, struct.pack("<H", k)), (21, bytes([0])), (203, _texto(f"Canal {k}")), (22, bytes([insert]))]
        eventos += [(65, struct.pack("<H", 1)), (224, _nota(0, 0, 24, 60)), (99, struct.pack("<H", 0)),
                    (233, _item(0, 1, 96, 1))]
        for k in range(127):
            eventos += ([(204, _texto("Tambores"))] if k == 1 else []) + [(236, bytes(4))]
        flp = self.tmp / "tres.flp"
        flp.write_bytes(escribir_eventos({"formato": 0, "canales": 3, "ppq": 96}, eventos))
        antes = flp.read_bytes()
        informe = repartir_inserts(flp, self.tmp / "tres_separado.flp")
        self.assertEqual([(f["canal"], f["antes"], f["insert"], f["movido"]) for f in informe["canales"]],
                         [(0, 1, 2, True), (1, 1, 4, True), (2, 3, 3, False)])      # el 1 tiene nombre: no se usa
        self.assertEqual([c["insert"] for c in leer(str(self.tmp / "tres_separado.flp"))["canales"]], [2, 4, 3])
        self.assertEqual(flp.read_bytes(), antes)
        with self.assertRaises(ErrorConversion):                 # ya existe
            repartir_inserts(flp, self.tmp / "tres_separado.flp")
        with self.assertRaises(ErrorConversion):                 # ya repartido: nada que hacer
            repartir_inserts(self.tmp / "tres_separado.flp", self.tmp / "otra.flp")
        self.assertFalse((self.tmp / "otra.flp").exists())

    def test_audio_exportado_por_insert(self):
        try:
            import numpy as np
            from trarin import audio
        except ImportError:
            self.skipTest("necesita numpy (trarin[audio])")
        # dos canales, cada uno en su insert; FL Studio exportó solo el del insert 2
        eventos = [(199, b"21.2.2.3914\0")]
        for k, insert in enumerate((2, 3)):
            eventos += [(64, struct.pack("<H", k)), (21, bytes([0])), (203, _texto(f"Canal {k}")), (22, bytes([insert]))]
        eventos += [(65, struct.pack("<H", 1)), (224, _nota(0, 0, 24, 60) + _nota(0, 1, 24, 62)),
                    (99, struct.pack("<H", 0)), (233, _item(0, 1, 96, 1))] + [(236, bytes(4))] * 127
        flp = self.tmp / "dos.flp"
        flp.write_bytes(escribir_eventos({"formato": 0, "canales": 2, "ppq": 96}, eventos))
        carpeta = self.tmp / "export"
        carpeta.mkdir()
        audio.escribir(carpeta / "dos_Insert 2.wav", np.zeros((4800, 2)), 48000, 24)
        audio.escribir(carpeta / "dos_Master.wav", np.zeros((4800, 2)), 48000, 24)
        # con la plantilla de trarin (sin archivo de audio modelo) el audio no pasa y se avisa
        informe = a_protools(flp, self.tmp / "sin.ptx", audio_exportado=carpeta)
        self.assertEqual([p["tipo"] for p in informe["pistas"]], ["instrumento", "instrumento"])
        self.assertTrue(any("sin pasar" in a for a in informe["avisos"]))
        # con una plantilla que tiene audio: una pista estéreo con el archivo entero desde el inicio
        con_audio = RAIZ / "pruebas" / "sesiones" / "PRUEBA_crear_grupo_antes.ptx"
        informe = a_protools(flp, self.tmp / "con.ptx", plantilla=con_audio, audio_exportado=carpeta)
        self.assertEqual([(p["nombre"], p["tipo"]) for p in informe["pistas"]],
                         [("Canal 0", "instrumento"), ("Canal 0 audio", "audio"), ("Canal 1", "instrumento")])
        self.assertTrue(any("Canal 1" in a and "insert (3)" in a for a in informe["avisos"]))
        pista = next(p for p in leer_comun(str(self.tmp / "con.ptx"))["pistas"] if p["id"] == "Canal 0 audio")
        fs = leer_comun(str(con_audio))["origen"]["frecuencia_muestreo"]
        self.assertEqual([(c["muestra"], c["largo_muestras"]) for c in pista["clips"]], [(0, 4800 * fs // 48000)])
        with self.assertRaises(ErrorConversion):                 # carpeta sin archivos «…_Insert N.wav»
            a_protools(flp, self.tmp / "otra.ptx", audio_exportado=self.tmp / "trarin_no_existe")

    def test_linea_de_comandos(self):
        entorno = dict(os.environ, PYTHONPATH=str(RAIZ) + os.pathsep + os.environ.get("PYTHONPATH", ""))
        entorno.pop("PYTHONIOENCODING", None)
        orden = [sys.executable, "-m", "trarin", "convertir", str(self.flp), str(self.tmp / "tema.ptx")]
        r = subprocess.run(orden, capture_output=True, env=entorno, cwd=str(self.tmp))
        salida = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
        self.assertIn("escrito", salida)
        self.assertIn("Bombo", salida)
        self.assertIn("aviso", salida)
        self.assertIn("tema.ptx", (self.tmp / "trarin" / "notas.md").read_text(encoding="utf-8"))
        r = subprocess.run(orden, capture_output=True, env=entorno, cwd=str(self.tmp))      # ya existe: no se pisa
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ya existe", r.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
