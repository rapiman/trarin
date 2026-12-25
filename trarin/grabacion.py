"""Grabar desde un micrófono o cualquier entrada de la interfaz de audio, un WAV
por entrada, midiendo mientras se graba (nivel, saturación, golpes), con
metrónomo, cuenta previa y un audio de referencia opcionales.

Requiere numpy y sounddevice (pip install "trarin[grabar]"). Siempre escribe
archivos nuevos (nombre_toma1.wav, nombre_toma2.wav…) y los deja válidos aunque
la grabación se corte a la mitad.

Con metrónomo, el archivo parte en el primer tiempo después de la cuenta; con
referencia, donde ella empieza a sonar. Ese punto se corrige con la latencia que informa el sistema más un ajuste propio
(ajuste_ms o TRARIN_AJUSTE_MS). En Windows, por ASIO la latencia es siempre la
misma; por WASAPI cambia unos 15 ms de una toma a otra [medido con una interfaz
MOTU, 2026-12], así que ahí la partida es solo aproximada."""

import json
import os
import queue
import re
import time
import wave
from pathlib import Path

from . import audio
from .audio import ErrorAudio, _np

MAXIMO_S = 3 * 3600
SATURADA = 0.999


class ErrorGrabacion(ErrorAudio):
    pass


def _sd():
    if os.name == "nt":
        os.environ.setdefault("SD_ENABLE_ASIO", "1")          # hay que pedirlo antes de importar
    try:
        import sounddevice
    except ImportError as e:
        raise ErrorGrabacion('se necesita sounddevice: pip install "trarin[grabar]"') from e
    except OSError as e:                            # Linux sin la biblioteca PortAudio
        raise ErrorGrabacion(f"sounddevice no encontró PortAudio: {e}") from e
    return sounddevice


def _db(x):
    np = _np()
    return round(float(20 * np.log10(max(float(x), 1e-9))), 1)


# ------------------------------------------------------------------ interfaces

def _sistema(sd, texto="", salida=""):
    """Índice del sistema de audio a usar. En Windows, ASIO si una interfaz con
    ese nombre lo tiene (y el sonido sale por la misma); si no, WASAPI. En los
    demás, el normal."""
    apis = sd.query_hostapis()
    for i, a in enumerate(apis):
        if texto and "ASIO" in a["name"] and (not salida or salida.casefold() == texto.casefold()):
            if any(d["hostapi"] == i and d["max_input_channels"] > 0 and texto.casefold() in d["name"].casefold()
                   for d in sd.query_devices()):
                return i
    for i, a in enumerate(apis):
        if "WASAPI" in a["name"]:
            return i
    return max(int(sd.default.hostapi), 0)


def interfaces(sd=None):
    """{'entradas': [...], 'salidas': [...]} con nombre, canales y frecuencia de cada una."""
    sd = sd or _sd()
    s = _sistema(sd)
    apis = sd.query_hostapis()
    out = {"entradas": [], "salidas": []}
    for i, d in enumerate(sd.query_devices()):
        api = apis[d["hostapi"]]
        if d["hostapi"] != s and "ASIO" not in api["name"]:
            continue
        for lista, campo, normal in (("entradas", "max_input_channels", "default_input_device"),
                                     ("salidas", "max_output_channels", "default_output_device")):
            if d[campo] > 0:
                out[lista].append({"nombre": d["name"], "canales": d[campo], "frecuencia": int(d["default_samplerate"]),
                                   "sistema": api["name"], "del_sistema": d["hostapi"] == s and i == api[normal]})
    return out


def _elegir(sd, s, texto, sentido):
    """(índice, datos) de la interfaz cuyo nombre contiene 'texto' (la de más
    canales si hay varias) o, sin texto, la que el sistema usa normalmente."""
    campo = f"max_{sentido}_channels"
    hay = [(i, d) for i, d in enumerate(sd.query_devices()) if d["hostapi"] == s and d[campo] > 0]
    que = "entrada" if sentido == "input" else "salida"
    if texto:
        hallados = [x for x in hay if texto.casefold() in x[1]["name"].casefold()]
        if not hallados:
            raise ErrorGrabacion(f"no hay una interfaz de {que} con «{texto}» en el nombre; hay: "
                                 + (", ".join(d["name"] for _, d in hay) or "ninguna"))
        return max(hallados, key=lambda x: x[1][campo])
    normal = sd.query_hostapis()[s][f"default_{sentido}_device"]
    for x in hay:
        if x[0] == normal:
            return x
    raise ErrorGrabacion(f"el sistema no tiene una {que} de audio")


