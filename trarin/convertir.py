"""Conversión de una sesión de un programa a otro, sin los plugins.

Por ahora: FL Studio (.flp) → Pro Tools (.ptx), y un .mid → Pro Tools.

    a_protools(origen, salida)      -> informe (dict)
    midi_a_protools(mid, salida)    -> informe (dict)

Se parte de una sesión de Pro Tools con una pista de cada tipo (la plantilla
`plantillas/pistas_48k.ptx`, guardada en Pro Tools 12 a 48 kHz), se crean las
pistas nuevas copiando las de la plantilla y al final se quitan las de la
plantilla. Lo que pasa:

- tempo, compás y marcadores;
- cada canal de FL Studio con notas → una pista de instrumento (vacía, sin
  plugin) con un clip MIDI por cada aparición de un patrón en la playlist;
  (de un clip cortado pasan solo las notas de su tramo);
- cada canal con clips de audio en la playlist → una pista de audio (mono o
  estéreo según el archivo) con sus clips; el audio se copia convertido a WAV
  mono a la frecuencia de la sesión en «Audio Files», junto a la salida. Esto
  solo con una plantilla que ya tenga un archivo de audio (Pro Tools escribe
  cada archivo nuevo copiando otro); la plantilla de trarin no lo tiene, así
  que con ella el audio de la playlist no pasa y se avisa.

Lo que no pasa se informa en 'avisos': plugins, el mezclador de FL Studio
(inserts, volumen y paneo), la automatización, el audio que no es WAV y el
estirado del audio. Los patrones que no están puestos en la playlist no pasan.
"""

import os
import re
from pathlib import Path

from .comun import ErrorComun, a_comun, aplicar, leer_comun, leer_nativo
from .protools import tiempo as T
from .protools.escritura import ErrorEscritura

PLANTILLA = Path(__file__).resolve().parent / "plantillas" / "pistas_48k.ptx"


class ErrorConversion(Exception):
    pass


def _nombre_libre(nombre, usados):
    base = (nombre or "Pista").strip() or "Pista"
    n, k = base, 2
    while n in usados:
        n, k = f"{base} {k}", k + 1
    usados.add(n)
    return n


def _ruta_audio(ruta, carpeta_origen):
    """La ruta de un archivo de audio de FL Studio en el disco, o None."""
    if not ruta:
        return None
    r = os.path.expandvars(str(ruta))
    for p in (Path(r), Path(carpeta_origen) / r, Path(carpeta_origen) / Path(r).name):
        if p.is_file():
            return p
    return None


