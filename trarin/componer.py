"""Compone un archivo MIDI (.mid) desde una receta escrita en texto simple.

Receta (dict o archivo .json):

    {"bpm": 90, "compas": "3/4",
     "soltura": {"ms": 6, "fuerza": 8}, "semilla": 1,
     "secciones": {"Tema": "Dm Dm C Dm", "Forma": "Tema@50>100% Tema*2 Dm@60%"},
     "pistas": [
       {"nombre": "Kultrun", "orden": "Forma",
        "patrones": {"a": {"grilla": "1/8", "golpes": {"36": "X.x.x."}},
                     "b": {"grilla": "1/8", "golpes": {"36": "X.xxxx", "38": "....o."}},
                     "Tema": {"orden": "a*3 b"}, "Dm": {"orden": "a"}}},
       {"nombre": "Bajo", "orden": "Forma",
        "patrones": {"Dm": "D2:1/4. A2:1/8 D2:1/4", "C": "C2:1/4. G2:1/8 C2:1/4"}},
       {"nombre": "Cuerdas", "veces": 13, "notas": "[D3 A3]:1/2.",
        "curvas": {"expresion": "40>110:1/4. 110>40:1/4."}}]}

- bpm cuenta los tiempos que dice el compás, como el metrónomo de `grabar`: en
  6/8 son corcheas.
- Cada pista lleva 'notas' o 'golpes' (con 'veces' para repetir), o bien
  'patrones' con nombre y 'orden'. Un patrón es un texto de notas, un objeto con
  'notas' o 'golpes' (y 'curvas'), o {"orden": "..."} para juntar otros.
- orden: "A*3 B -*2" es tres veces A, una B y dos compases de silencio. A[1-6]
  toma solo esos compases. A@70% baja la fuerza de las notas y A*4@50>100% la
  lleva de una a otra a lo largo de las cuatro vueltas.
- secciones: órdenes que comparten las pistas. Cada nombre se busca primero en los
  patrones de la pista y después en las secciones, así que una misma forma o
  sucesión de acordes se escribe una vez y cada pista la toca a su manera.
- curvas: controles que se mueven en el tiempo: 'expresion', 'modulacion',
  'pedal', 'pitch' (en semitonos) o cualquier 'cc74'. 20>110:1/2 va de un valor a
  otro, 80:1/4 lo fija y -:1/4 no lo toca; se repiten hasta llenar el patrón. En
  los patrones sin esa curva el control vuelve a su reposo. 'rango_pitch' de la
  pista (por omisión 2) tiene que ser el mismo del instrumento.
- notas: fichas separadas por espacios, nota:duración. La nota es C4 (= 60),
  F#3, Bb2 o el número MIDI; [C4 E4 G4] es un acorde y - un silencio. La duración
  es fracción de redonda: 1/4, 1/8. (con puntillo), 1/8t (tresillo),
  1/2+1/8 (ligadura); sin ella se repite la anterior (la primera, 1/4). Al
  final, ! acentúa, ? suaviza y @90 fija la fuerza.
- golpes: {nota: pasos}, un carácter por paso de la 'grilla' (por omisión 1/16):
  X fuerte, x normal, o suave, - sigue sonando, . silencio. Una línea más corta
  se repite hasta completar la más larga.
- | marca el fin de un compás y se comprueba; cada patrón llena compases enteros.
- soltura (general o por pista): cuánto se mueven al azar el momento (ms) y la
  fuerza de cada nota; la misma semilla da siempre el mismo resultado. En una
  pista con curva de pitch el momento no se mueve, para que calce con la curva.
- Por pista, además: 'canal' (1 a 16; por omisión, 10 para golpes y uno distinto
  para cada una de las demás) y 'fuerza' (de una nota normal, por omisión 90).
- 'instrumento' ("flauta", "cuerdas", "contrabajo"… o su número General MIDI de 0
  a 127), 'db' y 'paneo' (-100 a 100) son solo para oírla (ver sonidos.py): no van
  en el .mid, para que no molesten en el DAW.
"""

import json
import random
import re
from fractions import Fraction
from pathlib import Path

from . import midi_smf, sonidos
from .archivos import escribir_bytes

