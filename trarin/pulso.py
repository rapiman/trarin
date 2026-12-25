"""Seguir el pulso de una toma tocada libre, golpe a golpe, y armar con él un
mapa de tempo: que la grilla siga a quien toca y no al revés.

1. bpm.medir da el pulso general (o se parte del que indique la persona).
2. Programación dinámica sobre la envolvente de golpes: la cadena de pulsos que
   cae en más golpes sin apartarse de golpe del pulso vigente.
3. Cada pulso se acomoda al golpe real más cercano, si lo hay.

Se puede equivocar por el doble o la mitad, y no sabe con certeza cuál es el
primer tiempo del compás: por eso ambos se pueden indicar."""

import re

from . import audio, bpm as B
from .audio import ErrorAudio, _np
from .protools.tiempo import TICKS_NEGRA


def _compas(compas):
    m = re.fullmatch(r"\s*(\d{1,2})\s*/\s*(2|4|8|16)\s*", str(compas))
    if not m or int(m.group(1)) < 1:
        raise ErrorAudio(f"compás no válido: {compas!r} (p. ej. 4/4, 3/4, 6/8)")
    return int(m.group(1)), int(m.group(2))


def seguir(ruta, bpm=0.0, compas="4/4", primer_tiempo_s=-1.0):
    """{'bpm', 'pulsos_s': [...], 'primero': índice del pulso que abre compás,
    'compases': [[segundo, bpm]], 'en_golpe_pct', 'avisos'}. bpm: el pulso
    aproximado, contando los tiempos que dice el compás. primer_tiempo_s: un
    segundo donde cae un «uno»."""
    np = _np()
    from .tomas import _leer
    tiempos, _ = _compas(compas)
    _, _, _, det = _leer(ruta)
    golpes = np.array([t for t, _ in det.golpes])
    fuerza = np.array([p for _, p in det.golpes])
    if len(golpes) < 8:
        raise ErrorAudio(f"{ruta}: muy pocos golpes para seguir un pulso ({len(golpes)})")
    if bpm:
        if not 20 <= bpm <= 400:
            raise ErrorAudio("el bpm va de 20 a 400")
        base, confianza = float(bpm), None
    else:
        r = B.medir(ruta, 40, 240, tramo_s=0)
        base, confianza = r["bpm"], r["confianza"]
    # envolvente propia a 200 cuadros por segundo, con cada golpe en su lugar exacto
    fps = 200
    n = int((golpes[-1] + 1.0) * fps)
    e = np.zeros(n)
    peso = 0.4 + 0.6 * np.clip((fuerza - np.percentile(fuerza, 5)) / max(np.ptp(fuerza), 6.0), 0, 1)
    ancho = np.exp(-0.5 * (np.arange(-8, 9) / 3.0) ** 2)
    for t, w in zip(golpes, peso):
        c = round(t * fps)
        a, z = max(c - 8, 0), min(c + 9, n)
        e[a:z] = np.maximum(e[a:z], w * ancho[a - c + 8:z - c + 8])
    p = 60.0 / base * fps
    saltos = np.arange(max(round(p * 0.7), 1), round(p * 1.4) + 1)
    costo = 12.0 * np.log(saltos / p) ** 2
    total, previo = e.copy(), np.full(n, -1)
    for t in range(int(saltos[0]), n):
        s = saltos[saltos <= t]
        v = total[t - s] - costo[:len(s)]
        j = int(v.argmax())
        if v[j] > 0:
            total[t] = e[t] + v[j]
            previo[t] = t - s[j]
    fin = max(n - round(p) - fps, 0)
    t = fin + int(total[fin:].argmax())
    cadena = []
    while t >= 0:
        cadena.append(t / fps)
        t = int(previo[t])
    cadena = np.array(cadena[::-1])
    cerca = np.abs(golpes[None, :] - cadena[:, None])
    j, d = cerca.argmin(axis=1), cerca.min(axis=1)
    en_golpe = d < 0.06
    cadena = np.where(en_golpe, golpes[j], cadena)
    # el pulso no parte ni termina en el aire
    k = np.nonzero(en_golpe)[0]
    if len(k) < 4:
        raise ErrorAudio(f"{ruta}: no se encontró un pulso que calce con los golpes; indicar un bpm aproximado")
    a, z = k[0], k[-1] + 1
    cadena, en_golpe, j = cadena[a:z], en_golpe[a:z], j[a:z]
    avisos = []
    if primer_tiempo_s >= 0:
        primero = int(np.abs(cadena - primer_tiempo_s).argmin()) % tiempos
    else:
        acento = [float(np.where(en_golpe[f::tiempos], peso[j[f::tiempos]], 0).mean()) for f in range(min(tiempos, len(cadena)))]
        primero = int(np.argmax(acento))
        avisos.append("el primer tiempo del compás se dedujo del golpe más fuerte: si no es, indicar un segundo donde caiga")
    pct = round(float(en_golpe.mean()) * 100)
    if pct < 60:
        avisos.append(f"solo el {pct} % de los pulsos cae en un golpe: puede ser otro pulso (el doble, la mitad) o un toque muy libre")
    if confianza is not None and confianza < 3:
        avisos.append("el pulso no es claro: conviene indicar un bpm aproximado")
    unos = cadena[primero::tiempos]
    compases = [[round(float(x), 3), round(60.0 * tiempos / float(y - x), 2)] for x, y in zip(unos, unos[1:])]
    if not compases:
        raise ErrorAudio(f"{ruta}: no alcanza para un compás completo de {compas}")
    return {"bpm": round(60.0 / float(np.median(np.diff(cadena))), 2), "compas": compas,
            "pulsos_s": [round(float(x), 3) for x in cadena], "primero": primero, "compases": compases,
            "en_golpe_pct": pct, "avisos": avisos}


def mapa(pulso):
    """Los eventos de tempo (uno por compás) para una sesión, y cuántos segundos
    hay que correr el audio para que el primer «uno» caiga al inicio de un
    compás. Antes de ese «uno» quedan compases con el tempo del primero."""
    tiempos, figura = _compas(pulso["compas"])
    ticks_compas = TICKS_NEGRA * 4 // figura * tiempos
    unos = [c[0] for c in pulso["compases"]]
    # el último compás se cierra con el tempo que traía
    ultimo = 60.0 * tiempos / pulso["compases"][-1][1]
    duraciones = [b - a for a, b in zip(unos, unos[1:])] + [ultimo]
    previos = 0
    while previos * duraciones[0] < unos[0] - 1e-9:
        previos += 1
    negras = ticks_compas / TICKS_NEGRA
    tempo = []
    for k, d in enumerate(duraciones):
        v = round(negras * 60.0 / d, 6)
        if not tempo or abs(v - tempo[-1]["bpm"]) > 1e-6:
            tempo.append({"tick": (previos + k) * ticks_compas if k else 0, "bpm": v})
    return tempo, previos * duraciones[0] - unos[0]
