"""Qué hacer con las tomas grabadas: cortarlas en golpes sueltos, ordenados por
fuerza (para un sampler), y comparar varias tomas de lo mismo para elegir.

Los golpes se cortan sin cambiarles el nivel. Requiere numpy (y soxr para el
pulso): pip install "trarin[audio]"."""

import json
import re
from pathlib import Path

from . import audio
from .audio import ErrorAudio, _np
from .grabacion import SATURADA, Golpes, _contra_grilla, _db, _limpio, Metronomo

NOMBRES_CAPAS = {1: ["golpe"], 2: ["suave", "fuerte"], 3: ["suave", "medio", "fuerte"]}


def _leer(ruta):
    """(señal en mono, info, detector ya pasado por todo el archivo)."""
    x, i = audio.leer(ruta)
    if not len(x):
        raise ErrorAudio(f"{ruta}: no tiene audio")
    y = x.mean(axis=1) if x.shape[1] > 1 else x[:, 0]
    g = Golpes(i["frecuencia"])
    g.sumar(y, True)
    return x, y, i, g


def capas_por_fuerza(picos, maximo=3, separacion_db=4.0):
    """Reparte los picos (dB) en grupos de menos a más fuerte: tantos como se
    distingan de verdad (promedios separados por separacion_db), hasta 'maximo'.
    Devuelve el número de grupo de cada pico y cuántos grupos hay."""
    np = _np()
    if maximo not in NOMBRES_CAPAS:
        raise ErrorAudio("las capas van de 1 a 3")
    p = np.asarray(picos, dtype=float)
    orden = np.argsort(p, kind="stable")
    v, n = p[orden], len(p)

    def costo(a, b):
        return float(((v[a:b] - v[a:b].mean()) ** 2).sum())

    for k in range(min(maximo, n), 1, -1):
        cortes = [(c,) for c in range(1, n)] if k == 2 else [(c, d) for c in range(1, n - 1) for d in range(c + 1, n)]
        if len(cortes) > 20000:                                 # muchos golpes: basta una grilla de cortes
            cortes = cortes[::len(cortes) // 20000 + 1]
        mejor = min(cortes, key=lambda c: sum(costo(a, b) for a, b in zip((0,) + c, c + (n,))))
        partes = list(zip((0,) + mejor, mejor + (n,)))
        medias = [v[a:b].mean() for a, b in partes]
        if all(b - a >= separacion_db for a, b in zip(medias, medias[1:])):
            grupo = np.zeros(n, dtype=int)
            for j, (a, b) in enumerate(partes):
                grupo[orden[a:b]] = j
            return grupo.tolist(), k
    return [0] * n, 1


def _tono(y, fs):
    """Frecuencia más presente entre 40 y 500 Hz en el primer segundo del golpe."""
    np = _np()
    y = y[:fs]
    m = 1 << 17
    f = np.fft.rfftfreq(m, 1 / fs)
    p = np.abs(np.fft.rfft(y * np.hanning(2 * len(y))[len(y):], m))
    z = (f > 40) & (f < 500)
    return round(float(f[z][p[z].argmax()]), 1)


def golpes_de(ruta, capas=3):
    """Mide cada golpe de la toma: dónde parte y termina, pico, tono, grupo de
    fuerza y, si no sirve como sample, por qué."""
    np = _np()
    x, y, i, det = _leer(ruta)
    fs, paso, env = i["frecuencia"], det.paso, np.array(det.env)
    if not det.golpes:
        raise ErrorAudio(f"{ruta}: no se encontraron golpes")
    ruido = float(np.percentile(env, 10))
    partidas = [round(t * fs / paso) for t, _ in det.golpes]
    out = []
    for k, (b, (t, pico)) in enumerate(zip(partidas, det.golpes)):
        tope = partidas[k + 1] - 1 if k + 1 < len(partidas) else len(env)
        limite = max(ruido + 6, pico - 50)
        fin = b + 4
        while fin < tope and env[fin:min(fin + 4, tope)].max() > limite:
            fin += 1
        fin = min(fin, tope)
        a, z = max(b * paso - round(0.003 * fs), 0), min(fin * paso, len(y))
        s = y[a:z]
        saturadas = int((np.abs(s) >= SATURADA).sum())
        cola = float(env[max(fin - 4, b):fin].max()) - pico       # con cuánto nivel quedó al cortar
        motivo = "satura" if saturadas else None
        if not motivo and fin >= tope and cola > -30:
            motivo = "el siguiente golpe le corta la cola" if k + 1 < len(partidas) else "la toma termina antes que su cola"
        out.append({"en_s": round(t, 2), "largo_ms": round((z - a) / fs * 1000), "pico_db": pico,
                    "tono_hz": _tono(s, fs), "descartado": motivo, "_tramo": (a, z)})
    sirven = [g for g in out if not g["descartado"]]
    if sirven:
        grupo, n = capas_por_fuerza([g["pico_db"] for g in sirven], capas)
        medio = float(np.median([g["tono_hz"] for g in sirven]))
        for g, c in zip(sirven, grupo):
            g["fuerza"] = NOMBRES_CAPAS[n][c]
            if abs(g["tono_hz"] - medio) / medio > 0.12:
                g["aviso"] = f"suena distinto a los demás ({g['tono_hz']:g} Hz contra {medio:g})"
    return x, i, out


def cortar(ruta, carpeta="", nombre="", capas=3, plan=True):
    """Corta la toma en un WAV por golpe útil: nombre_fuerza_01.wav… en una
    carpeta nueva (por omisión <toma>_golpes, al lado). plan=True: solo muestra."""
    np = _np()
    ruta = Path(ruta)
    x, i, golpes = golpes_de(ruta, capas)
    base = _limpio(nombre or re.sub(r"_toma\d+", "", ruta.stem))
    destino = Path(carpeta) if carpeta else ruta.with_name(ruta.stem + "_golpes")
    if destino.exists():
        raise ErrorAudio(f"{destino} ya existe: elija otra carpeta")
    cuenta, cortes = {}, []
    # del más suave al más fuerte dentro de cada grupo
    for g in sorted((g for g in golpes if not g["descartado"]), key=lambda g: g["pico_db"]):
        cuenta[g["fuerza"]] = cuenta.get(g["fuerza"], 0) + 1
        g["archivo"] = f"{base}_{g['fuerza']}_{cuenta[g['fuerza']]:02d}.wav"
    if not plan and cuenta:
        fs = i["frecuencia"]
        bits = i["bits"] if i["formato"] == 1 and i["bits"] in (16, 24, 32) else -32
        destino.mkdir(parents=True)
        for g in golpes:
            if "archivo" in g:
                a, z = g["_tramo"]
                s = np.array(x[a:z])
                e, f = min(round(0.002 * fs), len(s) // 4), min(round(0.02 * fs), len(s) // 4)
                s[:e] *= np.linspace(0, 1, e)[:, None]
                s[len(s) - f:] *= np.linspace(1, 0, f)[:, None]
                audio.escribir(destino / g["archivo"], s, fs, bits)
        cortes = [{k: v for k, v in g.items() if k != "_tramo"} for g in golpes]
        (destino / "golpes.json").write_text(json.dumps({"toma": ruta.name, "golpes": cortes}, ensure_ascii=False,
                                                        indent=1), encoding="utf-8")
    return {"toma": str(ruta), "carpeta": str(destino), "escrito": bool(cortes), "por_fuerza": cuenta,
            "descartados": sum(1 for g in golpes if g["descartado"]),
            "golpes": [{k: v for k, v in g.items() if k != "_tramo" and v is not None} for g in golpes]}


# ------------------------------------------------------------------ comparar tomas

def _pulso(ruta, duracion, golpes):
    """Tempo general y por tramos, y el tramo que más se aparta. Solo cuentan los
    tramos con golpes suficientes; None si no hay un pulso claro."""
    from . import bpm
    if duracion < 12:
        return None
    try:
        r = bpm.medir(ruta, 40, 240, tramo_s=max(5.0, duracion / 8))
    except ErrorAudio:
        return None
    r["tramos"] = [t for t in r["tramos"] if sum(t["desde_s"] <= g < t["hasta_s"] for g, _ in golpes) >= 4]
    if r["confianza"] < 3 or len(r["tramos"]) < 3:
        return None
    np = _np()
    centro = float(np.median([t["bpm"] for t in r["tramos"]]))
    peor = max(r["tramos"], key=lambda t: abs(t["bpm"] - centro))
    return {"bpm": round(centro, 1), "tramos": [[t["desde_s"], t["bpm"]] for t in r["tramos"]],
            "variacion_pct": round(max(abs(t["bpm"] - centro) for t in r["tramos"]) / centro * 100, 1),
            "mas_se_aparta": {"desde_s": peor["desde_s"], "hasta_s": peor["hasta_s"], "bpm": peor["bpm"]}}


def comparar(rutas, bpm=0.0, compas="4/4"):
    """Ordena varias tomas de lo mismo, de mejor a peor, y dice por qué. Resta
    puntos la saturación, el pulso que se mueve y la fuerza dispareja entre
    golpes vecinos. Con bpm (grabadas con metrónomo) mide contra él."""
    np = _np()
    if len(rutas) < 2:
        raise ErrorAudio("se necesitan al menos dos tomas")
    out = []
    for ruta in rutas:
        _, y, i, det = _leer(ruta)
        fs, dur, g = i["frecuencia"], len(y) / i["frecuencia"], det.golpes
        sat = np.nonzero(np.abs(y) >= SATURADA)[0]
        r = {"toma": Path(ruta).name, "segundos": round(dur, 1), "pico_db": _db(np.abs(y).max()), "golpes": len(g),
             "fondo_db": round(float(np.percentile(det.env, 10)), 1), "satura_en_s": sorted({round(float(s) / fs, 1) for s in sat})[:10]}
        puntos, razones = 100.0, []
        if len(sat):
            puntos -= 40
            razones.append(f"satura (primera vez a los {r['satura_en_s'][0]:g} s)")
        if not g:
            r.update(puntos=0, razones=["no se le encontraron golpes"])
            out.append(r)
            continue
        if len(g) >= 4:
            r["disparejo_db"] = round(float(np.median(np.abs(np.diff([p for _, p in g])))), 1)
            puntos -= min(r["disparejo_db"] * 3, 25)
            if r["disparejo_db"] > 4:
                razones.append(f"golpes disparejos: {r['disparejo_db']:g} dB entre uno y el siguiente")
        grilla = _contra_grilla(g, Metronomo(fs, bpm, compas)) if bpm else None
        pulso = None if bpm else _pulso(ruta, dur, g)
        if grilla:
            r["dispersion_ms"] = grilla["dispersion_ms"]
            puntos -= min(grilla["dispersion_ms"], 35)
            if grilla["dispersion_ms"] > 15:
                razones.append(f"se suelta del metrónomo unos {grilla['dispersion_ms']} ms")
        if pulso:
            r["pulso"] = pulso
            puntos -= min(pulso["variacion_pct"] * 3, 35)
            if pulso["variacion_pct"] > 2:
                p = pulso["mas_se_aparta"]
                razones.append(f"el pulso {'corre' if p['bpm'] > pulso['bpm'] else 'se cae'} entre los {p['desde_s']:g} y "
                               f"{p['hasta_s']:g} s ({p['bpm']:g} contra {pulso['bpm']:g})")
        r.update(puntos=round(puntos), razones=razones or ["sin problemas"])
        out.append(r)
    out.sort(key=lambda r: -r["puntos"])
    return {"mejor": out[0]["toma"], "tomas": out,
            "nota": "mide lo técnico (nivel, pulso, parejo); cuál tiene mejor carácter se decide escuchando"}
