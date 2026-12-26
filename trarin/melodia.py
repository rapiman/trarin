"""De una melodía grabada (tarareo, silbido, un viento) a notas: qué suena, cuándo y
cuánto dura, y la misma melodía escrita como la lee `componer`.

    seguir(ruta, ...)   -> notas con su segundo, largo, afinación y nivel
    transcribir(...)    -> lo anterior más el texto de notas en compases

La altura se mide cada 10 ms con el método YIN (de Cheveigné y Kawahara, 2002).
Sirve para una nota a la vez: con acordes, dos voces o un sonido con varias alturas
(tarka) el resultado no vale. La afinación se compara con la de la propia toma, no
con la de 440: quien tararea no parte de un diapasón."""

import math
import re
from pathlib import Path

from . import audio, componer
from .audio import ErrorAudio, _np
from .midi_smf import PPQ

FS = 24000
SALTO = FS // 100                       # 10 ms
VENTANA = 1200                          # 50 ms
MAXIMO_S = 300
MINIMA_S = 0.07                         # más corto que esto es un paso entre notas, no una nota
_FIGURAS = [(4 * PPQ, "1"), (3 * PPQ, "1/2."), (2 * PPQ, "1/2"), (3 * PPQ // 2, "1/4."), (PPQ, "1/4"),
            (3 * PPQ // 4, "1/8."), (PPQ // 2, "1/8"), (PPQ // 4, "1/16"), (PPQ // 8, "1/32")]
_TRESILLOS = [(4 * PPQ // 3, "1/2t"), (2 * PPQ // 3, "1/4t"), (PPQ // 3, "1/8t"), (PPQ // 6, "1/16t")]


def _alturas(x, minimo, maximo):
    """(frecuencia, qué tan poco periódico es) de cada cuadro de 10 ms."""
    np = _np()
    tmax, tmin = int(FS / minimo) + 2, max(2, int(FS / maximo))
    largo = VENTANA + tmax
    x = np.concatenate([np.zeros(largo // 2), x, np.zeros(largo)])
    cuadros = (len(x) - largo) // SALTO
    n = 2 ** math.ceil(math.log2(largo + VENTANA))
    hz, ap = np.zeros(cuadros), np.ones(cuadros)
    taus = np.arange(tmax)
    for a in range(0, cuadros, 512):
        idx = (np.arange(a, min(a + 512, cuadros)) * SALTO)[:, None] + np.arange(largo)
        y = x[idx]
        r = np.fft.irfft(np.conj(np.fft.rfft(y[:, :VENTANA], n)) * np.fft.rfft(y, n), n)[:, :tmax]
        c = np.concatenate([np.zeros((len(y), 1)), np.cumsum(y ** 2, axis=1)], axis=1)
        e = c[:, VENTANA + taus] - c[:, taus]
        d = np.maximum(e[:, :1] + e - 2 * r, 0)
        d[:, 0] = 0
        m = d * taus / np.maximum(np.cumsum(d, axis=1), 1e-12)
        m[:, 0] = 1
        for k, f in enumerate(m):
            zona = f[tmin:tmax - 1]
            bajo = np.nonzero(zona < 0.15)[0]
            if len(bajo):
                t = tmin + int(bajo[0])
                while t + 1 < tmax - 1 and f[t + 1] < f[t]:
                    t += 1
            else:
                t = tmin + int(zona.argmin())
            y0, y1, y2 = f[t - 1], f[t], f[t + 1]
            den = y0 - 2 * y1 + y2
            hz[a + k] = FS / (t + (0.5 * (y0 - y2) / den if den > 1e-12 else 0.0))
            ap[a + k] = y1
    return hz, ap


def seguir(ruta, minimo_hz=70.0, maximo_hz=2000.0):
    """{'notas': [{'en_s', 'largo_s', 'nota', 'midi', 'cents', 'db'}], 'afinacion_cents',
    'segundos', 'avisos'}. cents: cuánto se aparta cada nota de la afinación de la toma."""
    np = _np()
    if not 40 <= minimo_hz < maximo_hz <= 4000:
        raise ErrorAudio("el rango de altura va de 40 a 4000 Hz")
    i = audio.info(ruta)
    dura = i["muestras"] / i["frecuencia"]
    if dura > MAXIMO_S:
        raise ErrorAudio(f"{ruta}: dura {dura:.0f} s; el máximo es {MAXIMO_S}")
    x, _ = audio.leer(ruta)
    x = audio.remuestrear(x.mean(axis=1), i["frecuencia"], FS)
    if len(x) < FS // 5 or float(np.abs(x).max()) < 1e-4:
        raise ErrorAudio(f"{ruta}: no hay sonido que seguir")
    hz, ap = _alturas(x, minimo_hz, maximo_hz)
    # nivel en tramos de 20 ms, para ver también los cortes entre dos notas iguales
    c = np.concatenate([[0.0], np.cumsum(x ** 2)])
    centro = np.minimum(np.arange(len(hz)) * SALTO, len(x))
    a, b = np.maximum(centro - SALTO, 0), np.minimum(centro + SALTO, len(x))
    db = 10 * np.log10(np.maximum((c[b] - c[a]) / np.maximum(b - a, 1), 1e-12))
    fuerte = float(np.percentile(db, 95))
    suena = (ap < 0.25) & (db > fuerte - 35)
    altura = 69 + 12 * np.log2(np.maximum(hz, 1) / 440)
    if suena.sum() < 8:
        raise ErrorAudio(f"{ruta}: no se encontró una altura clara (¿percusión, ruido o varias notas a la vez?)")

    # la afinación de la toma: hacia dónde se corren, en promedio, los tramos estables
    quieto = suena[1:] & suena[:-1] & (np.abs(np.diff(altura)) < 0.1)
    base = altura[1:][quieto] if quieto.sum() > 20 else altura[suena]
    giro = np.exp(2j * np.pi * base).mean()
    corre = float(np.angle(giro) / (2 * np.pi))
    rel = altura - corre

    tramos, ini, actual, fuera = [], None, 0.0, 0
    callado = 0
    for k in range(len(rel)):
        if not suena[k]:
            callado += 1
            if ini is not None and callado >= 3:
                tramos.append((ini, k - callado + 1))
                ini = None
            continue
        callado = 0
        if ini is None:
            ini, fuera = k, 0
            sig = rel[k:k + 8][suena[k:k + 8]]
            actual = round(float(np.median(sig)))
        elif abs(rel[k] - actual) > 0.65:
            fuera += 1
            if fuera >= 5:                              # 50 ms en otra altura: nota nueva
                corte = k - fuera + 1
                tramos.append((ini, corte))
                sig = rel[k:k + 8][suena[k:k + 8]]
                ini, actual, fuera = corte, round(float(np.median(sig))), 0
        else:
            fuera = 0
    if ini is not None:
        tramos.append((ini, len(rel)))

    # la misma nota tocada dos veces sin callar: el nivel cae y vuelve casi igual. Si cae
    # muchas veces y seguido es un trémolo o un vibrato, no notas nuevas.
    partes = []
    for a, b in tramos:
        cortes = []
        for k in range(a + 6, b - 6):
            z, antes, luego = db[k], db[max(a, k - 12):k].max(), db[k + 1:min(b, k + 13)].max()
            if (z == db[k - 4:k + 5].min() and min(antes, luego) - z > 6 and luego > antes - 8
                    and (not cortes or k - cortes[-1] >= 8)):
                cortes.append(k)
        if len(cortes) >= 3 and float(np.median(np.diff(cortes))) < 20:
            cortes = []
        bordes = [a] + cortes + [b]
        partes += list(zip(bordes, bordes[1:]))

    notas = []
    for a, b in partes:
        ok = np.arange(a, b)[suena[a:b]]
        if len(ok) == 0:
            continue
        medio = ok[len(ok) // 5: max(len(ok) - len(ok) // 5, len(ok) // 5 + 1)]
        m = float(np.median(rel[medio]))
        n = {"a": a, "b": b, "midi": round(m), "cents": round(100 * (m - round(m))), "db": float(db[ok].max())}
        ant = notas[-1] if notas else None
        if (b - a) * 0.01 < MINIMA_S:                   # un paso entre notas: se suma a la anterior si está pegado
            if ant and a - ant["b"] <= 2:
                ant["b"] = b
            continue
        # la cola de la nota anterior (eco de la sala), no una nota nueva
        if ant and a - ant["b"] <= 12 and n["db"] < ant["db"] - 15:
            continue
        notas.append(n)
    if not notas:
        raise ErrorAudio(f"{ruta}: no se encontraron notas claras")
    avisos = []
    lejos = sum(1 for n in notas if abs(n["cents"]) > 35)
    if lejos * 3 > len(notas):
        avisos.append(f"{lejos} de {len(notas)} notas quedan casi a medio camino entre dos: puede ser otra afinación que la temperada, "
                      "o un canto muy libre")
    voz = float(suena[db > fuerte - 20].mean())
    if voz < 0.6:
        avisos.append("buena parte de lo que suena no tiene una altura clara: puede haber ruido, percusión o varias notas a la vez")
    return {"notas": [{"en_s": round(n["a"] * 0.01, 2), "largo_s": round((n["b"] - n["a"]) * 0.01, 2),
                       "nota": componer.nombre_nota(n["midi"]), "midi": n["midi"], "cents": n["cents"], "db": round(n["db"], 1)}
                      for n in notas if 0 <= n["midi"] <= 127],
            "afinacion_cents": round(100 * corre), "segundos": round(dura, 2), "avisos": avisos}


def _figura(ticks, tresillo):
    partes = []
    for t, nombre in (_TRESILLOS if tresillo else _FIGURAS):
        while ticks >= t:
            partes.append(nombre)
            ticks -= t
    return "+".join(partes)


def _bpm_probable(inicios):
    """Un pulso para lo tarareado sin metrónomo: el que deja los comienzos más cerca
    de una grilla de corcheas, buscando alrededor de la separación más común."""
    np = _np()
    pasos = np.diff(inicios)
    pasos = pasos[pasos > 0.1]
    if len(pasos) < 3:
        return None
    p = float(np.median(pasos))
    while p > 0.9:
        p /= 2
    while p < 0.4:
        p *= 2
    mejor = min(np.arange(0.9, 1.1, 0.0025) * p,
                key=lambda q: float(np.abs((pasos / (q / 2)) - np.round(pasos / (q / 2))).mean()) + abs(q / p - 1) * 0.2)
    return round(60 / float(mejor), 1)


def transcribir(ruta, bpm=0.0, compas="4/4", grilla="1/8", primer_tiempo_s=-1.0, minimo_hz=70.0, maximo_hz=2000.0):
    """`seguir` más 'texto' (la melodía como 'notas' de componer, en compases
    enteros), 'bpm' y 'compas'. bpm cuenta los tiempos del compás. primer_tiempo_s:
    el segundo donde parte el primer compás; por omisión 0 si se indica bpm (tomas
    con metrónomo) y, si no, la primera nota."""
    r = seguir(ruta, minimo_hz, maximo_hz)
    m = re.fullmatch(r"(\d+)/(\d+)", str(compas).strip())
    if not m or not 1 <= int(m[1]) <= 32 or int(m[2]) not in (1, 2, 4, 8, 16, 32):
        raise ErrorAudio(f"compás no válido: {compas!r} (p. ej. 4/4, 3/4, 6/8)")
    num, den = int(m[1]), int(m[2])
    barra = 4 * PPQ * num // den
    paso = componer._duracion(str(grilla), "grilla")
    tresillo = str(grilla).strip().endswith("t")
    if barra % paso or not _figura(paso, tresillo):
        raise ErrorAudio(f"la grilla {grilla} no cabe justo en un compás de {compas} (sirven 1/8, 1/16, 1/8t…)")
    notas = r["notas"]
    if bpm:
        if not 20 <= bpm <= 400:
            raise ErrorAudio("el bpm va de 20 a 400")
        negra = bpm * 4 / den
        cero = primer_tiempo_s if primer_tiempo_s >= 0 else 0.0
    else:
        negra = _bpm_probable([n["en_s"] for n in notas])
        if negra is None:
            r["avisos"].append("muy pocas notas para deducir un tempo: quedó a 90; conviene indicar bpm")
            negra = 90.0
        else:
            r["avisos"].append(f"el tempo ({negra:g} negras por minuto) se dedujo de lo tarareado y puede ser otro: "
                               "si se conoce, indicar bpm y primer_tiempo_s")
        bpm = round(negra * den / 4, 2)
        cero = primer_tiempo_s if primer_tiempo_s >= 0 else notas[0]["en_s"]

    def a_ticks(s):
        return (s - cero) * negra / 60 * PPQ
    puestas, corridas, juntas = [], [], []
    for n in notas:
        exacto = a_ticks(n["en_s"])
        t = round(exacto / paso) * paso
        if t < 0:
            r["avisos"].append(f"la nota del segundo {n['en_s']:g} queda antes del primer compás y no se escribió")
            continue
        corridas.append(abs(exacto - t) / paso)
        fin = round(a_ticks(n["en_s"] + n["largo_s"]) / paso) * paso
        if puestas and t <= puestas[-1][0]:             # dos en el mismo paso: queda la más larga
            if n["largo_s"] > puestas[-1][2]["largo_s"]:
                puestas[-1] = [puestas[-1][0], max(fin, puestas[-1][0] + paso), n]
            juntas.append(n["en_s"])
            continue
        puestas.append([t, max(fin, t + paso), n])
    if not puestas:
        raise ErrorAudio("ninguna nota queda después del primer tiempo indicado")
    for a, b in zip(puestas, puestas[1:]):              # un respiro menor que un paso no es un silencio
        if a[1] > b[0] or b[0] - a[1] <= paso and b[2]["en_s"] - a[2]["en_s"] - a[2]["largo_s"] < 0.12:
            a[1] = b[0]
    if juntas:
        r["avisos"].append("cayeron dos notas en el mismo paso y quedó la más larga (segundos "
                           + ", ".join(f"{x:g}" for x in juntas[:8]) + ("…" if len(juntas) > 8 else "")
                           + "): puede faltar una grilla más fina")
    if sum(corridas) / len(corridas) > 0.25:
        r["avisos"].append("las notas caen lejos de la grilla: puede ser otro bpm, otra grilla o un tarareo muy libre")

    db = sorted(n["db"] for _, _, n in puestas)
    medio = db[len(db) // 2]
    trozos, tick, antes = [], 0, None

    def poner(que, largo, cola=""):
        nonlocal tick, antes
        f = _figura(largo, tresillo)
        trozos.append(que + ("" if f == antes else ":" + f) + cola)
        antes, tick = f, tick + largo
        if tick % barra == 0:
            trozos.append("|")
    for t, fin, n in puestas:
        while tick < t:                                 # los silencios se cortan en cada compás
            poner("-", min(t - tick, barra - tick % barra))
        poner(n["nota"], fin - t, "!" if n["db"] > medio + 5 else "?" if n["db"] < medio - 8 else "")
    if tick % barra:
        poner("-", barra - tick % barra)
    if trozos[-1] == "|":
        trozos.pop()
    midis = [n["midi"] for _, _, n in puestas]
    r.update({"bpm": bpm, "compas": f"{num}/{den}", "compases": tick // barra, "texto": " ".join(trozos),
              "rango": f"{componer.nombre_nota(min(midis))} a {componer.nombre_nota(max(midis))}",
              "avisos": list(dict.fromkeys(r["avisos"]))})
    componer.planear(receta(r))                         # lo que se entrega se puede componer
    return r


def receta(r, nombre="Melodia"):
    return {"bpm": r["bpm"], "compas": r["compas"], "pistas": [{"nombre": nombre, "notas": r["texto"]}]}


def a_midi(r, salida, nombre=""):
    """El .mid de lo transcrito, con su receta al lado."""
    return componer.escribir(receta(r, nombre or Path(salida).stem), salida)
