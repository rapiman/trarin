"""Componer un .mid desde una receta: lo escrito se relee nota por nota, y los
errores de la receta dicen dónde están."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from trarin import componer as C          # noqa: E402
from trarin import midi_smf               # noqa: E402


def _notas(texto, compas="4/4", **mas):
    return C.planear({"bpm": 120, "compas": compas, "pistas": [{"notas": texto, **mas}]})["pistas"][0]["notas"]


def _golpes(golpes, grilla="1/4", **mas):
    return C.planear({"bpm": 120, "pistas": [{"golpes": golpes, "grilla": grilla, **mas}]})["pistas"][0]["notas"]


class Componer(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="trarin_componer_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_escribe_y_se_relee(self):
        receta = {"bpm": 90, "compas": "3/4", "pistas": [
            {"nombre": "Ñolkin", "orden": "A*2 -", "patrones": {"A": "D4:1/2 A4:1/4"}},
            {"nombre": "Bombo", "golpes": {"36": "X.x"}, "grilla": "1/4", "veces": 3}]}
        r = C.escribir(receta, self.tmp / "idea.mid")
        self.assertEqual((r["compases"], r["segundos"]), (3, 6.0))
        self.assertEqual([p["canal"] for p in r["pistas"]], [1, 10])
        m = midi_smf.leer(self.tmp / "idea.mid")
        self.assertEqual((m["formato"], m["compases"]), (1, [(0, 3, 4)]))
        self.assertAlmostEqual(m["tempo"][0][1], 90, places=3)
        self.assertEqual([p["nombre"] for p in m["pistas"]], ["", "Ñolkin", "Bombo"])
        self.assertEqual(m["pistas"][1]["notas"], [(0, 1920, 62, 90, 0), (1920, 960, 69, 90, 0),
                                                   (2880, 1920, 62, 90, 0), (4800, 960, 69, 90, 0)])
        self.assertEqual(len(m["pistas"][2]["notas"]), 6)
        self.assertEqual(json.loads((self.tmp / "idea.json").read_text(encoding="utf-8")), receta)

    def test_no_pisa_y_acepta_su_propia_receta(self):
        ruta = self.tmp / "idea.json"
        ruta.write_text(json.dumps({"bpm": 100, "pistas": [{"notas": "C4:1"}]}), encoding="utf-8")
        C.escribir(str(ruta), self.tmp / "idea.mid")
        with self.assertRaisesRegex(C.ErrorReceta, "ya existe"):
            C.escribir(str(ruta), self.tmp / "idea.mid")

    def test_notas(self):
        self.assertEqual(_notas("C4:1/4. Bb3:1/8! 36:1/2?"), [(0, 1440, 60, 90), (1440, 480, 58, 115), (1920, 1920, 36, 65)])
        self.assertEqual(_notas("[C4 E4]:1/2@70 -:1/4+1/4"), [(0, 1920, 60, 70), (0, 1920, 64, 70)])
        self.assertEqual([x[0] for x in _notas("C4:1/4t D4 E4 F4:1/2")], [0, 640, 1280, 1920])

    def test_golpes(self):
        self.assertEqual(_golpes({"36": "X-.o"}), [(0, 1920, 36, 115), (2880, 960, 36, 65)])
        self.assertEqual([x[0] for x in _golpes({"36": "x...|x...", "42": "..x."}) if x[2] == 42], [1920, 5760])

    def test_seis_octavos(self):
        p = C.planear({"bpm": 180, "compas": "6/8", "pistas": [{"notas": "C4:1/4. C4"}]})
        self.assertEqual((p["negra"], p["total"]), (90, 2880))

    def test_soltura_repetible(self):
        def hacer(semilla):
            return C.planear({"bpm": 120, "semilla": semilla, "soltura": {"ms": 10, "fuerza": 10},
                              "pistas": [{"golpes": {"36": "xxxxxxxxxxxxxxxx"}, "veces": 4}]})["pistas"][0]["notas"]
        self.assertEqual(hacer(1), hacer(1))
        self.assertNotEqual(hacer(1), hacer(2))
        exactas = [i * 240 for i in range(64)]
        self.assertTrue(all(abs(n[0] - t) <= 20 for n, t in zip(hacer(1), exactas)))      # 10 ms a 120 = 19,2 ticks
        self.assertTrue(all(80 <= n[3] <= 100 for n in hacer(1)))

    def _pista(self, patrones, orden, secciones=None, **mas):
        r = {"bpm": 120, "secciones": secciones or {}, "pistas": [{"patrones": patrones, "orden": orden, **mas}]}
        return C.planear(r)["pistas"][0]

    def test_fuerza_por_seccion(self):
        p = self._pista({"A": "C4:1"}, "A@50% A A*4@50>100%", fuerza=100)
        self.assertEqual([n[3] for n in p["notas"]], [50, 100, 50, 62, 75, 88])

    def test_tramos_y_ordenes_dentro(self):
        p = self._pista({"A": "C4:1 | D4:1 | E4:1", "f": "G4:1", "A2": {"orden": "A[1-2] f"}}, "A2 A[3] -")
        self.assertEqual([(n[0] // 3840, n[2]) for n in p["notas"]], [(0, 60), (1, 62), (2, 67), (3, 64)])
        self.assertEqual(p["largo"], 5 * 3840)
        # una nota que pasa del corte se acorta
        self.assertEqual(self._pista({"A": "C4:2"}, "A[1]")["notas"], [(0, 3840, 60, 90)])

    def test_secciones_compartidas(self):
        r = {"bpm": 120, "secciones": {"T": "Dm*2 C", "Forma": "T@50% T"}, "pistas": [
            {"nombre": "Bajo", "orden": "Forma", "patrones": {"Dm": "D2:1", "C": "C2:1"}},
            {"nombre": "Bombo", "orden": "Forma", "patrones": {"g": {"golpes": {"36": "x...|"}, "grilla": "1/4"},
                                                               "T": {"orden": "g*3"}}}]}
        p = C.planear(r)
        self.assertEqual([n[2] for n in p["pistas"][0]["notas"]], [38, 38, 36] * 2)
        self.assertEqual([n[3] for n in p["pistas"][1]["notas"]], [45] * 3 + [90] * 3)
        self.assertEqual((p["pistas"][1]["canal"], p["avisos"]), (10, []))
        r["pistas"][1]["patrones"]["T"]["orden"] = "g*2"
        self.assertTrue(any("la sección T no dura lo mismo" in x for x in C.planear(r)["avisos"]))

    def test_curvas(self):
        p = self._pista({"A": {"notas": "C4:1", "curvas": {"expresion": "20>100:1/2 100:1/2"}}, "B": "D4:1"}, "A B")
        ev = p["controles"]
        self.assertEqual((ev[0], ev[-1]), ((0, 11, 20), (3840, 11, 127)))      # en B vuelve al reposo
        valores = [v for _, _, v in ev]
        self.assertEqual(valores, sorted(valores))
        self.assertIn(100, valores)
        # el corte parte la curva donde corresponde
        p = self._pista({"A": {"notas": "C4:2", "curvas": {"cc74": "0>100:2"}}}, "A[2]")
        self.assertEqual((p["controles"][0], p["controles"][-1][2]), ((0, 74, 50), 100))

    def test_pitch_se_relee(self):
        C.escribir({"bpm": 120, "soltura": {"ms": 20}, "pistas": [
            {"notas": "C4:1", "rango_pitch": 12, "curvas": {"pitch": "-12>12:1/2 0:1/2", "modulacion": "0>64:1"}}]},
            self.tmp / "p.mid")
        x = midi_smf.leer(self.tmp / "p.mid")["pistas"][1]
        self.assertEqual(x["notas"][0][0], 0)
        self.assertIn((0, 6, 12, 0), x["controles"])
        pitch = [e[2] for e in x["controles"] if e[1] == "pitch"]
        self.assertEqual((pitch[0], max(pitch), pitch[-1]), (0, 16383, 8192))

    def test_errores_de_orden_y_curvas(self):
        for patrones, orden, dice in (
                ({"A": "C4:1"}, "A[2]", "A tiene 1"), ({"A": "C4:1"}, "A@70", "no se entiende 'A@70'"),
                ({"A": {"orden": "B"}, "B": {"orden": "A"}}, "A", "se pide a sí mismo"),
                ({"A": {"notas": "C4:1", "curvas": {"brillo": "1:1"}}}, "A", "no se reconoce"),
                ({"A": {"notas": "C4:1", "curvas": {"expresion": "200:1"}}}, "A", "entre 0 y 127"),
                ({"A": {"notas": "C4:1", "curvas": {"pitch": "3:1"}}}, "A", "entre -2 y 2"),
                ({"A": {"notas": "C4:1", "curvas": {"expresion": "20:1/2"}}}, "A", "2 negras"),
                ({"A": "C4:1"}, "A*9999 A*9999", "10000 compases")):
            with self.assertRaisesRegex(C.ErrorReceta, dice, msg=orden):
                self._pista(patrones, orden)

    def test_el_ejemplo_del_modulo_funciona(self):
        texto = C.__doc__[C.__doc__.index("    {"):C.__doc__.index("- bpm cuenta")]
        p = C.planear(json.loads(texto))
        self.assertEqual((p["total"] // p["compas"], p["avisos"]), (13, []))

    def test_errores_dicen_donde(self):
        for texto, dice in (("C4:1/4 D4 | E4:1/2 F4", "compás 1 tiene 2 negras"), ("C4:1/2", "compás 1 tiene 2 negras"),
                            ("H4:1", "no se entiende la nota"), ("C4:1/x", "duración"), ("", "vacío"), ("C12:1", "rango")):
            with self.assertRaisesRegex(C.ErrorReceta, dice, msg=texto):
                _notas(texto)
        for receta, dice in (({"pistas": []}, "falta 'bpm'"), ({"bpm": 90, "tempo": 1, "pistas": []}, "'tempo'"),
                             ({"bpm": 90, "compas": "3/5", "pistas": []}, "compás"),
                             ({"bpm": 90, "pistas": [{"patrones": {"A": "C4:1"}, "orden": "A B"}]}, "'B'")):
            with self.assertRaisesRegex(C.ErrorReceta, dice):
                C.planear(receta)


if __name__ == "__main__":
    unittest.main()
