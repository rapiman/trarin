"""Un .mid hecho sonido (MP3 o WAV) con instrumentos genéricos, para oír una idea
sin abrir un DAW. Usa FluidSynth y un banco General MIDI (.sf2), que no vienen con
trarin:

- el programa: TRARIN_FLUIDSYNTH, el PATH o la carpeta de sonidos;
- el banco: TRARIN_BANCO o el .sf2 más grande de la carpeta de sonidos
  (~/.trarin/sonidos) o de /usr/share/sounds/sf2.

El instrumento, el volumen y el paneo de cada pista salen de la receta que
`componer` deja junto al .mid ('instrumento', 'db', 'paneo'). El .mid no se toca:
esos datos se le agregan a una copia temporal."""

import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from . import midi_smf

FRECUENCIA = 48000
MAXIMO_S = 600
PERCUSION = 10
INSTRUMENTOS = {
    "piano": 0, "piano electrico": 4, "clavecin": 6, "celesta": 8, "caja de musica": 10, "vibrafono": 11, "marimba": 12,
    "xilofono": 13, "campanas": 14, "organo": 19, "acordeon": 21, "armonica": 22, "bandoneon": 23,
    "guitarra": 24, "guitarra acustica": 25, "guitarra electrica": 27, "guitarra distorsionada": 30,
    "contrabajo": 32, "bajo": 33, "bajo electrico": 33, "bajo sintetizado": 38,
    "violin": 40, "viola": 41, "violonchelo": 42, "pizzicato": 45, "arpa": 46, "timbales": 47, "cuerdas": 48,
    "coro": 52, "voz": 53, "trompeta": 56, "trombon": 57, "tuba": 58, "corno": 60, "bronces": 61,
    "saxo": 65, "oboe": 68, "fagot": 70, "clarinete": 71, "flautin": 72, "flauta": 73, "flauta dulce": 74,
    "flauta de pan": 75, "zampona": 75, "botella soplada": 76, "silbido": 78, "ocarina": 79,
    "sintetizador": 81, "colchon": 89, "sitar": 104, "banjo": 105, "kalimba": 108, "gaita": 109,
}


class ErrorSonidos(ValueError):
    pass


def _simple(t):
    return str(t).strip().lower().translate(str.maketrans("áéíóúüñ", "aeiouun"))


def numero_instrumento(x, donde="instrumento"):
    """El número General MIDI (0 a 127) de un nombre o de un número."""
    if isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 127:
        return x
    if isinstance(x, str) and _simple(x) in INSTRUMENTOS:
        return INSTRUMENTOS[_simple(x)]
    raise ErrorSonidos(f"{donde}: no se reconoce el instrumento {x!r} (un número de 0 a 127 o: {', '.join(INSTRUMENTOS)})")


def revisar_sonido(p, donde):
    """Comprueba 'instrumento', 'db' y 'paneo' de una pista."""
    if "instrumento" in p:
        numero_instrumento(p["instrumento"], donde)
    for k, a, b in (("db", -60, 4), ("paneo", -100, 100)):
        v = p.get(k, 0)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not a <= v <= b:
            raise ErrorSonidos(f"{donde}: '{k}' va de {a} a {b}")


def carpeta():
    return Path.home() / ".trarin" / "sonidos"


def programa():
    fijo = os.environ.get("TRARIN_FLUIDSYNTH")
    if fijo:
        if not Path(fijo).is_file():
            raise ErrorSonidos(f"TRARIN_FLUIDSYNTH apunta a {fijo}, que no existe")
        return fijo
    nombre = "fluidsynth.exe" if os.name == "nt" else "fluidsynth"
    hallado = shutil.which("fluidsynth") or next((str(x) for x in sorted(carpeta().rglob(nombre)) if x.is_file()), None)
    if not hallado:
        raise ErrorSonidos(f"falta FluidSynth: instalarlo (fluidsynth.org) o dejarlo descomprimido en {carpeta()}")
    return hallado


def banco():
    fijo = os.environ.get("TRARIN_BANCO")
    if fijo:
        if not Path(fijo).is_file():
            raise ErrorSonidos(f"TRARIN_BANCO apunta a {fijo}, que no existe")
        return fijo
    for c in (carpeta(), Path("/usr/share/sounds/sf2")):
        hay = [x for x in c.glob("*.sf2") if x.is_file()]
        if hay:
            return str(max(hay, key=lambda x: x.stat().st_size))
    raise ErrorSonidos(f"falta un banco de sonidos General MIDI (.sf2) en {carpeta()}")