# ------------------------------------------------------------------ dónde y con qué nombre

def carpeta_tomas(carpeta="", proyecto=""):
    """La carpeta pedida; si no, trarin/tomas junto al proyecto (una sesión o su
    carpeta); si no, la general: TRARIN_TOMAS o ~/.trarin/tomas."""
    if carpeta:
        return Path(carpeta)
    if proyecto:
        p = Path(proyecto)
        return (p if p.is_dir() else p.parent) / "trarin" / "tomas"
    general = os.environ.get("TRARIN_TOMAS")
    return Path(general) if general else Path.home() / ".trarin" / "tomas"


def _limpio(nombre):
    n = re.sub(r"[^\w\-]+", "_", str(nombre)).strip("_")
    if not n:
        raise ErrorGrabacion(f"nombre no válido: {nombre!r}")
    return n


def rutas_toma(carpeta, nombre, entradas, nombres=None):
    """Las rutas de la próxima toma libre, una por entrada."""
    if not entradas or len(set(entradas)) != len(entradas) or min(entradas) < 1:
        raise ErrorGrabacion("'entradas' lleva números desde 1, sin repetir")
    if nombres and len(nombres) != len(entradas):
        raise ErrorGrabacion("'nombres' lleva un nombre por cada entrada")
    base = _limpio(nombre)
    if nombres:
        sufijos = ["_" + _limpio(n) for n in nombres]
        if len({s.casefold() for s in sufijos}) != len(sufijos):
            raise ErrorGrabacion("hay nombres repetidos")
    else:
        sufijos = [""] if len(entradas) == 1 else [f"_entrada{e}" for e in entradas]
    toma = 1
    while True:
        rutas = [Path(carpeta) / f"{base}_toma{toma}{s}.wav" for s in sufijos]
        if not any(r.exists() for r in rutas):
            return rutas
        toma += 1


# ------------------------------------------------------------------ metrónomo