def _armar(base, plantilla, salida, pistas, archivos, tempo, compases, marcadores):
    """Escribe 'salida' desde la plantilla: crea las pistas y quita las que traía."""
    modelos = [p["id"] for p in base["pistas"]]
    paso1 = dict(base)
    paso1["pistas"] = base["pistas"] + pistas
    paso1["archivos"] = base["archivos"] + archivos
    paso1["tempo"] = [{"tick": t["tick"], "bpm": t["bpm"]} for t in tempo]
    if compases:
        paso1["compases"] = [{k: c[k] for k in ("tick", "numerador", "denominador")} for c in compases]
    paso1["marcadores"] = base["marcadores"] + marcadores
    tmp = str(salida.with_name(f".{salida.stem}.trarin-{os.getpid()}.ptx"))     # en la misma carpeta que la salida
    if os.path.exists(tmp):
        os.unlink(tmp)
    try:
        try:
            aplicar(paso1, str(plantilla), tmp)
            paso2 = a_comun(leer_nativo(tmp))       # sin pasar por la caché: es un archivo temporal
            paso2["pistas"] = [p for p in paso2["pistas"] if p["id"] not in modelos]
            aplicar(paso2, tmp, str(salida))
        except (ErrorComun, ErrorEscritura) as e:
            if salida.exists():
                salida.unlink()
            raise ErrorConversion(str(e)) from e
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def midi_a_protools(mid, salida):
    """Un .mid a una sesión nueva de Pro Tools (48 kHz): tempo, compás y cada pista con
    notas como pista de instrumento vacía, con su nombre y un clip MIDI. Devuelve
    {'salida', 'pistas', 'avisos'}."""
    from . import midi_smf
    mid, salida = Path(mid), Path(salida)
    if salida.suffix.lower() != ".ptx":
        raise ErrorConversion("la salida debe ser una sesión de Pro Tools (.ptx)")
    if salida.exists():
        raise ErrorConversion(f"ya existe: {salida} (elija otro nombre)")
    try:
        m = midi_smf.leer(mid)
    except midi_smf.ErrorMidi as e:
        raise ErrorConversion(str(e)) from e
    base = leer_comun(str(PLANTILLA))
    usados = {p["id"] for p in base["pistas"]}

    def t(tick):
        return tick * T.TICKS_NEGRA // m["ppq"]
    con_notas = [p for p in m["pistas"] if p["notas"]]
    if not con_notas:
        raise ErrorConversion(f"{mid.name} no tiene notas")
    tempo = [{"tick": t(k), "bpm": v} for k, v in sorted(dict(m["tempo"]).items())] or [{"tick": 0, "bpm": 120.0}]
    if tempo[0]["tick"]:
        tempo.insert(0, {"tick": 0, "bpm": 120.0})
    compases = [{"tick": t(k), "numerador": n, "denominador": d}
                for k, (n, d) in sorted({k: (n, d) for k, n, d in m["compases"]}.items())]
    if not compases or compases[0]["tick"]:
        compases.insert(0, {"tick": 0, "numerador": 4, "denominador": 4})
    # los clips terminan juntos, al final de un compás
    fin = max(t(n[0] + n[1]) for p in con_notas for n in p["notas"])
    c = [x for x in compases if x["tick"] < fin][-1]
    barra = T.TICKS_NEGRA * 4 // c["denominador"] * c["numerador"]
    fin = c["tick"] + -(-(fin - c["tick"]) // barra) * barra
    pistas, avisos, curvas = [], [], []
    for k, p in enumerate(con_notas):
        nombre = _nombre_libre(p["nombre"] or f"MIDI {k + 1}", usados)
        pistas.append({"nombre": nombre, "tipo": "instrumento",
                       "clips": [{"tipo": "midi", "nombre": nombre, "tick": 0, "largo_ticks": fin,
                                  "notas": [{"tick": t(n[0]), "largo_ticks": max(t(n[1]), 1), "nota": n[2],
                                             "velocidad": n[3]} for n in p["notas"]]}]})
        if p["controles"]:
            curvas.append(nombre)
    if curvas:
        avisos.append("los controles (expresión, modulación, pitch…) no pasan a la sesión: " + ", ".join(curvas)
                      + "; para tenerlos, importar el .mid en Pro Tools")
    _armar(base, PLANTILLA, salida, pistas, [], tempo, compases, [])
    # lo escrito se relee nota por nota
    hay = {p["nombre"]: sorted((n["tick"], n["largo_ticks"], n["nota"], n["velocidad"]) for c in p["clips"] for n in c["notas"])
           for p in a_comun(leer_nativo(str(salida)))["pistas"]}
    mal = [p["nombre"] for p in pistas
           if hay.get(p["nombre"]) != sorted((n["tick"], n["largo_ticks"], n["nota"], n["velocidad"])
                                             for n in p["clips"][0]["notas"])]
    if mal:
        salida.unlink()
        raise ErrorConversion(f"la verificación falló, no se escribió (pistas: {', '.join(mal)})")
    return {"salida": str(salida), "pistas": [{"nombre": p["nombre"], "notas": len(p["clips"][0]["notas"])} for p in pistas],
            "avisos": avisos}


def a_protools(origen, salida, plantilla=None, audio_exportado=None):
    """Escribe en 'salida' (.ptx nueva) lo que hay en 'origen' (.flp). Devuelve
    {'salida', 'pistas', 'clips_midi', 'clips_audio', 'archivos', 'avisos'}.
    audio_exportado: carpeta con lo que FL Studio exportó de ese mismo proyecto con
    «Split mixer tracks» («…_Insert N.wav»); cada canal suma una pista de audio con
    el archivo de su insert, desde el inicio, además de su pista con el MIDI."""
    from . import audio
    origen, salida = Path(origen), Path(salida)
    plantilla = Path(plantilla) if plantilla else PLANTILLA
    if origen.suffix.lower() != ".flp":
        raise ErrorConversion("por ahora solo se convierte desde FL Studio (.flp)")
    if not origen.is_file():
        raise ErrorConversion(f"no existe {origen}")
    if salida.suffix.lower() != ".ptx":
        raise ErrorConversion("la salida debe ser una sesión de Pro Tools (.ptx)")
    if salida.exists():
        raise ErrorConversion(f"ya existe: {salida} (elija otro nombre)")
    if not plantilla.is_file():
        raise ErrorConversion(f"falta la plantilla {plantilla}")
    fl = leer_comun(str(origen))
    if fl["origen"]["daw"] != "flstudio":
        raise ErrorConversion(f"{origen.name} no es un proyecto de FL Studio")
    base = leer_comun(str(plantilla))
    fs = base["origen"].get("frecuencia_muestreo") or 48000
    mapa = T.MapaTempo(fl["tempo"])
    modelos = [p["id"] for p in base["pistas"]]
    # un archivo de audio nuevo se escribe copiando otro de la sesión: sin ninguno, el audio no pasa
    con_audio = bool(base["archivos"])
    sin_audio = 0
    usados = set(modelos)
    avisos, pistas, archivos = [], [], []
    por_ruta = {}                   # ruta de origen -> ids de los archivos mono convertidos
    nombres_audio, estirados = set(), set()
    carpeta_audio = salida.parent / "Audio Files"
    rutas_fl = {a["id"]: a.get("ruta") for a in fl["archivos"]}
    n_midi = n_audio = 0
    exportado, hechos = {}, set()
    if audio_exportado:
        carpeta = Path(audio_exportado)
        if not carpeta.is_dir():
            raise ErrorConversion(f"no existe la carpeta {carpeta}")
        for f in sorted(carpeta.glob("*.wav")):
            m = re.search(r"_Insert (\d+)$", f.stem)        # así nombra FL Studio 21 cada pista del mezclador
            if m:
                exportado[int(m.group(1))] = f
        if not exportado:
            raise ErrorConversion(f"en {carpeta} no hay archivos «…_Insert N.wav» (Export con «Split mixer tracks»)")

    def convertido(id_archivo, real=None):
        ruta = str(real) if real else rutas_fl.get(id_archivo)
        if ruta in por_ruta:
            return por_ruta[ruta]
        ids = None
        real = real or _ruta_audio(ruta, origen.parent)
        if real is None:
            avisos.append(f"audio que no está en el disco: {ruta}")
        else:
            try:
                can = audio.info(real)["canales"]
            except audio.ErrorAudio:
                avisos.append(f"audio que no es WAV, sin convertir: {real.name}")
            else:
                carpeta_audio.mkdir(parents=True, exist_ok=True)
                nombre = _nombre_libre(real.stem, nombres_audio)
                while any(d.exists() for d in audio.destinos(carpeta_audio / nombre, can, True)):
                    nombre = _nombre_libre(real.stem, nombres_audio)        # no pisar lo que ya hay
                try:
                    escritos = audio.convertir(real, carpeta_audio / nombre, frecuencia=fs, mono=True, nuevo=True)
                except audio.ErrorAudio as e:
                    raise ErrorConversion(f"{real.name}: {e}") from e
                ids = []
                for e in escritos:
                    ids.append(f"conv:{len(archivos)}")
                    archivos.append({"id": ids[-1], "ruta": str(e)})
        por_ruta[ruta] = ids
        return ids

    for p in fl["pistas"]:
        if p["tipo"] not in ("audio", "midi"):
            if p.get("efectos"):
                avisos.append(f"plugins del insert {p['nombre']!r}, sin pasar: "
                              + ", ".join(str(e.get("nombre")) for e in p["efectos"]))
            continue
        midi = [c for c in p["clips"] if c["tipo"] == "midi" and c.get("notas")]
        aud = [c for c in p["clips"] if c["tipo"] == "audio"]
        if not midi and not aud:
            continue
        if midi:
            clips = []
            for c in midi:
                # un clip cortado en la playlist solo toca las notas de su tramo
                desde, largo = int(c.get("desde_ticks") or 0), int(c["largo_ticks"])
                notas = [{"tick": int(n["tick"]) - desde,
                          "largo_ticks": max(min(int(n["largo_ticks"]), desde + largo - int(n["tick"])), 1),
                          "nota": int(n["nota"]), "velocidad": max(1, min(127, int(n["velocidad"])))}
                         for n in c["notas"]
                         if 0 <= int(n["nota"]) <= 127 and desde <= int(n["tick"]) < desde + largo]
                if notas:
                    clips.append({"tipo": "midi", "nombre": c.get("nombre"), "tick": int(c["tick"]),
                                  "largo_ticks": int(c["largo_ticks"]), "notas": notas})
            if clips:
                pistas.append({"nombre": _nombre_libre(p["nombre"], usados), "tipo": "instrumento", "clips": clips})
                n_midi += len(clips)
        if exportado:                   # el audio que exportó FL Studio para el insert de este canal
            ins = p["mezcla"].get("insert")
            f = exportado.get(ins)
            if f is None:
                avisos.append(f"{p['nombre']!r}: sin audio exportado para su insert ({ins}); FL Studio no exporta la pista "
                              "de un canal silenciado (mute)")
            elif not con_audio:
                sin_audio += 1
            elif ins not in hechos:
                hechos.add(ins)
                juntos = [x["nombre"] for x in fl["pistas"] if x["tipo"] in ("audio", "midi") and x["clips"]
                          and x["mezcla"].get("insert") == ins]
                ids = convertido(None, f)
                if ids and len(ids) <= 2:
                    total = audio.info(next(a["ruta"] for a in archivos if a["id"] == ids[0]))["muestras"]
                    nombre = f"{p['nombre']} audio" if len(juntos) == 1 else f"Insert {ins} audio"
                    if len(juntos) > 1:
                        avisos.append(f"el insert {ins} lleva varios canales juntos en un solo audio: "
                                      + ", ".join(map(str, juntos)))
                    pistas.append({"nombre": _nombre_libre(nombre, usados), "tipo": "audio", "canales": len(ids),
                                   "clips": [{"tipo": "audio", "nombre": nombre, "tick": 0, "muestra": 0,
                                              "archivo": ids[0], "desde_muestra": 0, "largo_muestras": total,
                                              **({"archivos_canales": ids} if len(ids) == 2 else {})}]})
                    n_audio += 1
        if aud and not con_audio:
            sin_audio += len(aud)
        elif aud:
            clips, canales = [], 1
            for c in aud:
                ids = convertido(c.get("archivo"))
                if not ids:
                    continue
                if len(ids) > 2:
                    avisos.append(f"audio con más de dos canales, sin pasar: {rutas_fl.get(c.get('archivo'))}")
                    continue
                canales = max(canales, len(ids))
                total = audio.info(next(a["ruta"] for a in archivos if a["id"] == ids[0]))["muestras"]
                inicio = T.segundos(c["tick"], mapa)
                dura = T.segundos(c["tick"] + c["largo_ticks"], mapa) - inicio
                desde = 0
                if c.get("hasta_ms"):                   # clip cortado: tramo del archivo, en milisegundos
                    desde = min(round(c["desde_ms"] / 1000 * fs), total - 1)
                    tramo = (c["hasta_ms"] - c["desde_ms"]) / 1000
                    if abs(tramo - dura) > 0.02 * max(dura, 0.05) and p["nombre"] not in estirados:
                        estirados.add(p["nombre"])
                        avisos.append(f"{p['nombre']!r}: el largo del clip no calza con su tramo del archivo "
                                      "(puede estar estirado en FL Studio); pasa sin estirar")
                clips.append({"tipo": "audio", "nombre": c.get("nombre"), "tick": int(c["tick"]),
                              "muestra": round(inicio * fs), "ids": ids, "desde_muestra": desde,
                              "largo_muestras": max(1, min(round(dura * fs), total - desde))})
            listos = []
            for c in clips:
                ids = c.pop("ids")
                if len(ids) != canales:         # archivo mono en una pista estéreo: el mismo en los dos lados
                    ids = ids * canales
                c["archivo"] = ids[0]
                if canales == 2:
                    c["archivos_canales"] = ids
                listos.append(c)
            if listos:
                pistas.append({"nombre": _nombre_libre(p["nombre"], usados), "tipo": "audio",
                               "canales": canales, "clips": listos})
                n_audio += len(listos)
    if sin_audio:
        avisos.append(f"{sin_audio} audios sin pasar: la plantilla no tiene un archivo de "
                      "audio que sirva de modelo")
    if not pistas:
        raise ErrorConversion(f"{origen.name}: no hay nada que pasar (sin notas ni audio en la playlist"
                              + ("; " + "; ".join(avisos) if avisos else "") + ")")
    avisos.append("no se pasan los plugins, el mezclador de FL Studio (inserts, volumen, paneo) ni la automatización")

    _armar(base, plantilla, salida, pistas, archivos, fl["tempo"], fl["compases"],
           [{"id": f"fl:{k}", "nombre": m.get("nombre") or f"Marcador {k + 1}", "tick": m["tick"]}
            for k, m in enumerate(fl["marcadores"])])
    return {"salida": str(salida), "frecuencia": fs,
            "pistas": [{"nombre": p["nombre"], "tipo": p["tipo"], "clips": len(p["clips"])} for p in pistas],
            "clips_midi": n_midi, "clips_audio": n_audio,
            "archivos": [a["ruta"] for a in archivos], "avisos": avisos}


# ------------------------------------------------- un insert del mezclador por canal

_SUENAN = ("sampler", "generador", "instrumento")
INSERTS = 125           # inserts del mezclador de FL Studio, sin el Master ni el «Current»


def repartir_inserts(origen, salida):
    """Copia de un .flp con cada canal que suena en un insert propio del mezclador,
    para exportar desde FL Studio un audio por canal («Split mixer tracks»). Se
    mueven a un insert libre los canales que van al Master o que comparten insert;
    el que ya está solo en el suyo no se toca. Un canal movido deja de pasar por los
    efectos del insert que tenía: sale seco. No toca 'origen'. Devuelve
    {'salida', 'canales': [{canal, nombre, antes, insert, movido}], 'avisos'}."""
    from .flstudio import escribir, leer
    from .flstudio.proyecto import E_INSERT, leer_eventos
    origen, salida = Path(origen), Path(salida)
    if origen.suffix.lower() != ".flp" or salida.suffix.lower() != ".flp":
        raise ErrorConversion("origen y salida deben ser proyectos de FL Studio (.flp)")
    if salida.exists():
        raise ErrorConversion(f"ya existe: {salida} (elija otro nombre)")
    n = leer(str(origen))
    en_archivo = sum(1 for i, _ in leer_eventos(origen.read_bytes())[1] if i == E_INSERT)
    tope = min(INSERTS, en_archivo - 2)
    suenan = [c for c in n["canales"] if c.get("tipo") in _SUENAN]
    por_insert = {}
    for c in suenan:
        por_insert.setdefault(c.get("insert"), []).append(c)
    ocupados = {m["numero"] for m in n["mezcla"]}
    libres = [k for k in range(1, tope + 1) if k not in ocupados]
    filas, avisos, con_efectos = [], [], {}
    efectos = {m["numero"]: [e.get("nombre") or e.get("plugin") for e in m["efectos"]] for m in n["mezcla"]}
    for c in suenan:
        antes = c.get("insert")
        solo = antes is not None and antes > 0 and len(por_insert[antes]) == 1
        if not solo:
            if not libres:
                raise ErrorConversion(f"no quedan inserts libres en el mezclador ({tope}) para repartir "
                                      f"{len(suenan)} canales")
            c["insert"] = libres.pop(0)
            if efectos.get(antes):
                con_efectos.setdefault(antes, []).append(c.get("nombre"))
        filas.append({"canal": c["indice"], "nombre": c.get("nombre"), "antes": antes, "insert": c["insert"],
                      "movido": not solo})
    if not any(f["movido"] for f in filas):
        raise ErrorConversion(f"{origen.name}: cada canal ya tiene su insert; no hay nada que repartir")
    for num, nombres in con_efectos.items():
        avisos.append(f"salen sin los efectos del insert {num} ({', '.join(map(str, efectos[num]))}): "
                      + ", ".join(map(str, nombres)))
    for f in filas:
        if not f["movido"] and efectos.get(f["antes"]):
            avisos.append(f"{f['nombre']!r} sigue solo en el insert {f['antes']} y sale con sus efectos "
                          f"({', '.join(map(str, efectos[f['antes']]))})")
    escribir(n, str(origen), str(salida))
    quedo = {c["indice"]: c.get("insert") for c in leer(str(salida))["canales"]}
    mal = [f["nombre"] for f in filas if quedo.get(f["canal"]) != f["insert"]]
    if mal or len({f["insert"] for f in filas}) != len(filas):
        salida.unlink()
        raise ErrorConversion(f"la verificación falló, no se escribió (canales: {mal})")
    return {"salida": str(salida), "canales": filas, "avisos": avisos}