def _de_la_receta(mid):
    """{pista: {'instrumento', 'db', 'paneo'}} de la receta que está junto al .mid, si está."""
    try:
        r = json.loads(Path(mid).with_suffix(".json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if not isinstance(r, dict) or not isinstance(r.get("pistas"), list):
        return {}
    return {str(p.get("nombre") or f"Pista {i + 1}"): {k: p[k] for k in ("instrumento", "db", "paneo") if k in p}
            for i, p in enumerate(r["pistas"]) if isinstance(p, dict)}


def preparar(mid, pistas=None):
    """(bytes de la copia con sus instrumentos, lo que toca cada pista, avisos)."""
    leido = midi_smf.leer(mid)
    con_notas = [p for p in leido["pistas"] if p["notas"]]
    if not con_notas:
        raise ErrorSonidos(f"{mid} no tiene notas")
    pedido = {k: dict(v) for k, v in _de_la_receta(mid).items()}
    nombres = {p["nombre"] for p in con_notas}
    for k, v in (pistas or {}).items():
        if k not in nombres:
            raise ErrorSonidos(f"no hay una pista {k!r} con notas (hay: {', '.join(sorted(nombres))})")
        if not isinstance(v, dict) or set(v) - {"instrumento", "db", "paneo"}:
            raise ErrorSonidos(f"{k}: se esperaba un objeto con 'instrumento', 'db' o 'paneo'")
        pedido.setdefault(k, {}).update(v)

    eventos, avisos, tocan, de_canal = b"", [], [], {}
    for p in con_notas:
        x = pedido.get(p["nombre"], {})
        revisar_sonido(x, p["nombre"])
        canales = sorted({n[4] for n in p["notas"]})
        for c in canales:
            if c in de_canal and x and x != de_canal[c][1]:
                avisos.append(f"{p['nombre']} va por el mismo canal que {de_canal[c][0]}: suena con lo de esa pista")
                continue
            de_canal.setdefault(c, (p["nombre"], x))
            if "instrumento" in x:
                if c == PERCUSION - 1:
                    avisos.append(f"{p['nombre']}: va por el canal 10, que es percusión; no se le cambia el instrumento")
                else:
                    eventos += bytes([0, 0xC0 | c, numero_instrumento(x["instrumento"])])
            if "db" in x:                                   # el volumen MIDI es cuadrático; 100 es el normal
                eventos += bytes([0, 0xB0 | c, 7, max(0, min(127, round(100 * 10 ** (x["db"] / 40))))])
            if "paneo" in x:
                eventos += bytes([0, 0xB0 | c, 10, max(0, min(127, round(64 + x["paneo"] * 0.635)))])
        tocan.append({"pista": p["nombre"], "suena": "percusión" if canales == [PERCUSION - 1]
                      else x.get("instrumento", "piano, si el archivo no dice otro")})

    # una pista más, antes que las demás: así rige desde la primera nota
    b = Path(mid).read_bytes()
    fin = 8 + struct.unpack(">I", b[4:8])[0]
    eventos += b"\x00\xff\x2f\x00"
    cabeza = b[:8] + struct.pack(">HH", 1, struct.unpack(">H", b[10:12])[0] + 1) + b[12:fin]
    return cabeza + b"MTrk" + struct.pack(">I", len(eventos)) + eventos + b[fin:], tocan, avisos


def duracion(leido):
    """Segundos hasta el final de la última nota."""
    fin = max((n[0] + n[1] for p in leido["pistas"] for n in p["notas"]), default=0)
    tempo = sorted(leido["tempo"]) or [(0, 120.0)]
    if tempo[0][0] > 0:
        tempo.insert(0, (0, 120.0))
    s = 0.0
    for (t, bpm), sig in zip(tempo, [x[0] for x in tempo[1:]] + [fin]):
        s += max(0, min(sig, fin) - t) / leido["ppq"] * 60 / bpm
    return s


def destino(mid, salida=""):
    """La ruta del audio, ya revisada."""
    p = Path(salida) if salida else Path(mid).with_suffix(".mp3")
    if p.suffix.lower() not in (".mp3", ".wav"):
        raise ErrorSonidos("la salida es un .mp3 o un .wav")
    if p.exists():
        raise ErrorSonidos(f"{p} ya existe: elija otro nombre")
    return p


def sonar(mid, salida="", pistas=None, kbps=192):
    """Escribe el audio nuevo (por omisión <mid>.mp3), con el pico en −1 dB."""
    from . import audio
    from .archivos import escribir_bytes
    from .escucha import _codificador_mp3
    np = audio._np()
    p = destino(mid, salida)
    enc = _codificador_mp3(FRECUENCIA, kbps) if p.suffix.lower() == ".mp3" else None     # si falta, avisa antes
    prog, sf2 = programa(), banco()
    datos, tocan, avisos = preparar(mid, pistas)
    largo = duracion(midi_smf.leer(mid))
    if largo > MAXIMO_S:
        raise ErrorSonidos(f"dura {largo:.0f} s; el máximo es {MAXIMO_S}")
    with tempfile.TemporaryDirectory(prefix="trarin_midi_") as tmp:
        m, w = Path(tmp) / "a.mid", Path(tmp) / "a.wav"
        m.write_bytes(datos)
        try:
            r = subprocess.run([prog, "-ni", "-q", "-g", "0.2", "-r", str(FRECUENCIA), "-O", "s24", "-T", "wav", "-F", str(w),
                                sf2, str(m)], capture_output=True, text=True, errors="replace", timeout=50,
                               stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as e:
            raise ErrorSonidos("FluidSynth tardó más de 50 s y se detuvo") from e
        if r.returncode or not w.exists():
            raise ErrorSonidos("FluidSynth falló: " + ((r.stderr or r.stdout).strip().splitlines() or ["sin mensaje"])[-1])
        x, _ = audio.leer(w)
    pico = float(np.abs(x).max()) if len(x) else 0.0
    if pico < 1e-4:
        raise ErrorSonidos("el resultado quedó en silencio: revisar el banco de sonidos")
    x *= 10 ** (-1 / 20) / pico
    if enc:
        y = np.round(np.clip(x, -1, 1) * 32767).astype("<i2")
        escribir_bytes(p, bytes(enc.encode(y.tobytes())) + bytes(enc.flush()))
    else:
        audio.escribir(p, x, FRECUENCIA, 24)
    return {"audio": str(p), "segundos": round(len(x) / FRECUENCIA, 1), "banco": Path(sf2).name, "pistas": tocan,
            "avisos": avisos}