REDONDA = 4 * midi_smf.PPQ
_SEMITONOS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_NOMBRES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
ACENTO = 25                    # cuánto suma ! o X, y cuánto resta ? u o
MAXIMO_NOTAS = 100_000
MAXIMO_COMPASES = 10_000
PASO_CURVA = REDONDA // 128
CONTROLES = {"expresion": 11, "modulacion": 1, "pedal": 64, "pitch": "pitch"}
REPOSO = {11: 127.0, 1: 0.0, 64: 0.0, "pitch": 0.0}
_NOMBRE_CONTROL = {v: k for k, v in CONTROLES.items()}
_NOMBRE = r"([^\s*@%>\[\]]+)"


class ErrorReceta(ValueError):
    pass


def _claves(d, permitidas, donde):
    if not isinstance(d, dict):
        raise ErrorReceta(f"{donde}: se esperaba un objeto con {', '.join(permitidas)}")
    sobran = [k for k in d if k not in permitidas]
    if sobran:
        raise ErrorReceta(f"{donde}: no se reconoce {', '.join(map(repr, sobran))} (sirven {', '.join(permitidas)})")


def _numero(v, minimo, maximo, donde, entero=True):
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and minimo <= v <= maximo
    if not ok or (entero and v != int(v)):
        raise ErrorReceta(f"{donde}: {v!r} debe ser un número {'entero ' if entero else ''}entre {minimo} y {maximo}")
    return int(v) if entero else float(v)


def nombre_nota(n):
    return f"{_NOMBRES[n % 12]}{n // 12 - 1}"


def _nota(texto, donde):
    t = str(texto).strip()
    m = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d+)", t)
    if m:
        n = _SEMITONOS[m[1].upper()] + {"#": 1, "b": -1, "": 0}[m[2]] + 12 * (int(m[3]) + 1)
    elif re.fullmatch(r"\d+", t):
        n = int(t)
    else:
        raise ErrorReceta(f"{donde}: no se entiende la nota {t!r} (ejemplos: C4, F#3, Bb2, 36)")
    if not 0 <= n <= 127:
        raise ErrorReceta(f"{donde}: la nota {t} queda fuera del rango MIDI")
    return n


def _duracion(texto, donde):
    """Ticks de "1/8", "1/8.", "1/8t" o una suma con +."""
    total = Fraction(0)
    for parte in texto.split("+"):
        m = re.fullmatch(r"(\d+)(?:/(\d+))?([.t]?)", parte.strip())
        if not m or int(m[1]) == 0 or int(m[2] or 1) == 0:
            raise ErrorReceta(f"{donde}: no se entiende la duración {texto!r} (ejemplos: 1/4, 1/8., 1/8t, 1/2+1/8)")
        total += Fraction(int(m[1]), int(m[2] or 1)) * {"": 1, ".": Fraction(3, 2), "t": Fraction(2, 3)}[m[3]]
    ticks = total * REDONDA
    if ticks.denominator != 1:
        raise ErrorReceta(f"{donde}: la duración {texto!r} es demasiado fina")
    return int(ticks)


def _en_negras(ticks):
    return f"{ticks / midi_smf.PPQ:g}"


def _revisar_barra(tick, compas, donde):
    if tick % compas:
        raise ErrorReceta(f"{donde}: el compás {tick // compas + 1} tiene {_en_negras(tick % compas)} negras "
                          f"y debe tener {_en_negras(compas)}")


def _leer_notas(texto, compas, fuerza, donde):
    if not isinstance(texto, str):
        raise ErrorReceta(f"{donde}: 'notas' es un texto")
    tick, dura, out = 0, midi_smf.PPQ, []
    for ficha in re.findall(r"\[[^\]]*\][^\s|]*|\||[^\s|]+", texto):
        if ficha == "|":
            _revisar_barra(tick, compas, donde)
            continue
        m = re.fullmatch(r"(\[[^\]]*\]|[^:!?@\[\]]+)(?::([^!?@]+))?(!|\?|@\d+)?", ficha)
        if not m:
            raise ErrorReceta(f"{donde}: no se entiende {ficha!r}")
        if m[2]:
            dura = _duracion(m[2], donde)
        if m[1] != "-":
            alturas = m[1][1:-1].split() if m[1][0] == "[" else [m[1]]
            if not alturas:
                raise ErrorReceta(f"{donde}: acorde vacío")
            f = {"!": fuerza + ACENTO, "?": fuerza - ACENTO, None: fuerza}.get(m[3])
            if f is None:
                f = _numero(int(m[3][1:]), 1, 127, f"{donde}, fuerza de {ficha}")
            out += [(tick, dura, _nota(a, donde), f) for a in alturas]
        tick += dura
    _revisar_barra(tick, compas, donde)
    return out, tick


