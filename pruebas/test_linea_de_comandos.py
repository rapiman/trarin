"""Pruebas de la línea de comandos (`python -m trarin …`) sobre copias de las
sesiones de prueba: la ayuda, leer y revisar, y que escribir una sesión haga lo
mismo que el servidor MCP (archivo nuevo, revisión y una línea en las notas).
Sin dependencias: `python -m unittest discover -s pruebas`."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SESIONES = RAIZ / "pruebas" / "sesiones"


class LineaDeComandos(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="trarin_cli_"))
        self.sesion = self.tmp / "sesion.ptx"
        shutil.copy(SESIONES / "trarin_pistas_48k.ptx", self.sesion)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def trarin(self, *args):
        entorno = dict(os.environ, PYTHONPATH=str(RAIZ) + os.pathsep + os.environ.get("PYTHONPATH", ""),
                       TRARIN_SIN_CACHE="1")
        entorno.pop("PYTHONIOENCODING", None)          # como una consola cualquiera
        r = subprocess.run([sys.executable, "-m", "trarin", *map(str, args)], capture_output=True, env=entorno,
                           cwd=str(self.tmp))
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")

    def test_ayuda(self):
        codigo, salida, _ = self.trarin("--help")
        self.assertEqual(codigo, 0)
        for orden in ("leer", "revisar", "show", "consolidar", "instalar", "mcp"):
            self.assertIn(orden, salida)

    def test_leer_y_revisar(self):
        codigo, salida, err = self.trarin("leer", self.sesion, "--resumen")
        self.assertEqual(codigo, 0, err)
        self.assertIn("sesion.ptx", salida)
        destino = self.tmp / "sesion.json"
        codigo, _, err = self.trarin("leer", self.sesion, "--comun", "-o", destino)
        self.assertEqual(codigo, 0, err)
        self.assertEqual(json.loads(destino.read_text(encoding="utf-8"))["formato"], "trarin/1")
        codigo, salida, err = self.trarin("revisar", self.sesion, "--json")
        self.assertEqual(codigo, 0, err)
        self.assertIn('"errores"', salida)

    def test_escribir_revisa_y_anota_como_el_servidor(self):
        reglas = self.tmp / "grupos.json"
        reglas.write_text(json.dumps({"grupos": [{"nombre": "Todo el audio", "patron": ".", "tipo": "ambos"}]}),
                          encoding="utf-8")
        for nombre, args in (("midi.ptx", ("midi", self.sesion)), ("grupos.ptx", ("grupos", self.sesion, reglas))):
            nueva = self.tmp / nombre
            codigo, salida, err = self.trarin(*args, "-o", nueva)
            self.assertEqual(codigo, 0, err)
            self.assertTrue(nueva.exists(), nombre)
            self.assertIn(f"escrito {nueva}", salida)
            self.assertNotIn("no se pudo verificar", salida)
            self.assertIn(nombre, (self.tmp / "trarin" / "notas.md").read_text(encoding="utf-8"))
            antes = nueva.read_bytes()
            codigo, _, err = self.trarin(*args, "-o", nueva)         # la salida ya existe: no se pisa
            self.assertNotEqual(codigo, 0)
            self.assertIn("ya existe", err)
            self.assertEqual(nueva.read_bytes(), antes)
        self.assertEqual(self.sesion.read_bytes(), (SESIONES / "trarin_pistas_48k.ptx").read_bytes())   # el origen, intacto


if __name__ == "__main__":
    unittest.main()