class Metronomo:
    """Clics de un compás «4/4», «3/4», «6/8»… El bpm cuenta los tiempos que
    dice el compás (en 6/8, corcheas); el primero de cada compás suena más agudo."""

    def __init__(self, frecuencia, bpm, compas="4/4", volumen_db=-18.0):
        np = _np()
        m = re.fullmatch(r"\s*(\d{1,2})\s*/\s*(1|2|4|8|16)\s*", str(compas))
        if not m or int(m.group(1)) < 1:
            raise ErrorGrabacion(f"compás no válido: {compas!r} (p. ej. 4/4, 3/4, 6/8)")
        if not 20 <= bpm <= 400:
            raise ErrorGrabacion("el bpm va de 20 a 400")
        self.tiempos, self.bpm, self.fs = int(m.group(1)), float(bpm), frecuencia
        self.largo = 60.0 / bpm * frecuencia                    # muestras por tiempo, sin redondear
        t = np.arange(int(0.03 * frecuencia)) / frecuencia
        nivel = 10 ** (min(volumen_db, 0.0) / 20)
        self.clics = [nivel * np.sin(2 * np.pi * hz * t) * np.exp(-t / 0.006) for hz in (1800.0, 1200.0)]

    def muestras(self, compases):
        return round(compases * self.tiempos * self.largo)

    def bloque(self, desde, n, hasta=None):
        """La señal del clic entre las muestras desde y desde+n (sin clics desde 'hasta')."""
        np = _np()
        out = np.zeros(n)
        largo = len(self.clics[0])
        k = max(int((desde - largo) // self.largo), 0)
        while True:
            pos = round(k * self.largo)
            if pos >= desde + n or (hasta is not None and pos >= hasta):
                return out
            a, b = max(pos, desde), min(pos + largo, desde + n)
            if b > a:
                out[a - desde:b - desde] += self.clics[0 if k % self.tiempos == 0 else 1][a - pos:b - pos]
            k += 1


def leer_capas(capas):
    """Las capas como lista de {'archivo', 'db': 0, 'paneo': 0, 'desde_s': 0,
    'callada': False}. Acepta esa lista, o la receta .json que deja una mezcla (sus
    rutas relativas se cuentan desde la carpeta de la receta)."""
    carpeta = None
    if isinstance(capas, (str, Path)):
        carpeta = Path(capas).parent
        try:
            capas = json.loads(Path(capas).read_text(encoding="utf-8"))["capas"]
        except (ValueError, KeyError, TypeError) as e:
            raise ErrorGrabacion("la receta no es un JSON con «capas»") from e
    out = []
    for c in capas:
        if not isinstance(c, dict) or not c.get("archivo"):
            raise ErrorGrabacion("cada capa lleva al menos 'archivo'")
        sobra = set(c) - {"archivo", "db", "paneo", "desde_s", "callada"}
        if sobra:
            raise ErrorGrabacion(f"no se reconoce en una capa: {', '.join(sorted(sobra))}")
        x = {"archivo": str(c["archivo"]), "db": float(c.get("db") or 0), "paneo": float(c.get("paneo") or 0),
             "desde_s": float(c.get("desde_s") or 0), "callada": bool(c.get("callada"))}
        if carpeta is not None and not Path(x["archivo"]).is_absolute():
            x["archivo"] = str(carpeta / x["archivo"])
        if not -100 <= x["paneo"] <= 100 or x["db"] > 12 or x["desde_s"] < 0:
            raise ErrorGrabacion("capa: paneo de -100 (izquierda) a 100 (derecha), db hasta 12 y desde_s desde 0")
        out.append(x)
    if not any(not x["callada"] for x in out):
        raise ErrorGrabacion("no hay ninguna capa que suene")
    return out


def sumar_capas(capas, frecuencia, maximo_s=None):
    """La mezcla en estéreo (muestras, 2) de las capas que suenan, todas desde el
    mismo inicio. El paneo baja el lado contrario; al centro no cambia el nivel."""
    np = _np()
    partes = []
    for c in capas:
        if c["callada"]:
            continue
        i = audio.info(c["archivo"])
        desde = round(c["desde_s"] * i["frecuencia"])
        if desde >= i["muestras"]:
            raise ErrorGrabacion(f"{Path(c['archivo']).name} dura {i['muestras'] / i['frecuencia']:.1f} s; se pidió "
                                 f"desde {c['desde_s']:g} s")
        x, _ = audio.leer(c["archivo"], desde, None if maximo_s is None else int(maximo_s * i["frecuencia"]) + 1)
        x = x[:, :2] if x.shape[1] > 1 else np.repeat(x, 2, axis=1)
        x = np.asarray(audio.remuestrear(x, i["frecuencia"], frecuencia))
        p, g = c["paneo"] / 100, 10 ** (c["db"] / 20)
        partes.append(x * np.array([g * min(1, 1 - p), g * min(1, 1 + p)]))
    out = np.zeros((max(len(x) for x in partes), 2))
    for x in partes:
        out[:len(x)] += x
    return out


class Referencia:
    """Lo que suena mientras se graba: una o más capas, a la frecuencia de la toma."""

    def __init__(self, capas, frecuencia, maximo_s=600.0):
        np = _np()
        self.capas = leer_capas(capas)
        self.x = sumar_capas(self.capas, frecuencia, maximo_s).astype(np.float32)
        self.segundos = len(self.x) / frecuencia

    def sumar(self, salida, desde, canales):
        """Suma en 'salida' (cuadros, canales) lo que toca desde la muestra 'desde'
        (negativa durante la cuenta). Por una sola salida suena en mono."""
        a, b = max(desde, 0), min(desde + len(salida), len(self.x))
        if b <= a:
            return
        t = self.x[a:b]
        if len(canales) == 1:
            t = t.mean(axis=1, keepdims=True)
        for k, c in enumerate(canales):
            salida[a - desde:b - desde, c] += t[:, k % t.shape[1]]


# ------------------------------------------------------------------ medir mientras se graba

class Golpes:
    """Detecta golpes a medida que llega el audio: subidas de más de 9 dB sobre
    los 40 ms anteriores, a 80 ms o más del golpe previo. Precisión: 5 ms."""

    def __init__(self, frecuencia, umbral_db=-40.0):
        np = _np()
        self.paso, self.fs, self.umbral = max(frecuencia // 200, 1), frecuencia, umbral_db
        self.resto, self.env, self.golpes = np.zeros(0), [], []
        self.mirado, self.ultimo = 1, -99

    def sumar(self, x, fin=False):
        np = _np()
        x = np.concatenate([self.resto, x])
        n = len(x) // self.paso
        self.resto = x[n * self.paso:]
        if n:
            e = np.abs(x[:n * self.paso]).reshape(n, self.paso).max(axis=1)
            self.env.extend((20 * np.log10(e + 1e-9)).tolist())
        tope = len(self.env) if fin else len(self.env) - 10     # espera el máximo del golpe
        while self.mirado < tope:
            i, env = self.mirado, self.env
            if env[i] > self.umbral and i - self.ultimo >= 16:
                antes = env[max(0, i - 8):i]
                if env[i] - sum(antes) / len(antes) > 9:
                    self.golpes.append((round(i * self.paso / self.fs, 3), round(max(env[i:i + 10]), 1)))
                    self.ultimo = i
            self.mirado += 1


def consejo(pico_db, saturadas):
    """Qué hacer con la ganancia de entrada, para dejar los golpes fuertes entre −10 y −6 dB."""
    if saturadas:
        return "satura: bajar la ganancia de entrada unos 8 dB y repetir"
    if pico_db > -3:
        return f"al límite: bajar la ganancia unos {round(pico_db + 8)} dB"
    if pico_db < -60:
        return "casi no llega señal: revisar el número de entrada, el cable, los 48 V y la ganancia"
    if pico_db < -18:
        return f"baja: se puede subir la ganancia unos {round(-10 - pico_db)} dB"
    return "nivel bien"


def _contra_grilla(golpes, met):
    """Cuánto se adelantan (−) o atrasan (+) los golpes del medio tiempo más cercano, en ms."""
    np = _np()
    if len(golpes) < 4:
        return None
    paso = 60.0 / met.bpm / 2
    d = np.array([(t - round(t / paso) * paso) * 1000 for t, _ in golpes])
    medio = float(np.median(d))
    return {"desfase_ms": round(medio), "dispersion_ms": round(float(np.median(np.abs(d - medio)))),
            "nota": "aproximado: el desfase incluye el error de la latencia informada por el sistema"}


class _Pista:
    def __init__(self, entrada, nombre, ruta, frecuencia, bits):
        self.entrada, self.nombre, self.ruta, self.fs, self.bits = entrada, nombre, ruta, frecuencia, bits
        self.f = open(ruta, "xb")                               # nunca pisa una toma
        self.w = wave.open(self.f, "wb")
        self.w.setnchannels(1)
        self.w.setsampwidth(bits // 8)
        self.w.setframerate(frecuencia)
        self.golpes, self.trozos = Golpes(frecuencia), []
        self.pico, self.saturadas, self.satura_en, self.contados, self.muestras = 0.0, 0, [], 0, 0

    def sumar(self, x):
        np = _np()
        if self.bits == 24:
            crudo = x.astype("<i4").view(np.uint8).reshape(-1, 4)[:, 1:].tobytes()
        else:
            crudo = (x >> 16).astype("<i2").tobytes() if self.bits == 16 else x.astype("<i4").tobytes()
        self.w.writeframes(crudo)                               # deja al día el largo en la cabecera
        self.trozos.append(x / 2.0 ** 31)
        self.muestras += len(x)

    def informe(self, fin=False):
        """Mide lo que llegó desde el informe anterior; devuelve su texto."""
        np = _np()
        if not self.trozos:
            if fin:
                self.golpes.sumar(np.zeros(0), True)
            return ""
        y = np.concatenate(self.trozos)
        self.trozos = []
        pico, sat = float(np.abs(y).max()), int((np.abs(y) >= SATURADA).sum())
        self.pico = max(self.pico, pico)
        if sat:
            self.saturadas += sat
            self.satura_en.append(round((self.muestras - len(y) + int(np.argmax(np.abs(y) >= SATURADA))) / self.fs, 2))
        self.golpes.sumar(y, fin)
        nuevos = len(self.golpes.golpes) - self.contados
        self.contados = len(self.golpes.golpes)
        return (f"{self.nombre}: pico {_db(pico)} dB, rms {_db(np.sqrt((y ** 2).mean()))} dB"
                + (f", golpes {nuevos}" if nuevos else "") + (" ¡SATURA!" if sat else ""))

    def cerrar(self):
        self.w.close()
        self.f.close()

    def resultado(self, met):
        g = self.golpes.golpes
        r = {"entrada": self.entrada, "nombre": self.nombre, "archivo": str(self.ruta),
             "segundos": round(self.muestras / self.fs, 2), "pico_db": _db(self.pico),
             "muestras_saturadas": self.saturadas, "satura_en_s": self.satura_en[:20], "golpes": len(g),
             "golpes_s_y_pico_db": [list(x) for x in g[:80]], "consejo": consejo(_db(self.pico), self.saturadas)}
        grilla = _contra_grilla(g, met) if met else None
        if grilla:
            r["contra_metronomo"] = grilla
        return r


# ------------------------------------------------------------------ grabar

def grabar(rutas, entradas, nombres=None, interfaz="", frecuencia=48000, bits=24, maximo_s=600.0, espera_s=3.0,
           metronomo=None, parar=None, registro=print, sd=None, referencia=None, salidas=None, interfaz_salida="",
           ajuste_ms=None):
    """Graba las entradas pedidas (desde 1) en 'rutas' hasta que parar() sea
    cierto o se cumpla maximo_s.

    metronomo: {'bpm', 'compas': '4/4', 'cuenta': compases de cuenta previa (1),
    'solo_cuenta': callar al empezar a grabar, 'volumen_db': -18}.
    referencia: las capas que suenan (ver leer_capas), desde que parte la toma,
    después de la cuenta si la hay. salidas ([1, 2]) e
    interfaz_salida (la misma de la entrada): por dónde suenan los dos.
    ajuste_ms: se suma a la latencia informada (por omisión TRARIN_AJUSTE_MS o 0);
    positivo si la toma queda atrasada."""
    np = _np()
    if bits not in (16, 24, 32):
        raise ErrorGrabacion("bits: 16, 24 o 32")
    if not 0 < maximo_s <= MAXIMO_S:
        raise ErrorGrabacion(f"el máximo va de 0 a {MAXIMO_S} segundos")
    if len(rutas) != len(entradas):
        raise ErrorGrabacion("se necesita una ruta por entrada")
    sd = sd or _sd()
    parar = parar or (lambda: False)
    if ajuste_ms is None:
        try:
            ajuste_ms = float(os.environ.get("TRARIN_AJUSTE_MS") or 0)
        except ValueError as e:
            raise ErrorGrabacion("TRARIN_AJUSTE_MS tiene que ser un número de milisegundos") from e
    if not -500 <= ajuste_ms <= 500:
        raise ErrorGrabacion("el ajuste va de -500 a 500 ms")
    sistema = _sistema(sd, interfaz, interfaz_salida)
    i_ent, d_ent = _elegir(sd, sistema, interfaz, "input")
    canales = d_ent["max_input_channels"]
    if max(entradas) > canales:
        raise ErrorGrabacion(f"{d_ent['name']} tiene {canales} entradas; se pidió la {max(entradas)}")

    met, ref, cuenta, callar, i_sal, sal_canales, canales_clic = None, None, 0, None, None, 0, []
    if metronomo:
        met = Metronomo(frecuencia, metronomo["bpm"], metronomo.get("compas") or "4/4",
                        metronomo.get("volumen_db", -18.0))
        cuenta = met.muestras(max(int(metronomo.get("cuenta", 1)), 0))
        callar = cuenta if metronomo.get("solo_cuenta") else None
    if referencia:
        ref = Referencia(referencia, frecuencia, maximo_s)
    suena = bool(met or ref)
    if suena:
        i_sal, d_sal = _elegir(sd, sistema, interfaz_salida or interfaz, "output")
        sal_canales = d_sal["max_output_channels"]
        canales_clic = [c - 1 for c in (salidas or [1, 2])]
        if min(canales_clic) < 0 or max(canales_clic) >= sal_canales:
            raise ErrorGrabacion(f"{d_sal['name']} tiene {sal_canales} salidas; no están todas las pedidas")

    cola, cortes, sonado, desfase = queue.Queue(), [], [0], []

    def recibir(datos, cuadros, tiempo, estado):
        if estado:
            cortes.append(str(estado))
        cola.put(datos.copy())

    def recibir_y_sonar(datos, salida, cuadros, tiempo, estado):
        if not desfase:                                         # del clic que sale a lo que entra
            desfase.append(tiempo.outputBufferDacTime - tiempo.inputBufferAdcTime)
        salida.fill(0)
        if met:
            clic = met.bloque(sonado[0], cuadros, callar)
            for c in canales_clic:
                salida[:, c] = clic
        if ref:
            ref.sumar(salida, sonado[0] - cuenta, canales_clic)
            np.clip(salida, -1.0, 1.0, out=salida)
        sonado[0] += cuadros
        recibir(datos, cuadros, tiempo, estado)

    if espera_s > 0:
        registro(f"preparando: parte en {espera_s:g} s")
        limite = time.time() + espera_s
        while time.time() < limite and not parar():
            time.sleep(0.05)
    try:
        if suena:
            flujo = sd.Stream(device=(i_ent, i_sal), channels=(canales, sal_canales), samplerate=frecuencia,
                              dtype=("int32", "float32"), callback=recibir_y_sonar)
        else:
            flujo = sd.InputStream(device=i_ent, channels=canales, samplerate=frecuencia, dtype="int32",
                                   callback=recibir)
    except Exception as e:
        asio = "ASIO" in sd.query_hostapis()[sistema]["name"]
        tiene = "" if asio else f"El sistema la tiene a {int(d_ent['default_samplerate'])} Hz. "
        raise ErrorGrabacion(f"no se pudo abrir {d_ent['name']} a {frecuencia} Hz: {e}. {tiene}Revisar si otro "
                             "programa (Pro Tools, por ejemplo) la está usando") from e

    pistas, maximos, saltar = [], np.zeros(canales), None
    total = int(maximo_s * frecuencia)
    escritas, informadas, avisado, fallo, latencia = 0, 0, False, None, None
    try:
        for e, r, n in zip(entradas, rutas, nombres or [f"entrada {e}" for e in entradas]):
            Path(r).parent.mkdir(parents=True, exist_ok=True)
            pistas.append(_Pista(e, n, r, frecuencia, bits))
        with flujo:
            if met and cuenta:
                registro(f"cuenta: {metronomo.get('cuenta', 1)} compás(es) a {met.bpm:g}")
            while escritas < total and not parar():
                try:
                    b = cola.get(timeout=5)
                except queue.Empty:
                    fallo = "la interfaz dejó de entregar audio"
                    break
                if saltar is None:
                    saltar = 0
                    if suena:
                        latencia = desfase[0] if desfase else 0
                        if not 0 < latencia < 0.5:              # el sistema no la informó bien
                            latencia = min(max(float(sum(flujo.latency)), 0.0), 0.5)
                        latencia += ajuste_ms / 1000
                        saltar = max(cuenta + round(latencia * frecuencia), 0)
                if saltar >= len(b):
                    saltar -= len(b)
                    continue
                b, saltar = b[saltar:], 0
                b = b[:total - escritas]
                if not avisado:
                    registro("GRABANDO")
                    avisado = True
                maximos = np.maximum(maximos, np.abs(b / 2.0 ** 31).max(axis=0))
                for p in pistas:
                    p.sumar(b[:, p.entrada - 1])
                escritas += len(b)
                if escritas - informadas >= frecuencia:
                    informadas = escritas
                    registro(f"{escritas / frecuencia:7.1f} s  " + " | ".join(p.informe() for p in pistas))
    finally:
        for p in pistas:
            p.cerrar()
        if not escritas:
            for p in pistas:
                Path(p.ruta).unlink(missing_ok=True)            # recién creados aquí, sin audio
    if fallo and not escritas:
        raise ErrorGrabacion(fallo)
    if not escritas:
        return {"pistas": [], "avisos": ["se detuvo antes de empezar a grabar: no quedó ningún archivo"]}
    for p in pistas:
        p.informe(fin=True)
    avisos = [fallo + ": la toma quedó hasta ahí"] if fallo else []
    if cortes:
        avisos.append(f"hubo {len(cortes)} cortes de audio (el computador no alcanzó a seguir): conviene repetir")
    if escritas >= total:
        avisos.append(f"se llegó al máximo de {maximo_s:g} s")
    otras = [{"entrada": i + 1, "pico_db": _db(m)} for i, m in enumerate(maximos)
             if i + 1 not in entradas and _db(m) > -40]
    out = {"interfaz": d_ent["name"], "sistema": sd.query_hostapis()[sistema]["name"], "frecuencia": frecuencia, "bits": bits,
           "pistas": [p.resultado(met) for p in pistas], "avisos": avisos}
    if otras:
        out["otras_entradas_con_senal"] = otras
    if met:
        out["metronomo"] = {"bpm": met.bpm, "compas": metronomo.get("compas") or "4/4"}
    if ref:
        out["referencia"] = {"capas": ref.capas, "segundos": round(ref.segundos, 2)}
        if ref.segundos < escritas / frecuencia:
            avisos.append(f"la referencia terminó a los {ref.segundos:.1f} s y la toma siguió")
    if suena:
        out["latencia_corregida_ms"] = round(latencia * 1000, 1)
    return out