def _leer_golpes(golpes, grilla, compas, fuerza, donde):
    if not isinstance(golpes, dict) or not golpes:
        raise ErrorReceta(f"{donde}: 'golpes' es un objeto {{nota: pasos}}")
    paso = _duracion(str(grilla), f"{donde}, grilla")
    lineas = []
    for clave, texto in golpes.items():
        d = f"{donde}, golpes {clave}"
        nota, tick, notas = _nota(clave, d), 0, []
        for c in str(texto):
            if c.isspace():
                continue
            if c == "|":
                _revisar_barra(tick, compas, d)
                continue
            if c in "Xxo":
                notas.append([tick, paso, nota, fuerza + {"X": ACENTO, "x": 0, "o": -ACENTO}[c]])
            elif c == "-":
                if not notas or notas[-1][0] + notas[-1][1] != tick:
                    raise ErrorReceta(f"{d}: un - tiene que seguir a un golpe")
                notas[-1][1] += paso
            elif c != ".":
                raise ErrorReceta(f"{d}: no se entiende {c!r} (sirven X x o - . |)")
            tick += paso
        _revisar_barra(tick, compas, d)
        if not tick:
            raise ErrorReceta(f"{d}: está vacío")
        lineas.append((clave, notas, tick))
    largo = max(x[2] for x in lineas)
    out = []
    for clave, notas, mide in lineas:
        if largo % mide:
            raise ErrorReceta(f"{donde}, golpes {clave}: sus {mide // compas} compases no caben justo en los "
                              f"{largo // compas} de la línea más larga")
        out += [(t + v * mide, d, n, f) for v in range(largo // mide) for t, d, n, f in notas]
    return out, largo


def _leer_curvas(curvas, compas, largo, rango, donde):
    """{control: [(tick, dura, desde, hasta)]}; control es el número de CC o 'pitch'."""
    if not isinstance(curvas, dict):
        raise ErrorReceta(f"{donde}: 'curvas' es un objeto {{control: valores}}")
    out = {}
    for clave, texto in curvas.items():
        d = f"{donde}, curva {clave}"
        m = re.fullmatch(r"cc(\d{1,3})", clave)
        if clave in CONTROLES:
            control = CONTROLES[clave]
        elif m and int(m[1]) < 120:
            control = int(m[1])
        else:
            raise ErrorReceta(f"{d}: no se reconoce (sirven {', '.join(CONTROLES)} y cc0 a cc119)")
        if control in out:
            raise ErrorReceta(f"{d}: ese control ya tiene una curva")
        minimo, maximo = (-rango, rango) if control == "pitch" else (0, 127)
        tick, dura, tramos = 0, midi_smf.PPQ, []
        for ficha in str(texto).replace("|", " | ").split():
            if ficha == "|":
                _revisar_barra(tick, compas, d)
                continue
            m = re.fullmatch(r"(?:(-)|(-?\d+(?:\.\d+)?)(?:>(-?\d+(?:\.\d+)?))?)(?::(\S+))?", ficha)
            if not m:
                raise ErrorReceta(f"{d}: no se entiende {ficha!r} (ejemplos: 80:1/4, 20>110:1/2, -:1/4)")
            if m[4]:
                dura = _duracion(m[4], d)
            if not m[1]:
                v0, v1 = float(m[2]), float(m[3] or m[2])
                for v in (v0, v1):
                    _numero(v, minimo, maximo, d, False)
                tramos.append((tick, dura, v0, v1))
            tick += dura
        _revisar_barra(tick, compas, d)
        if not tick or largo % tick:
            raise ErrorReceta(f"{d}: sus {tick // compas} compases no caben justo en los {largo // compas} del patrón")
        out[control] = [(t + v * tick, *resto) for v in range(largo // tick) for t, *resto in tramos]
    return out


def _leer_patron(p, compas, fuerza, rango, donde):
    """(notas, curvas, largo)."""
    if isinstance(p, str):
        p = {"notas": p}
    _claves(p, ("notas", "golpes", "grilla", "curvas"), donde)
    if ("notas" in p) == ("golpes" in p):
        raise ErrorReceta(f"{donde}: lleva 'notas' o 'golpes', uno de los dos")
    if "golpes" in p:
        notas, largo = _leer_golpes(p["golpes"], p.get("grilla", "1/16"), compas, fuerza, donde)
    else:
        if "grilla" in p:
            raise ErrorReceta(f"{donde}: 'grilla' es solo para 'golpes'")
        notas, largo = _leer_notas(p["notas"], compas, fuerza, donde)
    if not largo:
        raise ErrorReceta(f"{donde}: está vacío")
    return notas, _leer_curvas(p.get("curvas", {}), compas, largo, rango, donde), largo


def _con_reposo(parte, controles):
    """Un patrón que no mueve un control que la pista usa en otro lado lo deja en su
    reposo: si no, quedaría pegado en el último valor del patrón anterior."""
    notas, curvas, largo = parte
    faltan = {c: [(0, largo, REPOSO[c], REPOSO[c])] for c in controles if c in REPOSO and c not in curvas}
    return notas, {**curvas, **faltan}, largo


def _cortar(parte, desde, hasta):
    """Lo que hay entre dos ticks; lo que pasa del final se acorta."""
    notas, curvas, _ = parte
    out = {}
    for c, tramos in curvas.items():
        out[c] = []
        for t, d, v0, v1 in tramos:
            a, b = max(t, desde), min(t + d, hasta)
            if a < b:
                out[c].append((a - desde, b - a, v0 + (v1 - v0) * (a - t) / d, v0 + (v1 - v0) * (b - t) / d))
    return ([(t - desde, min(d, hasta - t), n, f) for t, d, n, f in notas if desde <= t < hasta], out, hasta - desde)


def _leer_orden(orden, buscar, silencio, compas, donde):
    """Junta los patrones en el orden pedido: "A*3 B[1-6]@80% -*2 C*4@50>100%"."""
    notas, curvas, tick = [], {}, 0
    for x in str(orden).split():
        m = re.fullmatch(_NOMBRE + r"(?:\[(\d{1,4})(?:-(\d{1,4}))?\])?(?:\*([1-9]\d{0,3}))?(?:@(\d{1,3})(?:>(\d{1,3}))?%)?", x)
        if not m:
            raise ErrorReceta(f"{donde}: no se entiende {x!r} en 'orden' (ejemplos: A*4, A[1-6], A@70%, A*4@50>100%)")
        parte = silencio if m[1] == "-" else buscar(m[1])
        if m[2]:
            a, b, hay = int(m[2]), int(m[3] or m[2]), parte[2] // compas
            if not 1 <= a <= b <= hay:
                raise ErrorReceta(f"{donde}: {x!r} pide los compases {a} a {b} y {m[1]} tiene {hay}")
            parte = _cortar(parte, (a - 1) * compas, b * compas)
        veces, p = int(m[4] or 1), int(m[5] or 100)
        q, largo = int(m[6] or p), parte[2]
        if len(notas) + veces * len(parte[0]) > MAXIMO_NOTAS or (tick + veces * largo) // compas > MAXIMO_COMPASES:
            raise ErrorReceta(f"{donde}: pasa de {MAXIMO_NOTAS} notas o de {MAXIMO_COMPASES} compases")
        for v in range(veces):
            notas += [(tick + v * largo + t, d, n, f * (p + (q - p) * (v * largo + t) / (veces * largo)) / 100)
                      for t, d, n, f in parte[0]]
            for c, tramos in parte[1].items():
                curvas.setdefault(c, []).extend((tick + v * largo + t, *resto) for t, *resto in tramos)
        tick += veces * largo
    if not tick:
        raise ErrorReceta(f"{donde}: 'orden' está vacío")
    return notas, curvas, tick


def _leer_pista(p, nombre, compas, fuerza, rango, secciones, largos):
    """(notas, curvas, largo, si es solo percusión) de una pista."""
    if "patrones" not in p:
        if "orden" in p:
            raise ErrorReceta(f"{nombre}: 'orden' necesita 'patrones'")
        suelto = {k: p[k] for k in ("notas", "golpes", "grilla", "curvas") if k in p}
        parte = _leer_patron(suelto, compas, fuerza, rango, nombre)
        veces = _numero(p.get("veces", 1), 1, 9999, f"{nombre}, veces")
        return (*_leer_orden(f"x*{veces}", lambda _: parte, None, compas, nombre), "golpes" in p)

    if any(k in p for k in ("notas", "golpes", "grilla", "curvas", "veces")) or "orden" not in p:
        raise ErrorReceta(f"{nombre}: con 'patrones' va 'orden', y las notas y curvas dentro de cada patrón")
    if not isinstance(p["patrones"], dict):
        raise ErrorReceta(f"{nombre}: 'patrones' es un objeto {{nombre: patrón}}")
    _revisar_nombres(p["patrones"], nombre)
    ordenes = {k: v for k, v in p["patrones"].items() if isinstance(v, dict) and "orden" in v}
    for k, v in ordenes.items():
        _claves(v, ("orden",), f"{nombre}, patrón {k}")
    simples = {k: v for k, v in p["patrones"].items() if k not in ordenes}
    listos = {k: _leer_patron(v, compas, fuerza, rango, f"{nombre}, patrón {k}") for k, v in simples.items()}
    controles = {c for x in listos.values() for c in x[1]}
    listos = {k: _con_reposo(v, controles) for k, v in listos.items()}
    silencio = _con_reposo(([], {}, compas), controles)
    abiertos = []

    def buscar(n):
        """El patrón de la pista o, si no lo tiene, la sección de ese nombre."""
        if n not in listos:
            if n in abiertos:
                raise ErrorReceta(f"{nombre}: {n!r} se pide a sí mismo ({' > '.join(abiertos + [n])})")
            if n not in ordenes and n not in secciones:
                raise ErrorReceta(f"{nombre}: se pide {n!r}, que no está en sus 'patrones' ni en 'secciones'")
            abiertos.append(n)
            texto = ordenes[n]["orden"] if n in ordenes else secciones[n]
            listos[n] = _leer_orden(texto, buscar, silencio, compas, f"{nombre}, {n}")
            abiertos.pop()
        if n in secciones:
            largos.setdefault(n, {})[nombre] = listos[n][2] // compas
        return listos[n]

    parte = _leer_orden(p["orden"], buscar, silencio, compas, nombre)
    percusion = bool(simples) and all(isinstance(v, dict) and "golpes" in v for v in simples.values())
    return (*parte, percusion)


def _eventos(curvas, rango):
    """Las curvas como [(tick, control, valor)], un valor cada 1/128 y solo si cambia."""
    out = []
    for c, tramos in curvas.items():
        antes = None
        for t, d, v0, v1 in tramos:
            n = max(1, d // PASO_CURVA) if v0 != v1 else 0
            for k in range(n + 1):
                v = v0 + (v1 - v0) * k / n if n else v0
                v = max(0, min(16383, 8192 + round(v / rango * 8192))) if c == "pitch" else round(v)
                if v != antes:
                    out.append((min(t + d * k // n, t + d - 1) if n else t, c, v))
                    antes = v
    return sorted(out, key=lambda e: (e[0], str(e[1])))


def _limpiar(notas, nombre, avisos):
    """Una misma altura no puede sonar dos veces a la vez: la repetida en el mismo
    momento se quita y la que sigue corta a la anterior."""
    por_altura, repetidas = {}, 0
    for t, d, n, f in sorted(notas):
        fila = por_altura.setdefault(n, [])
        if fila and fila[-1][0] == t:
            fila[-1] = (t, max(d, fila[-1][1]), n, max(f, fila[-1][3]))
            repetidas += 1
            continue
        if fila and fila[-1][0] + fila[-1][1] > t:
            fila[-1] = (fila[-1][0], t - fila[-1][0], n, fila[-1][3])
        fila.append((t, d, n, f))
    if repetidas:
        avisos.append(f"{nombre}: {repetidas} notas repetidas en el mismo momento, quedó una de cada par")
    return sorted(x for fila in por_altura.values() for x in fila)


def _revisar_nombres(d, donde):
    malos = [k for k in d if not re.fullmatch(_NOMBRE, k) or k == "-"]
    if malos:
        raise ErrorReceta(f"{donde}: nombre no válido: {', '.join(map(repr, malos))} (sin espacios ni * @ % > [ ])")


def _soltura(s, donde):
    _claves(s, ("ms", "fuerza"), donde)
    return (_numero(s.get("ms", 0), 0, 100, f"{donde}, ms", False),
            _numero(s.get("fuerza", 0), 0, 60, f"{donde}, fuerza", False))


def planear(receta):
    """Lee la receta y devuelve las notas ya ubicadas, sin escribir nada."""
    _claves(receta, ("bpm", "compas", "soltura", "semilla", "secciones", "pistas"), "receta")
    if "bpm" not in receta:
        raise ErrorReceta("receta: falta 'bpm'")
    m = re.fullmatch(r"(\d+)/(\d+)", str(receta.get("compas", "4/4")).strip())
    if not m or not 1 <= int(m[1]) <= 32 or int(m[2]) not in (1, 2, 4, 8, 16, 32):
        raise ErrorReceta(f"receta: no se entiende el compás {receta.get('compas')!r} (ejemplos: 4/4, 3/4, 6/8)")
    num, den = int(m[1]), int(m[2])
    compas = REDONDA * num // den
    bpm = _numero(receta["bpm"], 10, 999, "receta, bpm", False)
    negra = bpm * 4 / den
    if negra < 4:                                       # el tempo de un .mid no baja de 3,6 negras por minuto
        raise ErrorReceta(f"receta: {bpm:g} bpm en {num}/{den} es demasiado lento")
    general = _soltura(receta.get("soltura", {}), "receta, soltura")
    semilla = receta.get("semilla", 1)
    if not isinstance(receta.get("pistas"), list) or not receta["pistas"]:
        raise ErrorReceta("receta: 'pistas' es una lista con al menos una pista")

    secciones = receta.get("secciones", {})
    if not isinstance(secciones, dict):
        raise ErrorReceta("receta: 'secciones' es un objeto {nombre: orden}")
    _revisar_nombres(secciones, "receta, secciones")

    pistas, avisos, largos = [], [], {}
    libres = [c for c in range(1, 17) if c != 10]
    for i, p in enumerate(receta["pistas"]):
        _claves(p, ("nombre", "notas", "golpes", "grilla", "veces", "patrones", "orden", "canal", "fuerza", "soltura",
                    "curvas", "rango_pitch", "instrumento", "db", "paneo"),
                f"pista {i + 1}")
        nombre = str(p.get("nombre") or f"Pista {i + 1}")
        try:
            sonidos.revisar_sonido(p, nombre)
        except sonidos.ErrorSonidos as e:
            raise ErrorReceta(str(e)) from e
        fuerza = _numero(p.get("fuerza", 90), 1, 127, f"{nombre}, fuerza")
        rango = _numero(p.get("rango_pitch", 2), 1, 48, f"{nombre}, rango_pitch")
        notas, curvas, tick, percusion = _leer_pista(p, nombre, compas, fuerza, rango, secciones, largos)
        ms, var = _soltura(p["soltura"], f"{nombre}, soltura") if "soltura" in p else general
        if "pitch" in curvas:
            ms = 0
        azar = random.Random(f"{semilla}/{i}")
        corre = ms / 1000 * negra / 60 * midi_smf.PPQ
        movidas = []
        for t, d, n, f in _limpiar(notas, nombre, avisos):
            dt = max(-1.0, min(1.0, azar.gauss(0, 0.5))) * corre
            df = max(-1.0, min(1.0, azar.gauss(0, 0.5))) * var
            t = min(max(0, t + round(dt)), tick - 1)
            movidas.append((t, min(d, tick - t), n, max(1, min(127, round(f + df)))))
        canal = _numero(p["canal"], 1, 16, f"{nombre}, canal") if "canal" in p else None
        if canal is None:
            canal = 10 if percusion else libres.pop(0) if libres else 1
        elif canal in libres:
            libres.remove(canal)
        pistas.append({"nombre": nombre, "canal": canal, "largo": tick, "notas": _limpiar(movidas, nombre, avisos),
                       "controles": _eventos(curvas, rango), "rango_pitch": rango if "pitch" in curvas else None})

    total = max(p["largo"] for p in pistas)
    for p in pistas:
        if p["largo"] < total:
            avisos.append(f"{p['nombre']}: dura {p['largo'] // compas} compases de {total // compas}; el resto queda en silencio")
        if not p["notas"]:
            avisos.append(f"{p['nombre']}: no tiene notas")
        otras = [x["nombre"] for x in pistas if x is not p and x["canal"] == p["canal"]]
        if p["controles"] and otras:
            avisos.append(f"{p['nombre']}: sus curvas también mueven a {', '.join(otras)}, que van por el mismo canal")
    for n, por_pista in largos.items():
        if len(set(por_pista.values())) > 1:
            avisos.append(f"la sección {n} no dura lo mismo en todas: " + ", ".join(f"{k} {v}" for k, v in por_pista.items())
                          + " compases")
    return {"num": num, "den": den, "compas": compas, "bpm": bpm, "negra": negra, "total": total,
            "pistas": pistas, "avisos": avisos}


def cargar(receta):
    """La receta como dict; si es una ruta, lee el .json."""
    if isinstance(receta, (str, Path)):
        try:
            return json.loads(Path(receta).read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as e:
            raise ErrorReceta(f"{receta} no es un JSON válido: {e}") from e
    return receta


def escribir(receta, salida, mp3=False):
    """Escribe 'salida' (.mid nuevo) y al lado su receta (<salida>.json), para
    cambiarla y volver a componer. Relee lo escrito y lo compara con lo pedido.
    mp3: además, <salida>.mp3 para oírla; si no se puede, el .mid queda igual y
    el motivo va en los avisos."""
    salida = Path(salida)
    if salida.suffix.lower() not in (".mid", ".midi"):
        raise ErrorReceta("la salida es un archivo .mid")
    if mp3:
        sonidos.destino(salida)
    al_lado = salida.with_suffix(".json")
    propia = isinstance(receta, (str, Path)) and Path(receta).resolve() == al_lado.resolve()
    for r in [salida] + ([] if propia else [al_lado]):
        if r.exists():
            raise ErrorReceta(f"{r} ya existe: elija otro nombre")
    receta = cargar(receta)
    pl = planear(receta)
    datos = midi_smf.armar(pl["pistas"], pl["negra"], pl["num"], pl["den"], pl["total"])
    escribir_bytes(salida, datos)
    leido = midi_smf.leer(salida)
    pedido = [sorted((t, d, n, f, p["canal"] - 1) for t, d, n, f in p["notas"]) for p in pl["pistas"]]
    controles = [[(t, c, v, p["canal"] - 1) for t, c, v in p["controles"]] for p in pl["pistas"]]
    vuelta = [[e for e in x["controles"] if e[1] not in (6, 38, 100, 101)] for x in leido["pistas"][1:]]
    controles = [[e for e in x if e[1] not in (6, 38, 100, 101)] for x in controles]    # los del rango de pitch
    if [x["notas"] for x in leido["pistas"][1:]] != pedido or vuelta != controles:
        salida.unlink()
        raise ErrorReceta("la verificación falló: lo escrito no se lee igual que lo pedido; no quedó archivo")
    if not propia:
        al_lado.write_text(json.dumps(receta, ensure_ascii=False, indent=1), encoding="utf-8")
    sonido = {}
    if mp3:
        try:
            sonido = sonidos.sonar(salida)
            pl["avisos"] += sonido["avisos"]
        except Exception as e:                          # numpy, lameenc, FluidSynth o el banco: opcionales
            pl["avisos"].append(f"sin MP3: {e}")
    return {"mp3": sonido.get("audio"), "archivo": str(salida), "receta": str(al_lado), "compases": pl["total"] // pl["compas"],
            "compas": f"{pl['num']}/{pl['den']}", "bpm": pl["bpm"], "bpm_negra": round(pl["negra"], 3),
            "segundos": round(pl["total"] / midi_smf.PPQ * 60 / pl["negra"], 2),
            "pistas": [{"nombre": p["nombre"], "canal": p["canal"], "notas": len(p["notas"]),
                        "rango": " a ".join(nombre_nota(f(x[2] for x in p["notas"])) for f in (min, max)) if p["notas"] else "",
                        "curvas": [_NOMBRE_CONTROL.get(c, f"cc{c}") for c in dict.fromkeys(e[1] for e in p["controles"])]}
                       for p in pl["pistas"]],
            "avisos": pl["avisos"]}
