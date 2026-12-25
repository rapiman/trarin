"""De las tomas a una sesión nueva de Pro Tools: una pista por capa, alineadas,
con su volumen y su paneo, y con el tempo fijo o el mapa de tempo de lo tocado.

    escribir(capas, salida, ...)  -> informe (dict)

Se parte de `plantillas/pistas_audio_48k.ptx`, guardada en Pro Tools 12 con un
archivo de audio: Pro Tools escribe cada archivo y cada pista copiando otra."""

import os
from pathlib import Path

from . import audio
from .audio import ErrorAudio, _np

PLANTILLA = Path(__file__).resolve().parent / "plantillas" / "pistas_audio_48k.ptx"


def escribir(capas, salida, bpm=0.0, compas="4/4", tempo_de="", primer_tiempo_s=-1.0):
    """capas: ver grabacion.leer_capas, más 'nombre' (el de la pista; por omisión
    el del archivo). bpm: tempo fijo, para tomas grabadas con metrónomo. tempo_de:
    toma de la que se saca el mapa de tempo (con bpm, este es solo la pista de por
    dónde buscar). El audio va a «Audio Files» junto a la sesión."""
    from . import pulso as PU
    from .comun import ErrorComun, a_comun, aplicar, leer_comun, leer_nativo
    from .convertir import _nombre_libre
    from .grabacion import leer_capas
    from .protools import tiempo as T
    from .protools.escritura import ErrorEscritura
    np = _np()
    salida = Path(salida)
    if salida.suffix.lower() != ".ptx":
        raise ErrorAudio("la salida debe ser una sesión de Pro Tools (.ptx)")
    if salida.exists():
        raise ErrorAudio(f"{salida} ya existe: elija otro nombre")
    nombres = [str(c.get("nombre") or "") for c in capas] if isinstance(capas, list) else []
    capas = leer_capas([{k: v for k, v in c.items() if k != "nombre"} for c in capas] if isinstance(capas, list) else capas)
    nombres = nombres or [""] * len(capas)
    tiempos, figura = PU._compas(compas)
    base = leer_comun(str(PLANTILLA))
    fs = base["origen"]["frecuencia_muestreo"]
    avisos, seguido, correr = [], None, 0.0
    if tempo_de:
        seguido = PU.seguir(tempo_de, bpm, compas, primer_tiempo_s)
        tempo, correr = PU.mapa(seguido)
        avisos += seguido["avisos"]
        propia = [c for c in capas if Path(c["archivo"]).resolve() == Path(tempo_de).resolve()]
        if propia:
            correr += propia[0]["desde_s"]
        fuera = [t["bpm"] for t in tempo if not 5 <= t["bpm"] <= 500]
        if fuera:
            raise ErrorAudio(f"el tempo calculado se sale de lo que acepta Pro Tools ({fuera[0]:g})")
    else:
        # el bpm cuenta los tiempos del compás; Pro Tools lo guarda en negras
        tempo = [{"tick": 0, "bpm": round((bpm or 120.0) * 4 / figura, 6)}]
        if not bpm:
            avisos.append("sin bpm: la sesión queda a 120 y la grilla no corresponde a lo tocado")
    avisos.append("en la lista de clips queda «modelo», que no se usa: si Pro Tools lo pide al abrir, se puede omitir")
    correr = max(correr, 0.0)
    carpeta = salida.parent / "Audio Files"
    modelos = [p["id"] for p in base["pistas"]]
    usados, usados_audio = set(modelos), set()
    archivos, pistas, escritos = [], [], []
    muestra = round(correr * fs)
    tmp = str(salida.with_name(f".{salida.stem}.trarin-{os.getpid()}.ptx"))
    listo = False
    try:
        for c, nombre in zip(capas, nombres):
            i = audio.info(c["archivo"])
            if i["canales"] > 2:
                raise ErrorAudio(f"{Path(c['archivo']).name}: más de dos canales")
            desde = round(c["desde_s"] * fs)
            carpeta.mkdir(parents=True, exist_ok=True)
            real = Path(c["archivo"]).stem
            n = _nombre_libre(real, usados_audio)
            while any(d.exists() for d in audio.destinos(carpeta / n, i["canales"], True)):
                n = _nombre_libre(real, usados_audio)               # no pisar lo que ya hay
            rutas = audio.convertir(c["archivo"], carpeta / n, frecuencia=fs, bits=24, mono=True, nuevo=True)
            escritos += rutas
            ids = [f"toma:{len(archivos) + k}" for k in range(len(rutas))]
            archivos += [{"id": x, "ruta": str(r)} for x, r in zip(ids, rutas)]
            largo = audio.info(rutas[0])["muestras"] - desde
            if largo <= 0:
                raise ErrorAudio(f"{Path(c['archivo']).name}: 'desde_s' queda después del final")
            pistas.append({"nombre": _nombre_libre(nombre or real, usados), "tipo": "audio", "canales": len(ids),
                           "_mezcla": {"volumen_db": c["db"], "paneo": c["paneo"], "mute": c["callada"]},
                           "clips": [{"tipo": "audio", "nombre": nombre or real, "tick": 0, "muestra": muestra,
                                      "archivo": ids[0], "desde_muestra": desde, "largo_muestras": largo,
                                      **({"archivos_canales": ids} if len(ids) == 2 else {})}]})
        paso = dict(base)
        paso["pistas"] = base["pistas"] + [{k: v for k, v in p.items() if k != "_mezcla"} for p in pistas]
        paso["archivos"] = base["archivos"] + archivos
        paso["tempo"] = tempo
        paso["compases"] = [{"tick": 0, "numerador": tiempos, "denominador": figura}]
        try:
            aplicar(paso, str(PLANTILLA), tmp)
            paso = a_comun(leer_nativo(tmp))
            paso["pistas"] = [p for p in paso["pistas"] if p["id"] not in modelos]
            tmp2 = tmp[:-4] + "-2.ptx"
            try:
                aplicar(paso, tmp, tmp2)
                paso = a_comun(leer_nativo(tmp2))
                pedida = {p["nombre"]: p["_mezcla"] for p in pistas}
                for p in paso["pistas"]:
                    m = pedida[p["nombre"]]
                    p["mezcla"]["volumen_db"], p["mezcla"]["mute"] = m["volumen_db"], m["mute"]
                    if isinstance(p["mezcla"].get("paneo"), (int, float)):
                        p["mezcla"]["paneo"] = m["paneo"] / 100
                    elif m["paneo"]:
                        avisos.append(f"{p['nombre']}: el paneo de una pista estéreo no se pasó")
                aplicar(paso, tmp2, str(salida))
            finally:
                Path(tmp2).unlink(missing_ok=True)
        except (ErrorComun, ErrorEscritura) as e:
            raise ErrorAudio(str(e)) from e
        listo = True
    finally:
        Path(tmp).unlink(missing_ok=True)
        if not listo:                       # sin sesión no se dejan copias sueltas
            salida.unlink(missing_ok=True)
            for r in escritos:
                Path(r).unlink(missing_ok=True)
    out = {"salida": str(salida), "pistas": [p["nombre"] for p in pistas], "archivos": [str(r) for r in escritos],
           "corrido_s": round(muestra / fs, 3), "avisos": avisos}
    if seguido:
        v = [t["bpm"] for t in tempo]
        out["tempo"] = {"cambios": len(tempo), "de": min(v), "a": max(v), "pulsos_en_golpe_pct": seguido["en_golpe_pct"]}
    else:
        out["tempo"] = tempo[0]["bpm"]
    return out
