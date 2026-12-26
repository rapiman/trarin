"""Servidor MCP de trarin (stdio).

Requiere el paquete `mcp` (pip install "trarin[mcp]"). Se inicia con
`python -m trarin mcp`. Las herramientas que escriben una sesión piden una
salida nueva y fallan si ya existe; las únicas que mueven la sesión de trabajo
son `reemplazar_sesion` y `deshacer`, y dejan lo anterior en Session File
Backups.
"""

from .archivos import escribir_bytes
import json
from pathlib import Path

INSTRUCCIONES = """\
trarin lee y escribe sesiones de Pro Tools (.ptx), Ableton Live (.als) y FL Studio (.flp).

Reglas:
- Lo que escribe va a un archivo nuevo (salida) que no puede existir; la sesión de origen no
  se toca. Al terminar vuelve a leer lo escrito, lo compara con el origen y lo anota en
  `trarin/notas.md` junto a la sesión. Las únicas que mueven la sesión de trabajo son
  `reemplazar_sesion` y `deshacer` (lo anterior queda en Session File Backups): usarlas solo
  cuando la persona lo pide.
- Antes de trabajar en un proyecto, leer sus notas (herramienta `notas`): ahí están las
  decisiones (buses, categorías, nombres), lo hecho y lo pendiente. Las decisiones nuevas que
  tome la persona se anotan con `anotar`.
- Para conocer una sesión, partir por `resumen_sesion` (una fila por pista, filtrable por
  nombre o por canción) y `detalle_pista`; `leer_sesion` devuelve el modelo entero y en un
  show grande pesa megas: usarlo solo si hace falta.
- Lo que tarda minutos (armar_show, consolidar, convertir_audio, medir_bpm, fichas_calcular,
  escuchar) corre como
  trabajo: devuelve un id; después `trabajo_esperar` (hasta 40 s por llamada; repetir con
  'desde' = 'siguiente' para traer solo lo nuevo) o `trabajo_estado`, y `trabajo_matar`.
- Las que tienen modo plan (plan_consolidar, plan_grupos, planear_show) no escriben nada:
  mostrar el plan a la persona antes de escribir.
- Si la persona dice que las pistas MIDI aparecen vacías en Pro Tools, `revisar_midi` y
  `reparar_midi`: las notas están, pero la región las deja fuera de su ventana.
- MIDI desde los golpes de una percusión (kultrun, bombo): `golpes_a_midi`; primero el
  plan, y si dice que muchos golpes caen lejos de la grilla, comentarlo antes de escribir.
- Crossfades en clips pegados (una pista, varias o todas): `cruces`; primero el plan
  (por omisión) y mostrarlo antes de escribir.
- Reordenar pistas: `ordenar_pistas` con plan=True muestra el orden (explícito o por
  grupos de la sesión) sin escribir; mostrarlo a la persona antes de escribir.
- Fichas de sonido: para hablar del sonido sin escucharlo (grave o agudo, brillante u opaco,
  percusivo o sostenido, pulso, nota, dónde empieza a sonar, cómo crece, nivel en LUFS,
  saturación, clics, mono o estéreo). Se calculan una vez por sesión, solo cuando la persona
  lo pide (`fichas_calcular`, trabajo); después `resumen_sesion` trae una línea de sonido por
  pista, `ficha` da el detalle de una pista, de una canción o de un WAV suelto,
  `mapa_cancion` muestra qué entra y sale por compases, `que_suena` lo que suena en un
  compás («el compás 40 de una canción»), `revisar_niveles` los picos sobre 0 dBFS con fader y
  automatización y `marcar_secciones` escribe los marcadores de sección. Para oír lo que dice
  la ficha, `escuchar` arma una mezcla rápida de un tramo en un WAV. Son aproximadas: describen el audio con el clip gain,
  sin fader, plugins ni fundidos. Al conversar, traducirlas a palabras simples para
  alguien que quizás no conoce los términos técnicos.
- Cómo habla la gente de un sonido y dónde mirarlo en la ficha:
  - grave, agudo, bajo, alto, chillón → color (bandas); brillante, opaco, apagado, oscuro →
    color (centroide); afinado, qué nota → altura (nota más presente; aproximada, no mide
    afinación fina).
  - golpea, pega, suave, ligado, sostenido → articulación (ataque); rápido, lento, cuántos
    golpes → golpes por segundo; a tiempo, atrasado, suelto, cuadrado → en_grilla_pct.
  - fuerte, bajito, se pierde, tapa a otro → nivel (LUFS) y `que_suena`; crece, sube, baja,
    se apaga, entra, sale → forma y `mapa_cancion`.
  - ancho, hueco, raro en mono, se va a un lado → estéreo (tipo, lado, suma_mono_db).
  - chasquido, clic, golpe al cortar, se corta → problemas (clics, cortes, bordes sin
    fundido); satura, revienta, distorsiona → saturación y sobre 0 dBFS; retumba, mueve los
    parlantes, zumbido grave → infrasonido y continua.
  - Todavía sin medida: rajado, áspero, vibrante; redoble, trémolo, tiembla; batimientos,
    pulsa lento; bitonal, multifónico, dos notas a la vez (tarka, pifilka, antara);
    onda asimétrica (pifilka, antara, trompeta, clarinete). Si la persona habla de eso,
    decir que la ficha aún no lo mide, ofrecer lo más cercano (ruidoso, golpes regulares
    rápidos, nota más presente, bandas) y sugerir escucharlo; no inventar el dato.
- Grabar desde un micrófono o la interfaz: `entradas_audio` muestra lo que hay y `grabar`
  parte una toma (trabajo). Abre el micrófono de la persona: solo cuando ella lo pide, y
  avisándole justo antes. Mientras graba, `trabajo_esperar` con pocos segundos trae el nivel,
  la saturación y los golpes de cada segundo, para comentarlos; `grabar_parar` termina la
  toma y entrega la medición y un consejo de ganancia (`trabajo_matar` corta sin medir).
  Partir por una toma corta de nivel. Metrónomo o referencia: pedirle audífonos, para que no se cuele en
  el micrófono, o usar solo_cuenta. Las tomas de un proyecto van con 'proyecto'.
- Con las tomas listas: `cortar_golpes` las parte en golpes sueltos por fuerza (primero el plan,
  y mostrarlo) y `comparar_tomas` dice cuál quedó mejor en lo técnico y por qué; la decisión
  final es de la persona, escuchando.
- «Repite los compases 5 a 8 y graba encima»: `hacer_loop` y después `grabar` con ese loop en
  'capas' y su bpm. «Pásalo a Pro Tools»: `tomas_a_sesion`, con bpm si se grabó con metrónomo,
  o con tempo_de si se tocó libre (primero `seguir_pulso`, y contarle a la persona el pulso y
  el primer tiempo hallados: puede ser el doble, la mitad u otro «uno»).
- «Te tarareo una idea»: `grabar` (con metrónomo si se puede: el ritmo sale mucho mejor) y
  `audio_a_notas`; con el 'texto' se sigue en `componer_midi`. Contar las notas halladas en
  palabras y confirmar antes de armar encima. «Pásalo a Pro Tools»: `midi_a_sesion`.
- MIDI desde una idea (un ritmo, un bajo, una melodía): `componer_midi` con una receta en
  texto; no armar los bytes del .mid a mano. Para cambiar algo, editar la receta que queda al
  lado y componer con otro nombre. Para oírla, mp3=True o `escuchar_midi`, solo cuando la
  persona lo pide. trarin nombra C4 a la nota 60; Pro Tools la muestra como C3
  y FL Studio como C5: decirlo si se habla de octavas.
"""


def _servidor():
    try:
        from mcp.server.mcpserver import MCPServer as Servidor          # mcp 2.x
    except ImportError:
        try:
            from mcp.server.fastmcp import FastMCP as Servidor          # mcp 1.x
        except ImportError as e:
            raise SystemExit('el servidor MCP requiere el paquete mcp: pip install "trarin[mcp]"') from e
    return Servidor("trarin", instructions=INSTRUCCIONES)


def _error_herramienta():
    try:
        from mcp.server.mcpserver.exceptions import ToolError           # mcp 2.x
    except ImportError:
        from mcp.server.fastmcp.exceptions import ToolError             # mcp 1.x
    return ToolError


def _claro(f):
    """Los errores de trarin llegan al cliente con su mensaje."""
    import functools
    ToolError = _error_herramienta()

    @functools.wraps(f)
    def g(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"{type(e).__name__}: {e}") from e
    return g


def _salida_nueva(salida):
    p = _dentro(salida)
    if p.exists():
        raise ValueError(f"{p} ya existe: elija otro nombre")
    if not p.parent.exists():
        raise ValueError(f"no existe la carpeta {p.parent}")
    return p


def _existe(ruta):
    p = _dentro(ruta)
    if not p.exists():
        raise ValueError(f"no existe {ruta}")
    return str(p)


def _reglas(reglas):
    """Las reglas pueden venir como objeto, como ruta a un JSON o como
    "plantilla:nombre[+extra.json]" (ver trarin.plantillas)."""
    if isinstance(reglas, str) and reglas.startswith("plantilla:"):
        from . import plantillas
        extra = reglas.partition("+")[2].strip()
        if extra:
            _existe(extra)
        return _rutas_dentro(plantillas.resolver(reglas))
    if isinstance(reglas, str):
        return _rutas_dentro(json.loads(Path(_existe(reglas)).read_text(encoding="utf-8-sig")))
    return _rutas_dentro(reglas)


def _capas(capas):
    """Las capas revisadas; conserva el 'nombre' de cada una, si lo trae."""
    from .grabacion import leer_capas
    nombres = [c.get("nombre") if isinstance(c, dict) else None for c in capas] if isinstance(capas, list) else []
    if isinstance(capas, list):
        capas = [{k: v for k, v in c.items() if k != "nombre"} if isinstance(c, dict) else c for c in capas]
    out = leer_capas(_existe(capas) if isinstance(capas, str) else capas)
    for k, c in enumerate(out):
        c["archivo"] = _existe(c["archivo"])
        if k < len(nombres) and nombres[k]:
            c["nombre"] = nombres[k]
    return out


def _sin_internos(plan):
    return {k: v for k, v in plan.items() if not k.startswith("_")}


# Lo que cada herramienta le hace al disco, para que el cliente pueda aprobar solas las que
# solo leen y pedir confirmación en las que mueven la sesión de trabajo o detienen un proceso.
# Las que no figuran escriben archivos nuevos (o pueden hacerlo según sus argumentos).
SOLO_LEEN = {
    "resumen_sesion", "detalle_pista", "rutas_sesion", "archivos_audio", "leer_sesion", "comparar_sesiones",
    "comparar_con_original", "uniones", "revisar", "revisar_midi", "paneo_live", "notas", "compatibilidad",
    "planear_show", "plan_consolidar", "plan_grupos", "respaldos_sesion", "ficha_midi",
    "buscar_sonidos", "revisar_niveles", "trabajo_esperar", "trabajo_estado", "trabajos_recientes",
    "entradas_audio", "comparar_tomas", "seguir_pulso",          # «audio_a_notas» no: con 'mid' escribe
}       # «parecidos» y «ficha» no: con un WAV suelto calculan y guardan su ficha
MUEVEN_O_DETIENEN = {"reemplazar_sesion", "deshacer", "trabajo_matar"}


def _anotacion(nombre):
    """ToolAnnotations de la herramienta (o None si esta versión de mcp no las tiene)."""
    try:
        from mcp.types import ToolAnnotations
    except ImportError:
        return None
    valores = (nombre in SOLO_LEEN, nombre in MUEVEN_O_DETIENEN, False)      # nunca sale a la red
    for campos in (("readOnlyHint", "destructiveHint", "openWorldHint"),         # mcp 1.x
                   ("read_only_hint", "destructive_hint", "open_world_hint")):   # mcp 2.x
        try:
            a = ToolAnnotations(**dict(zip(campos, valores)))
        except Exception:
            continue
        if any(getattr(a, c, None) == valores[0] for c in ("readOnlyHint", "read_only_hint")):
            return a
    return None


def _rutas_permitidas():
    """Carpetas de TRARIN_RAICES (separadas por ; en Windows y : en los demás), o [] si no
    está: sin la variable no hay límite."""
    import os
    return [Path(x).resolve() for x in os.environ.get("TRARIN_RAICES", "").split(os.pathsep) if x.strip()]


def _dentro(p):
    """Con TRARIN_RAICES, las rutas que entrega el cliente tienen que caer dentro de una de
    esas carpetas. Devuelve la ruta resuelta."""
    p = Path(p).resolve()
    raices = _rutas_permitidas()
    if raices and not any(p == r or r in p.parents for r in raices):
        raise ValueError(f"{p} está fuera de las carpetas permitidas (TRARIN_RAICES)")
    return p


def _rutas_dentro(objeto):
    """Lo mismo para un argumento con forma de datos (la descripción de un show, unas
    reglas): cada texto que sea una ruta absoluta tiene que caer adentro."""
    if not _rutas_permitidas():
        return objeto
    if isinstance(objeto, dict):
        for v in objeto.values():
            _rutas_dentro(v)
    elif isinstance(objeto, (list, tuple)):
        for v in objeto:
            _rutas_dentro(v)
    elif isinstance(objeto, str) and "\n" not in objeto and len(objeto) < 1024 and Path(objeto).is_absolute():
        _dentro(objeto)
    return objeto


def crear():
    srv = _servidor()

    def herramienta(f):
        a = _anotacion(f.__name__)
        try:
            decorar = srv.tool(annotations=a) if a is not None else srv.tool()
        except TypeError:                           # una versión de mcp sin 'annotations'
            decorar = srv.tool()
        return decorar(_claro(f))

    # ------------------------------------------------------------ conocer una sesión

    @herramienta
    def resumen_sesion(ruta: str, patron: str = "", cancion: str = "", formato: str = "texto") -> dict:
        """Una fila por pista: tipo, canales, salida, paneo, volumen, mute, clips
        (cuántos y entre qué segundos), clip gain, automatización y plugins;
        además las canciones (marcadores) con su inicio y, si ya se calcularon
        las fichas de sonido, una línea de sonido por pista. Solo lee.
        patron: expresión regular sobre el nombre (minúsculas, sin tildes), p. ej.
        "pif|puf". cancion: solo las pistas que suenan en esa canción.
        formato: "texto" (una línea por pista, liviano) o "datos" (cada campo)."""
        from .comun import leer_comun
        from .vistas import resumen, texto_resumen
        from . import fichas
        comun = leer_comun(_existe(ruta))
        r = resumen(comun, patron or None, cancion or None)
        sonido = None
        if str(ruta).lower().endswith(".ptx"):
            ses = fichas.Sesion(_existe(ruta), comun)
            if ses.hay():
                sonido = ses.palabras(cancion or None, {f["pista"] for f in r["pistas"]})
        if formato == "datos":
            if sonido is not None:
                r["sonido"] = sonido
            return r
        out = {"total": r["total"], "canciones": r["canciones"], "pistas": texto_resumen(r).splitlines()}
        if sonido is not None:
            out["sonido"] = sonido
        return out

    @herramienta
    def fichas_calcular(sesion: str, recalcular: bool = False) -> dict:
        """Calcula las fichas de sonido de todos los audios de una sesión de Pro
        Tools y las guarda en trarin/fichas junto a ella. Solo cuando la persona
        lo pide. Corre como trabajo (en un show, unos minutos); la segunda vez
        solo calcula lo que falta o cambió, salvo recalcular=True."""
        from . import trabajos
        return {"trabajo": trabajos.lanzar("fichas", {"sesion": _existe(sesion), "recalcular": recalcular})}

    @herramienta
    def ficha(ruta: str, pista: str = "", cancion: str = "", desde_s: float = -1, hasta_s: float = -1) -> dict:
        """Ficha de sonido. Con una sesión (.ptx): la de una pista (entera o en
        una canción) o, solo con 'cancion', una línea por pista que suena en
        ella; necesita fichas_calcular antes. Con un WAV suelto: la del archivo
        (o del tramo desde_s–hasta_s), calculada en el momento si hace falta.
        Trae tiempo (dónde suena de verdad, silencios), nivel (pico, RMS, LUFS,
        rango, momentos más fuertes), problemas (saturación, picos sobre 0 dBFS
        por el clip gain, continua (fija o variable), infrasonido, posibles clics, cortes a cero,
        bordes de clip sin fundido), estéreo (tipo, lado, cuánto pierde en
        mono), color (bandas, grave o agudo, brillante u opaco, tonal o
        ruidoso), altura (nota más presente), articulación (golpes por segundo,
        regularidad y pulso, percusivo o sostenido), forma (curva en 20 tramos,
        constante, crescendo…, cambios de carácter) y una línea en palabras.
        Tiempos en m:ss y, en una sesión, también en compás|tiempo."""
        from . import fichas
        r = _existe(ruta)
        if r.lower().endswith(".ptx"):
            ses = fichas.Sesion(r)
            if not ses.hay():
                raise ValueError("esta sesión todavía no tiene fichas: calcularlas con fichas_calcular "
                                 "(solo si la persona lo pide)")
            if pista:
                return ses.ficha(pista, cancion or None)
            if cancion:
                nombre, _, _ = fichas._ventana_cancion(ses.comun, cancion)
                return {"cancion": nombre, "pistas": ses.palabras(cancion)}
            raise ValueError("indicar 'pista', 'cancion' o ambas")
        return fichas.ficha_archivo(r, None if desde_s < 0 else desde_s, None if hasta_s < 0 else hasta_s)

    @herramienta
    def parecidos(ruta: str, referencia: str, cancion: str = "", cuantos: int = 8, por_cancion: bool = False,
                  desde_compas: int = 0, hasta_compas: int = 0, ventana_compases: int = 0,
                  sin_misma_pista: bool = False) -> dict:
        """Las pistas de la sesión que más se parecen a 'referencia' (el nombre
        de una pista de la sesión, o la ruta de un WAV: «busca en el show lo que
        se parezca a este golpe»), por timbre y manera de tocar: color, brillo,
        tonal o ruidoso, ataque, golpes por segundo, caída, nota, mono o
        estéreo (no el nivel). Cada resultado dice en qué difiere. cancion:
        comparar lo que suena en esa canción; por_cancion: cada pista por
        separado en cada canción del show. desde_compas–hasta_compas: la
        referencia es solo ese tramo de la pista en la canción (un golpe, una
        frase); ventana_compases: las candidatas se parten en tramos de N
        compases («este golpe del compás 12 contra los demás»);
        sin_misma_pista: no comparar con la propia pista de la referencia.
        Necesita fichas_calcular. Solo lee."""
        from . import parecido as PR
        if Path(referencia).is_absolute():          # la referencia es un archivo, no el nombre de una pista
            _dentro(referencia)
        r = PR.parecidos(_existe(ruta), referencia, cancion or None, cuantos, por_cancion, desde_compas or None,
                         hasta_compas or None, ventana_compases, sin_misma_pista)
        return {"referencia": r["referencia"], "palabras_referencia": r["palabras_referencia"],
                "candidatas": r["candidatas"],
                "parecidos": [{k: v for k, v in x.items() if k != "palabras"} | {"palabras": x["palabras"]}
                              for x in r["parecidos"]]}

    @herramienta
    def ficha_midi(ruta: str, pista: str, cancion: str = "", audio: str = "") -> dict:
        """Ficha de una pista MIDI (las fichas de sonido son solo de audio):
        notas y densidad (por segundo y por compás), rango y notas más usadas,
        acordes, velocidad, largo de las notas, si está cuantizada a la grilla
        de la sesión, puerto y canal de salida, y si dobla a una pista de audio
        ('audio', o la de nombre más parecido): qué parte de sus notas cae
        sobre un golpe detectado. Con una línea en palabras. Solo lee."""
        from . import ficha_midi as FM
        return FM.ficha(_existe(ruta), pista, cancion or None, audio or None)

    @herramienta
    def buscar_sonidos(ruta: str, descripcion: str, cancion: str = "", cuantos: int = 20,
                       por_cancion: bool = False) -> dict:
        """Pistas de audio cuya ficha cumple una descripción en palabras: «agudas
        y percusivas», «graves sostenidas en estéreo», «ruidoso rápido», «nota
        la», «que saturen». Se entienden: agudo, grave, muy grave, de registro
        medio, brillante, opaco, tonal, ruidoso, percusivo, sostenido, mixto,
        regular, irregular, rápido, lento, mono, estéreo, satura, fuerte, suave,
        crece, se apaga, constante, intermitente, con problemas y «nota X».
        Tienen que cumplirse todos los criterios; las palabras no entendidas se
        devuelven. cancion: solo lo que suena en esa canción. Necesita
        fichas_calcular. Solo lee."""
        from . import parecido as PR
        return PR.buscar(_existe(ruta), descripcion, cancion or None, cuantos, por_cancion)

    @herramienta
    def mapa_cancion(ruta: str, cancion: str, compases_por_tramo: int = 4) -> dict:
        """El mapa de una canción de la sesión, por tramos de N compases: qué
        pistas suenan, cuáles entran y salen y la sonoridad aproximada de la
        suma; los tramos iguales seguidos se juntan en secciones y se proponen
        los compases donde cambia mucho (posibles marcadores de sección).
        Compases de la sesión y contados desde el inicio de la canción.
        Necesita fichas_calcular antes."""
        from . import fichas
        ses = fichas.Sesion(_existe(ruta))
        if not ses.hay():
            raise ValueError("esta sesión todavía no tiene fichas: calcularlas con fichas_calcular "
                             "(solo si la persona lo pide)")
        return ses.mapa(cancion, compases_por_tramo)

    @herramienta
    def que_suena(ruta: str, compas: int = 0, cancion: str = "", segundo: float = -1) -> dict:
        """Qué pistas suenan en un compás, de la más fuerte a la más suave, con
        su color en ese momento. compas: número de compás de la sesión o, si se
        indica 'cancion', contado desde el inicio de esa canción («el compás 40
        de una canción»). O bien 'segundo' de la sesión. Necesita fichas_calcular."""
        from . import fichas
        ses = fichas.Sesion(_existe(ruta))
        if not ses.hay():
            raise ValueError("esta sesión todavía no tiene fichas: calcularlas con fichas_calcular "
                             "(solo si la persona lo pide)")
        return ses.que_suena(compas or None, None if segundo < 0 else segundo, cancion or None)

    @herramienta
    def revisar_niveles(ruta: str, cancion: str = "") -> dict:
        """Revisión de nivel de una sesión (o de una canción): pistas cuyo pico
        pasa 0 dBFS con clip gain, fader, su automatización y mute (y si la
        causa es el clip gain, el fader o ambos), y la sonoridad aproximada de
        cada canción con la mezcla. No ve plugins, buses ni el master. Solo lee;
        necesita fichas_calcular."""
        from . import fichas
        ses = fichas.Sesion(_existe(ruta))
        if not ses.hay():
            raise ValueError("esta sesión todavía no tiene fichas: calcularlas con fichas_calcular "
                             "(solo si la persona lo pide)")
        return ses.revisar_niveles(cancion or None)

    @herramienta
    def marcar_secciones(ruta: str, cancion: str, salida: str, compases: list[int] | None = None,
                         compases_por_tramo: int = 4) -> dict:
        """Escribe una sesión nueva (salida) con marcadores de sección en una
        canción: «<canción> B», «<canción> C»… en los compases pedidos (contados
        desde el inicio de la canción) o, si no se indican, en los que propone
        mapa_cancion. Mostrar antes los compases a la persona. Verifica lo
        escrito y lo anota en las notas del proyecto."""
        from . import fichas
        from .vistas import tras_escribir
        origen = _existe(ruta)
        sal = _salida_nueva(salida)
        puestos = fichas.escribir_marcadores(origen, str(sal), cancion, compases or None, compases_por_tramo)
        out = {"salida": str(sal), "marcadores": puestos}
        out.update(tras_escribir(origen, str(sal), f"marcadores de sección en {cancion}"))
        return out

    @herramienta
    def escuchar(ruta: str, cancion: str = "", desde_compas: int = 0, hasta_compas: int = 0,
                 desde_s: float = -1, hasta_s: float = -1, pistas: str = "", frecuencia: int = 0,
                 formato: str = "wav", mp3_kbps: int = 192, auxiliares: bool = True, crudo: bool = False,
                 por_pista: bool = False) -> dict:
        """Mezcla rápida de un tramo de una sesión de Pro Tools en un WAV estéreo
        de 16 bits o un MP3 (formato="mp3", liviano para mandar o escuchar desde
        cualquier lado), en trarin/escuchas junto a la sesión, siempre un
        archivo nuevo, para escuchar sin abrir Pro Tools. Tramo: una canción (y,
        si se indican, sus compases desde_compas–hasta_compas contados desde su
        inicio), compases de la sesión o segundos. pistas: expresión regular para
        escuchar solo algunas («bombo», «pif|kultrun»). frecuencia: p. ej. 22050
        para un WAV más liviano. Suma clip gain, fundidos, paneo, fader, su
        automatización, mute, solo, el fader de los auxiliares por los que pasa
        cada pista (auxiliares=False para no aplicarlo) y el fader del master;
        sin plugins. crudo=True: solo clip gain y fundidos, sin fader, paneo,
        mute, auxiliares ni master («la pista tal cual está grabada»).
        por_pista=True: un archivo por pista («dame las pistas sin efectos»), en
        una carpeta del tramo, cada una con su fader y paneo (o tal cual grabada
        con crudo=True). Corre como trabajo; el resultado trae la ruta."""
        from . import trabajos
        args = {"sesion": _existe(ruta)}
        for k, v in (("cancion", cancion or None), ("desde_compas", desde_compas or None),
                     ("hasta_compas", hasta_compas or None), ("desde_s", None if desde_s < 0 else desde_s),
                     ("hasta_s", None if hasta_s < 0 else hasta_s), ("pistas", pistas or None),
                     ("frecuencia", frecuencia or None), ("formato", formato if formato != "wav" else None),
                     ("mp3_kbps", mp3_kbps if mp3_kbps != 192 else None),
                     ("auxiliares", False if not auxiliares else None),
                     ("crudo", crudo if (crudo or por_pista) else None), ("por_pista", True if por_pista else None)):
            if v is not None:
                args[k] = v
        return {"trabajo": trabajos.lanzar("escuchar", args)}

    @herramienta
    def detalle_pista(ruta: str, pista: str, max_clips: int = 60) -> dict:
        """Todo lo de una pista: mezcla, plugins, automatización (puntos) y sus
        clips (posición, largo, archivo, clip gain, fundidos). Solo lee."""
        from .comun import leer_comun
        from .vistas import detalle
        return detalle(leer_comun(_existe(ruta)), pista, max_clips)

    @herramienta
    def rutas_sesion(ruta: str) -> dict:
        """Entradas, salidas y buses que existen en una sesión de Pro Tools
        (para saber a qué se puede mandar una pista). Solo lee."""
        from .vistas import rutas
        return rutas(_existe(ruta))

    @herramienta
    def archivos_audio(ruta: str, solo_faltantes: bool = False) -> dict:
        """Los archivos de audio de una sesión de Pro Tools con su ruta real en
        el disco y si existen. Solo lee."""
        from .vistas import archivos_audio as aa
        return aa(_existe(ruta), solo_faltantes)

    @herramienta
    def comparar_sesiones(antes: str, despues: str, por_cancion: bool = False) -> dict:
        """Qué cambió entre dos versiones de una sesión: pistas que aparecen o
        desaparecen y, en las demás, salida, paneo, volumen, mute, clips,
        automatización y plugins; además tempo, compases y marcadores. Solo lee.
        por_cancion: además, canción por canción, si se corrió el primer audio,
        la primera nota MIDI, la distancia MIDI−audio, el fin del audio o la
        primera automatización respecto del marcador (detecta un MIDI que quedó
        desfasado del audio sin mirar pista por pista)."""
        from .comun import leer_comun
        from .vistas import comparar, texto_comparacion
        ca, cb = leer_comun(_existe(antes)), leer_comun(_existe(despues))
        c = comparar(ca, cb)
        out = {"pistas": c["pistas"], "aparecen": len(c["aparecen"]), "desaparecen": len(c["desaparecen"]),
               "cambian": len(c["cambian"]), "detalle": texto_comparacion(c).splitlines()}
        if por_cancion:
            from . import uniones as U
            out["por_cancion"] = U.texto_comparacion_por_cancion(U.comparar_por_cancion(ca, cb)).splitlines()
        return out

    @herramienta
    def hoja_show(ruta: str, salida: str = "", titulo: str = "", formato: str = "markdown") -> dict:
        """Hoja del show para los músicos: por canción, orden, dónde empieza,
        cuánto dura y cuántos compases, tempo (con sus cambios y rampas
        resumidas), compás, marcas de sección y dónde entra cada pista de audio
        y MIDI (compás de la canción, minuto del show). Sale de los clips, no
        necesita fichas. Escribe un Markdown (por omisión
        trarin/hoja_del_show.md junto a la sesión; 'salida' para otra ruta) y
        devuelve la ruta; formato "datos" devuelve además los datos. Solo lee
        la sesión."""
        from . import hoja as H
        r, h = H.escribir(_existe(ruta), str(_dentro(salida)) if salida else None, titulo or None)
        out = {"escrito": r, "canciones": len(h["canciones"]), "total": h["total"]}
        if formato == "datos":
            out["datos"] = h
        else:
            out["resumen"] = [f"{c['orden']}. {c['nombre']} — {c['inicio']}, {c['duracion']}, {c['compases']} compases, "
                              + " → ".join(H._tempo_corto(t) for t in c["tempo"]) + " bpm, "
                              + " → ".join(x["compas"] for x in c["compas"]) for c in h["canciones"]]
        return out

    @herramienta
    def exportar_pizarrita(ruta: str, cancion: str = "", desde_compas: int = 0, hasta_compas: int = 0,
                           desde_s: float = -1, hasta_s: float = -1, pistas: str = "", carpeta: str = "",
                           con_archivos: bool = False, mezcla: bool = True, subtitulos_compases: bool = False) -> dict:
        """Exporta una canción (o un tramo) del show como montaje de Pizarrita
        Edit Pro, para escucharla y comentarla en el navegador: un JSON con las
        pistas de audio y sus clips (archivo, pedazo, lugar, clip gain,
        fundidos), fader, paneo, mute, automatización y marcas (y los compases
        como subtítulos si se pide), más la mezcla rápida en MP3 para oírla de
        inmediato; con_archivos=True copia los WAV que usa. Va a
        trarin/pizarrita junto a la sesión (o a 'carpeta'). Lo que falta del
        lado de Pizarrita: subir los archivos a una idea y pegar el montaje.
        Corre como trabajo."""
        from . import trabajos
        args = {"sesion": _existe(ruta)}
        for k, v in (("cancion", cancion or None), ("desde_compas", desde_compas or None),
                     ("hasta_compas", hasta_compas or None), ("desde_s", None if desde_s < 0 else desde_s),
                     ("hasta_s", None if hasta_s < 0 else hasta_s), ("pistas", pistas or None),
                     ("carpeta", str(_dentro(carpeta)) if carpeta else None), ("con_archivos", con_archivos or None),
                     ("mezcla", None if mezcla else False), ("subtitulos_compases", subtitulos_compases or None)):
            if v is not None:
                args[k] = v
        return {"trabajo": trabajos.lanzar("pizarrita", args)}

    @herramienta
    def plantillas(accion: str = "listar", nombre: str = "", reglas: dict | str | None = None,
                   extra: dict | str | None = None, descripcion: str = "") -> dict:
        """Plantillas de reglas con nombre para consolidar, grupos y el armador:
        categorías, buses, auxiliares, grupos y reglas MIDI de un show guardadas
        para el próximo (trarin no trae ninguna). accion: "listar"; "ver" (la
        plantilla 'nombre'); "guardar" (unas 'reglas' —objeto o ruta JSON— como
        plantilla propia, sin lo propio del show: canciones, rutas, borrar…);
        "armar" (las reglas listas: la plantilla con 'extra' encima, las listas
        se suman). En consolidar, plan_consolidar, crear_grupos y plan_grupos,
        reglas="plantilla:nombre" o "plantilla:nombre+extra.json" las usa
        directamente."""
        from . import plantillas as PL
        for x in (reglas, extra):                   # si vienen como ruta a un JSON, que exista y esté permitida
            if isinstance(x, str):
                _existe(x)
        if accion == "listar":
            return {"plantillas": PL.listar(), "carpeta_propia": str(PL.carpeta_propia())}
        if accion == "ver":
            return PL.leer(nombre)
        if accion == "guardar":
            if reglas is None:
                raise ValueError("guardar: indicar 'reglas'")
            return {"escrito": PL.guardar(nombre, reglas, descripcion or None)}
        if accion == "armar":
            return PL.armar(nombre, extra)
        raise ValueError("accion: listar, ver, guardar o armar")

    @herramienta
    def luces(ruta: str, salida: str = "", puerto: str = "", fijar: dict | None = None, grilla: str = "1/16",
              nota: int = 36) -> dict:
        """Luces del show por MIDI: tres pistas MIDI nuevas («Luz 1», «Luz 2»,
        «Luz 3», un clip por canción) desde los golpes de la percusión de cada
        canción, según la convención: canal 1 el kultrun o bombo (luz
        principal); canales 2 y 3 una pifilka cada uno a la contra (L y R; con
        una sola, golpes alternados); sin pifilkas, otra percusión repetida en
        los dos. Elige las pistas por nombre y por cuánto audio tienen; fijar:
        {canción: {"principal", "pifilkas": [L, R], "otra"}} para decidir a
        mano. Sin salida devuelve el plan (tarda: detecta golpes en todo el
        show); con salida escribe la sesión nueva, les pone puerto (el más usado
        en la sesión, o 'puerto') y canal 1, 2 y 3, la revisa y anota."""
        from . import luces as LU
        plan = LU.planear(_existe(ruta), puerto or None, fijar, grilla, nota)
        out = {"plan": LU.texto(plan).splitlines(), "notas": plan["notas"], "puerto": plan["puerto"], "avisos": plan["avisos"]}
        if salida:
            r = LU.escribir(plan, _salida_nueva(salida))
            out.update({"escrito": str(_existe(salida)), "notas_escritas": r["notas"], "salidas_midi": r["salidas_midi"],
                        "verificacion": r["verificacion"], "avisos": r["avisos"]})
        return out

    @herramienta
    def onda(ruta: str, cancion: str = "", desde_compas: int = 0, hasta_compas: int = 0, desde_s: float = -1,
             hasta_s: float = -1, pistas: str = "", maximo: int = 12) -> dict:
        """Dibuja la onda de una o varias pistas de audio en un tramo: envolvente
        RMS y pico (con el clip gain, bloques de 0,1 s), los golpes detectados,
        los marcadores de canción y la grilla de compases. Escribe un SVG (con
        nombres y etiquetas, para abrir en el navegador) y un PNG en
        trarin/ondas junto a la sesión y devuelve las rutas. Tramo como en
        escuchar; pistas: expresión regular (por defecto las primeras 'maximo'
        pistas de audio con sonido). Necesita fichas_calcular. Solo lee."""
        from . import onda as ON
        return ON.dibujar(_existe(ruta), cancion or None, desde_compas or None, hasta_compas or None,
                          None if desde_s < 0 else desde_s, None if hasta_s < 0 else hasta_s, pistas or None, maximo)

    @herramienta
    def nivelar(ruta: str, objetivo_db: float = -18.0, tope_pico_db: float = -1.0, cancion: str = "",
                pistas: str = "", parejas: bool = False, lufs_objetivo: float = 0.0, salida: str = "") -> dict:
        """Propone el clip gain que deja cada pista de audio a un RMS objetivo
        (por defecto −18 dBFS) en cada canción, sin que el pico pase
        'tope_pico_db'; con parejas=True suma además lo que le falta a cada
        canción para igualar su sonoridad a la más fuerte (o a lufs_objetivo).
        Mide con las fichas (fichas_calcular antes); no toca faders. pistas:
        expresión regular. Sin 'salida' solo propone; con 'salida' escribe una
        copia con el clip gain cambiado en las regiones de esos clips (una curva
        de clip gain se conserva corrida), la revisa y anota. Bajar lo que pasa
        0 dBFS: nivelar con el objetivo actual (−18) y el tope del pico."""
        from . import nivelar as NV
        plan = NV.planear(_existe(ruta), objetivo_db, tope_pico_db, cancion or None, pistas or None, parejas,
                          lufs_objetivo if lufs_objetivo else None)
        out = {"plan": NV.texto(plan).splitlines(), "cambios": plan["cambios"],
               "filas": [{k: v for k, v in f.items() if k != "ids"} for f in plan["filas"] if f["delta_db"]]}
        if salida:
            r = NV.escribir(plan, _salida_nueva(salida))
            out.update({"escrito": str(_existe(salida)), "regiones": r["regiones"], "verificacion": r["verificacion"],
                        "avisos": r["avisos"]})
        return out

    @herramienta
    def editar_clips(ruta: str, accion: str, pista: str, cancion: str = "", desde_compas: int = 0,
                     hasta_compas: int = 0, compas: int = 0, compases: float = 0.0, segundos: float = 0.0,
                     salida: str = "") -> dict:
        """Edita los clips de una pista por compás de la canción. accion:
        "mover" (los clips que empiezan en el tramo se corren 'compases' —puede
        ser negativo o fraccionario— o 'segundos'; audio y MIDI), "cortar" (los
        clips de audio que pasan por 'compas' se parten ahí), "silenciar" o
        "quitar" (los clips de audio dentro de desde_compas–hasta_compas se
        mutean o se borran; los que cruzan un borde se cortan primero). Los
        compases se cuentan desde el marcador de la canción; sin canción, son de
        la sesión. Un clip con fundidos no se puede partir ni, si el fundido es
        cruzado, borrar: se avisa y se mutea entero. Sin 'salida' devuelve el
        plan; con 'salida' escribe una copia nueva, la revisa y anota."""
        from . import edicion as ED
        plan = ED.planear(_existe(ruta), accion, pista, cancion or None, desde_compas or None, hasta_compas or None,
                          compas or None, compases, segundos)
        out = {"plan": ED.texto(plan).splitlines(), "cambios": len(plan["cambios"]), "avisos": plan["avisos"]}
        if salida:
            r = ED.escribir(plan, _salida_nueva(salida))
            out.update({"escrito": str(_existe(salida)), "verificacion": r["verificacion"], "avisos": r["avisos"]})
        return out

    # ------------------------------------------------------------ una sola sesión con respaldos

    @herramienta
    def reemplazar_sesion(sesion: str, nueva: str, motivo: str = "") -> dict:
        """Deja un cambio en la sesión de trabajo: respalda la sesión vigente en
        Session File Backups (<nombre>.trarin.<fecha>_<n>.ptx) y pone en su
        lugar la sesión nueva que escribió otra herramienta (la mueve). Así en
        la carpeta del show hay un solo archivo de sesión. Anota en las notas.
        Antes de reemplazar conviene que 'revisar' de la nueva esté sin
        errores."""
        from . import respaldos
        return respaldos.reemplazar(_existe(sesion), _existe(nueva), motivo)

    @herramienta
    def respaldos_sesion(sesion: str) -> dict:
        """Los respaldos de trarin de una sesión (Session File Backups), del más
        nuevo al más viejo, con la nota de lo que se cambió en cada uno. Solo
        lee."""
        from . import respaldos
        lista = respaldos.listar(_existe(sesion))
        return {"respaldos": lista, "texto": respaldos.texto(lista).splitlines()}

    @herramienta
    def deshacer(sesion: str, cual: str = "") -> dict:
        """Vuelve la sesión de trabajo al último respaldo de trarin (o al que
        contenga 'cual' en el nombre). Lo que había no se pierde: queda como
        <nombre>.deshecho.<fecha>.ptx en Session File Backups. Anota en las
        notas."""
        from . import respaldos
        return respaldos.deshacer(_existe(sesion), cual or None)

    @herramienta
    def revisar(ruta: str) -> dict:
        """Revisión (lint) de una sesión de Pro Tools sin abrirla: errores que
        Pro Tools mostraría rotos (regiones de audio con largo cero o fuera de su
        archivo, listas con cantidad distinta de sus bloques, mapa de tempo que
        no cuadra, clips MIDI con las notas fuera de su ventana, ancla de la
        línea de tiempo distinta de 0 en un show, archivos de audio que faltan)
        y avisos (regiones con la forma antigua de trarin, clips que cruzan un
        marcador, huecos largos). Correr después de cada escritura. Solo lee."""
        from .revision import revisar as rv, texto as tx
        r = rv(_existe(ruta))
        return {"ok": r["ok"], "errores": r["errores"], "avisos": r["avisos"], "revisado": r["revisado"],
                "texto": tx(r).splitlines()}

    @herramienta
    def comparar_con_original(ruta: str, cancion: str, original: str, tolerancia_ms: float = 50.0) -> dict:
        """Compara una canción del show con la sesión de la que salió: cuántos
        clips del original están en el show y en qué pista quedaron, cuáles
        faltan, cuáles están muteados en el show, cuáles quedaron en otro lugar,
        qué hay en el show que no viene del original (grabaciones agregadas),
        qué pistas del original no se llevaron y qué faders cambiaron. Los
        clips se reconocen por archivo, pedazo y largo; la alineación es el
        corrimiento más repetido. Solo lee."""
        from . import origen as O
        r = O.comparar(_existe(ruta), cancion, _existe(original), tolerancia_ms / 1000)
        return {**{k: v for k, v in r.items() if k not in ("faltan", "muteados_en_show", "movidos", "agregados_en_show")},
                "faltan": len(r["faltan"]), "muteados_en_show": len(r["muteados_en_show"]), "movidos": len(r["movidos"]),
                "agregados_en_show": len(r["agregados_en_show"]), "texto": O.texto(r).splitlines()}

    @herramienta
    def uniones(ruta: str, formato: str = "texto") -> dict:
        """Los bordes entre las canciones de un show: por cada par seguido, dónde
        termina el último audio de una (y en qué pistas), el marcador de la
        siguiente, dónde empieza su primer audio, el hueco entre ambos, lo mismo
        para el MIDI, y el tempo y compás a cada lado; los huecos sin ningún clip
        y los clips que cruzan un marcador; y por canción, cómo caen el audio, el
        MIDI y la automatización respecto de su marcador. Es lo que se revisa al
        cambiar el orden o la separación del show. Solo lee.
        formato: "texto" (liviano) o "datos" (cada campo)."""
        from . import uniones as U
        from .comun import leer_comun
        c = leer_comun(_existe(ruta))
        u = U.uniones(c)
        pc = U.por_cancion(c)
        if formato == "datos":
            u["por_cancion"] = pc
            return u
        return {"canciones": u["canciones"], "uniones": U.texto(u).splitlines(),
                "por_cancion": U.texto_por_cancion(pc).splitlines()}

    @herramienta
    def leer_sesion(ruta: str, modelo: str = "comun") -> dict:
        """El modelo entero de una sesión (.ptx, .als o .flp). Pesa mucho en un
        show grande: preferir resumen_sesion y detalle_pista. modelo: "comun"
        (trarin/1, igual para los tres programas) o "nativo". Solo lee."""
        from .comun import leer_comun
        from .__main__ import leer
        if modelo == "comun":
            return leer_comun(_existe(ruta))
        if modelo == "nativo":
            return json.loads(json.dumps(leer(_existe(ruta)), default=str))
        raise ValueError('modelo debe ser "comun" o "nativo"')

    @herramienta
    def paneo_live(set_live: str) -> dict:
        """Paneo de cada pista de audio de un set de Ableton Live (.als), por
        nombre de pista y de archivo (de −1 izquierda a 1 derecha). Solo lee."""
        from .consolidar import paneos_live
        return paneos_live(_existe(set_live))

    # ------------------------------------------------------------ notas del proyecto

    @herramienta
    def notas(sesion: str) -> dict:
        """Las notas del proyecto (trarin/notas.md junto a la sesión): decisiones,
        lo hecho y lo pendiente. Leerlas al empezar a trabajar en un proyecto."""
        from . import notas as N
        sesion = _existe(sesion)
        return {"archivo": str(N.archivo(sesion)), "texto": N.leer(sesion) or "(todavía no hay notas)"}

    @herramienta
    def anotar(sesion: str, texto: str, seccion: str = "Decisiones") -> dict:
        """Agrega una línea con fecha a las notas del proyecto. seccion:
        "Decisiones", "Hecho" o "Pendiente". Para dejar registradas las
        decisiones de la persona (p. ej. «bus 7-8: ambientes y sintes»)."""
        from . import notas as N
        if seccion not in ("Decisiones", "Hecho", "Pendiente"):
            raise ValueError('seccion: "Decisiones", "Hecho" o "Pendiente"')
        return {"archivo": N.anotar(_existe(sesion), texto, seccion)}      # no crea notas de una sesión que no existe

    # ------------------------------------------------------------ shows

    @herramienta
    def compatibilidad(sesiones: list[str]) -> dict:
        """Antes de armar un show: qué tan compatibles son varias sesiones de Pro
        Tools (en el orden del show): frecuencias, tempos, pistas que coinciden
        (propuesta de match), ruteo y plugins. Solo lee."""
        from . import compatibilidad as C
        inf = C.informe([_existe(s) for s in sesiones])
        return {"informe": inf, "texto": C.texto(inf)}

    @herramienta
    def planear_show(show: dict) -> dict:
        """Plan de tiempo de un show sin escribir nada: inicio de cada canción,
        mapa de tempo, compases y marcadores. 'show' es el JSON de `trarin show`
        ({"canciones": [{"sesion": ..., "fin_compas": ...}], "separacion": ...,
        "cambio_tempo": ..., "base": ..., "match": ..., "buses_show": ...})."""
        from .show import planear, texto
        plan = planear(_rutas_dentro(show))
        return {"plan": _sin_internos(plan), "texto": texto(plan)}

    @herramienta
    def armar_show(show: dict, salida: str) -> dict:
        """Escribe la sesión de Pro Tools del show en 'salida' (un .ptx nuevo).
        Corre como trabajo: devuelve su id (ver trabajo_esperar)."""
        from . import trabajos
        ident = trabajos.lanzar("armar_show", {"show": _rutas_dentro(show), "salida": str(_salida_nueva(salida))},
                                despues="verificar")
        return {"trabajo": ident}

    # ------------------------------------------------------------ cambiar una sesión

    @herramienta
    def plan_consolidar(sesion: str, reglas: dict | str) -> dict:
        """Muestra, sin escribir, cómo quedaría consolidar: qué pistas del mismo
        instrumento van a cada pista nueva (L/C/R por paneo, estéreo aparte, una
        más cuando suenan juntas), qué se quita y qué MIDI se junta. 'reglas' es
        el objeto o la ruta de un JSON (ver trarin/consolidar.py: canciones,
        categorias, rutas, auxiliares, borrar, midi, normalizar_db; el paneo de
        Live sale de "live" o de "live_carpeta" + "live_buscar")."""
        from .comun import leer_comun
        from . import consolidar as K
        plan = K.planear(leer_comun(_existe(sesion)), _reglas(reglas))
        return {"texto": K.texto(plan), "nuevas": {n: {"fuentes": x["fuentes"], "paneo": x["paneo"],
                                                      "canales": x["canales"]} for n, x in plan["nuevas"].items()},
                "midi": plan["midi"], "quitar": plan["quitar"] + plan["quitar_midi"] + plan["borrar"],
                "avisos": plan["avisos"]}

    @herramienta
    def consolidar(sesion: str, reglas: dict | str, salida: str) -> dict:
        """Escribe la sesión consolidada en 'salida' (un .ptx nuevo): las pistas
        del mismo instrumento de distintas canciones pasan a pocas pistas, con el
        clip gain normalizado, la automatización por canción, plugins, buses,
        auxiliares y grupos. Mostrar antes plan_consolidar. Corre como trabajo."""
        from . import trabajos
        ident = trabajos.lanzar("consolidar", {"sesion": _existe(sesion), "reglas": _reglas(reglas),
                                               "salida": str(_salida_nueva(salida))},
                                despues="verificar")
        return {"trabajo": ident}

    @herramienta
    def plan_grupos(sesion: str, reglas: dict | str) -> dict:
        """Muestra, sin escribir, qué pistas irían a cada grupo. reglas:
        {"grupos": [{"nombre", "patron", "tipo": "ambos"|"mezcla"}], "grupo_midi": "MIDI"}."""
        from .comun import leer_comun
        from .protools.grupos import grupos_por_nombre
        r = _reglas(reglas)
        pistas = [(x["nombre"], x["tipo"]) for x in leer_comun(_existe(sesion))["pistas"]]
        grupos = grupos_por_nombre(pistas, r["grupos"], r.get("grupo_midi"))
        sueltas = sorted({n for n, t in pistas if t in ("audio", "midi", "instrumento")} - {x for g in grupos for x in g["pistas"]})
        return {"grupos": grupos, "sin_grupo": sueltas}

    @herramienta
    def crear_grupos(sesion: str, reglas: dict | str, salida: str) -> dict:
        """Escribe en 'salida' (un .ptx nuevo) la sesión con los grupos de
        plan_grupos. Verifica lo escrito y lo anota en las notas."""
        from .comun import leer_comun
        from .protools.descifrado import leer_descifrado
        from .protools.grupos import agregar_grupos, grupos_por_nombre
        from .protools.reconstruccion import cifrar
        from .vistas import tras_escribir
        r = _reglas(reglas)
        p = _salida_nueva(salida)
        pistas = [(x["nombre"], x["tipo"]) for x in leer_comun(_existe(sesion))["pistas"]]
        grupos = grupos_por_nombre(pistas, r["grupos"], r.get("grupo_midi"))
        escribir_bytes(p, cifrar(agregar_grupos(leer_descifrado(sesion), grupos)))
        return {"salida": str(p), "grupos": [g["nombre"] for g in grupos], **tras_escribir(sesion, str(p), "grupos")}

    @herramienta
    def revisar_midi(sesion: str) -> dict:
        """Clips MIDI que Pro Tools muestra vacíos aunque tengan notas (región y
        notas con distinta convención de posición) y cuántos se pueden reparar.
        Solo lee."""
        from .protools.midi_revision import revisar_midi as revisar
        return revisar(_existe(sesion))

    @herramienta
    def reparar_midi(sesion: str, salida: str) -> dict:
        """Escribe en 'salida' (un .ptx nuevo) la sesión con los clips MIDI vacíos
        reparados (ver revisar_midi). No mueve notas ni clips."""
        from .protools.descifrado import leer_descifrado
        from .protools.midi_revision import reparar_desplazamientos, revisar_midi as revisar
        from .protools.reconstruccion import cifrar
        from .vistas import tras_escribir
        p = _salida_nueva(salida)
        d, n = reparar_desplazamientos(leer_descifrado(_existe(sesion)))
        escribir_bytes(p, cifrar(d))
        return {"salida": str(p), "regiones_reparadas": n, "despues": revisar(str(p)),
                **tras_escribir(sesion, str(p), f"MIDI: {n} clips vacíos reparados")}

    @herramienta
    def ordenar_pistas(sesion: str, salida: str = "", orden: list[str] | None = None,
                       grupos: list[str] | None = None, plan: bool = True) -> dict:
        """Cambia el orden de las pistas de un .ptx. 'orden': nombres de TODAS las
        pistas en el orden nuevo; o 'grupos': nombres de grupos de la sesión, y el
        orden queda master y auxiliares, audio por grupo (y por su primer clip), MIDI
        por grupo. Con plan=True (por omisión) solo devuelve el orden; con plan=False
        escribe 'salida' (un .ptx nuevo) y verifica que cada pista conserve sus clips,
        notas y mezcla."""
        from .comun import leer_comun
        from .protools.descifrado import leer_descifrado
        from .protools.pistas_orden import orden_por_grupos, reordenar, verificar_orden
        from .protools.reconstruccion import cifrar
        from .vistas import tras_escribir
        c = leer_comun(_existe(sesion))
        if bool(orden) == bool(grupos):
            raise ValueError("indicar 'orden' o 'grupos' (uno de los dos)")
        de = {}
        if grupos:
            orden, de = orden_por_grupos(c, grupos)
        filas = [{"pista": n, "grupo": de.get(n)} for n in orden]
        if plan:
            return {"orden": filas}
        p = _salida_nueva(salida)
        escribir_bytes(p, cifrar(reordenar(leer_descifrado(sesion), orden)))
        problemas = verificar_orden(c, leer_comun(str(p)), orden)
        if problemas:
            p.unlink()
            raise ValueError(f"la verificación falló, no se escribió: {problemas}")
        return {"salida": str(p), "orden": filas, **tras_escribir(sesion, str(p), "pistas reordenadas")}

    @herramienta
    def salidas_midi(sesion: str, cambios: dict | None = None, salida: str = "") -> dict:
        """Puerto y canal de salida de las pistas MIDI. Sin 'cambios' solo los lee.
        cambios: {pista: {"canal": 1..16, "puerto"?: nombre}} (por omisión el puerto
        que ya tiene; una pista sin salida toma como plantilla otra con ese puerto);
        escribe 'salida' (un .ptx nuevo)."""
        from .protools.descifrado import leer_descifrado
        from .protools.reconstruccion import cifrar
        from .protools import salidas_midi as S
        d = leer_descifrado(_existe(sesion))
        if not cambios:
            return {"salidas": S.leer_salidas(d)}
        p = _salida_nueva(salida)
        escribir_bytes(p, cifrar(S.cambiar_salidas(d, cambios)))
        despues = S.leer_salidas(leer_descifrado(str(p)))
        mal = [k for k, v in cambios.items() if (despues.get(k) or {}).get("canal") != int(v["canal"])]
        if mal:
            p.unlink()
            raise ValueError(f"la verificación falló, no se escribió: {mal}")
        return {"salida": str(p), "salidas": {k: despues[k] for k in cambios}}

    @herramienta
    def golpes_a_midi(sesion: str, pista: str, cancion: str = "", desde_compas: int = 0, hasta_compas: int = 0,
                      nota: int = 36, grilla: str = "1/16", fase: str = "auto", destino: str = "",
                      salida: str = "", mid: str = "", plan: bool = True) -> dict:
        """Golpes de percusión de una pista de audio (kultrun, bombo: ataques claros)
        → una nota MIDI por golpe, con la fuerza en la velocidad y el largo de lo que
        suena, cuantizada a 'grilla' ('no' = sin cuantizar; fase 'auto' corre la grilla
        a los golpes). Tramo: 'cancion' (marcador) y compases, o toda la pista. Con
        plan=True (por omisión) solo describe lo encontrado; con plan=False escribe
        'salida' (un .ptx nuevo; las notas van a la pista MIDI 'destino', por omisión
        «<pista> MIDI», que se crea si no existe) y/o 'mid' (un .mid nuevo)."""
        from . import golpes as G
        from .comun import leer_comun
        from .vistas import tras_escribir
        pl = G.planear(_existe(sesion), pista, cancion=cancion or None, desde_compas=desde_compas or None,
                       hasta_compas=hasta_compas or None, nota=nota, grilla=grilla, fase=fase)
        res = {**G.publico(pl), "texto": G.texto(pl)}
        if plan:
            return res
        if not salida and not mid:
            raise ValueError("indicar 'salida' (.ptx) o 'mid'")
        if salida:
            p = _salida_nueva(salida)
            res["escrito"] = G.escribir(pl, str(p), destino or None)
            res.update(tras_escribir(sesion, str(p), f"MIDI desde los golpes de {pista}"))
        if mid:
            res["mid"] = G.escribir_mid(pl, str(_salida_nueva(mid)), leer_comun(sesion)["tempo"])
        return res

    @herramienta
    def cruces(sesion: str, salida: str = "", pistas: list[str] | None = None, largo_ms: float = 20.0,
               tolerancia_ms: float = 1.0, curva: str = "potencia", plan: bool = True) -> dict:
        """Crossfades en los clips de audio pegados (o con un hueco o superposición de
        hasta tolerancia_ms) de las pistas indicadas (por omisión, todas las de audio):
        centrados en la unión, curva 'potencia' (Equal Power) o 'lineal' (Equal Gain).
        No toca uniones que ya tienen un fundido; cruza también clips muteados; en
        estéreo con cortes distintos por canal, cruza cada canal. Con plan=True (por
        omisión) solo lista las uniones; con plan=False escribe 'salida' (un .ptx nuevo)
        y verifica cada cruce."""
        from .protools import cruces as X
        from .protools.descifrado import leer_descifrado
        from .vistas import tras_escribir
        pl = X.planear(leer_descifrado(_existe(sesion)), pistas, largo_ms, tolerancia_ms, curva=curva)
        if plan:
            return {**X.publico(pl), "texto": X.texto(pl)}
        p = _salida_nueva(salida)
        n = X.escribir(sesion, str(p), pl)
        faltan = X.verificar(str(p), pl)
        if faltan:
            p.unlink()
            raise ValueError(f"la verificación falló, no se escribió: {faltan[:10]}")
        return {"salida": str(p), "cruces": n, "texto": X.texto(pl),
                **tras_escribir(sesion, str(p), f"{n} crossfades en clips pegados")}

    @herramienta
    def escribir_sesion(comun: dict, plantilla: str, salida: str) -> dict:
        """Aplica un modelo común editado (leído con leer_sesion) sobre una copia
        de 'plantilla' y la guarda en 'salida' (archivo nuevo, misma extensión)."""
        from .comun import aplicar
        plantilla = _existe(plantilla)
        p = _salida_nueva(salida)
        if p.suffix.lower() != Path(plantilla).suffix.lower():
            raise ValueError("la salida debe tener la misma extensión que la plantilla")
        aplicar(comun, plantilla, str(p))
        out = {"salida": str(p)}
        if p.suffix.lower() == ".ptx":
            from .vistas import tras_escribir
            out.update(tras_escribir(plantilla, str(p), "escribir"))
        return out

    # ------------------------------------------------------------ audio

    @herramienta
    def proponer_tempo(ruta: str, pista: str = "", cancion: str = "", salida: str = "",
                       minimo: float = 40.0, maximo: float = 200.0) -> dict:
        """Propone el tempo de una sesión de Pro Tools midiendo una pista de
        percusión (la indicada o, por defecto, la de kultrun/bombo con más
        audio): bpm, confianza, acento, tempo por tramos, dónde cae el primer
        pulso, a cuántos ms del pulso cae la negra más cercana de la grilla
        actual y si la grilla actual es el mismo pulso contado distinto (95 =
        126,67 × 3/4). En una sesión suelta propone un tempo único con el tick
        0 en un pulso (ancla); en un show o con 'cancion', un cambio de tempo en
        el pulso más cercano de la grilla actual. Solo propone; con 'salida'
        escribe una copia con ese tempo y la revisa."""
        from . import tempo_propuesto as TP
        r = TP.proponer(_existe(ruta), pista or None, cancion or None, None, None, minimo, maximo)
        out = {k: v for k, v in r.items() if k not in ("candidatos",)}
        out["texto"] = TP.texto(r).splitlines()
        if salida:
            out["escrito"] = str(_salida_nueva(salida))
            out["verificacion"] = TP.escribir(r, out["escrito"])["verificacion"]
        return out

    @herramienta
    def medir_bpm(audios: list[str], minimo: float = 60, maximo: float = 200) -> dict:
        """Calcula el tempo de uno o más WAV (mejor una pista de percusión, como
        el bombo): pulso, primer pulso y tempo por tramos. Corre como trabajo."""
        from . import trabajos
        return {"trabajo": trabajos.lanzar("bpm", {"audios": [_existe(a) for a in audios],
                                                   "minimo": minimo, "maximo": maximo})}

    @herramienta
    def convertir_audio(entrada: str, salida: str, frecuencia: int, bits: int = 0, mono: bool = False) -> dict:
        """Cambia la frecuencia de muestreo de un WAV (soxr, calidad muy alta).
        mono=True: un archivo por canal (.L.wav/.R.wav), como los usa Pro Tools.
        Corre como trabajo; falla sin escribir si alguno de los archivos de
        salida ya existe."""
        from . import audio, trabajos
        _salida_nueva(salida if salida.lower().endswith(".wav") else salida + ".wav")
        salida = str(Path(salida).resolve())
        hay = [str(r) for r in audio.destinos(salida, audio.info(_existe(entrada))["canales"], mono) if r.exists()]
        if hay:
            raise ValueError("ya existe: " + ", ".join(hay) + " (elija otro nombre)")
        return {"trabajo": trabajos.lanzar("convertir_audio", {"entrada": _existe(entrada), "salida": salida,
                                                                 "frecuencia": frecuencia, "bits": bits or None,
                                                                 "mono": mono})}

    @herramienta
    def convertir_sesion(origen: str, salida: str, audio_exportado: str = "") -> dict:
        """Pasa un proyecto de FL Studio (.flp) a una sesión NUEVA de Pro Tools
        (.ptx, 48 kHz), sin los plugins: tempo, compás, marcadores y cada canal con
        notas como pista de instrumento vacía con sus clips MIDI (un clip por cada
        aparición del patrón en la playlist; los clips cortados llevan solo su
        tramo). No pasan: plugins, mezclador (inserts, volumen, paneo),
        automatización ni, por ahora, los clips de audio de la playlist; todo eso
        viene en 'avisos'. Falla sin escribir si 'salida' ya existe.
        audio_exportado: carpeta con el export de FL Studio de ese proyecto con
        «Split mixer tracks» («…_Insert N.wav»); cada canal suma una pista de audio
        con el archivo de su insert (ver repartir_inserts). Necesita una plantilla
        con un archivo de audio; con la de trarin todavía no pasa y se avisa."""
        from .convertir import ErrorConversion, a_protools
        from .vistas import tras_escribir
        p = _salida_nueva(salida)
        try:
            informe = a_protools(_existe(origen), str(p), None, _existe(audio_exportado) if audio_exportado else None)
        except ErrorConversion as e:
            raise ValueError(str(e)) from e
        return {**informe, **tras_escribir(None, str(p), "convertida desde FL Studio")}

    @herramienta
    def repartir_inserts(origen: str, salida: str) -> dict:
        """Copia NUEVA de un proyecto de FL Studio (.flp) con cada canal que suena en
        un insert propio del mezclador, para exportar desde FL Studio un audio por
        canal (Export con «Split mixer tracks»). Mueve a un insert libre los canales
        que van al Master o comparten insert; esos salen secos, sin los efectos del
        insert que tenían ('avisos' dice cuáles). No toca el original. Devuelve el
        insert de cada canal. Falla sin escribir si 'salida' ya existe."""
        from .convertir import ErrorConversion, repartir_inserts as repartir
        p = _salida_nueva(salida)
        try:
            return repartir(_existe(origen), str(p))
        except ErrorConversion as e:
            raise ValueError(str(e)) from e

    # ------------------------------------------------------------ grabar

    @herramienta
    def entradas_audio() -> dict:
        """Las interfaces de audio del computador: entradas (micrófonos) y salidas,
        con sus canales, su frecuencia y cuál usa el sistema. No graba ni abre nada."""
        # en otro proceso: la lista de sounddevice queda fija al cargarlo, y así ve lo recién conectado
        import os
        import subprocess
        import sys
        r = subprocess.run([sys.executable, "-m", "trarin", "entradas", "--json"], capture_output=True, text=True,
                           encoding="utf-8", timeout=40, stdin=subprocess.DEVNULL,
                           cwd=str(Path(__file__).resolve().parent.parent), env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            raise ValueError((r.stderr.strip().splitlines() or ["no se pudo consultar el audio"])[-1])
        return json.loads(r.stdout)

    @herramienta
    def grabar(nombre: str, entradas: list[int] | None = None, nombres: list[str] | None = None, interfaz: str = "",
               proyecto: str = "", carpeta: str = "", frecuencia: int = 48000, bits: int = 24, maximo_s: float = 600,
               espera_s: float = 3, bpm: float = 0, compas: str = "4/4", cuenta: int = 1, solo_cuenta: bool = False,
               volumen_db: float = -18, referencia: str = "", referencia_db: float = -6, referencia_desde_s: float = 0,
               capas: list[dict] | str = "",
               salidas: list[int] | None = None, interfaz_salida: str = "",
               ajuste_ms: float | None = None) -> dict:
        """Graba desde el micrófono o la interfaz, un WAV mono por entrada, y mide
        mientras graba: nivel, saturación y golpes, una línea por segundo. Solo
        cuando la persona lo pide. Corre como trabajo: seguirlo con
        trabajo_esperar y terminar con grabar_parar (o solo, al llegar a
        maximo_s). Nunca pisa una toma: numera nombre_toma1, nombre_toma2…
        entradas: números desde 1 (por omisión [1]); nombres: uno por entrada
        («cuero», «sala»). interfaz: parte del nombre, p. ej. "MOTU" (por omisión
        la del sistema; ver entradas_audio). proyecto: sesión o carpeta del
        proyecto; las tomas van a trarin/tomas junto a ella. carpeta: otra
        carpeta. Sin ninguna, van a la general (TRARIN_TOMAS o ~/.trarin/tomas).
        espera_s: segundos de aviso antes de partir. bits: 16, 24 o 32.
        Metrónomo, con bpm mayor que 0: compas ("4/4", "3/4", "6/8": el bpm cuenta
        los tiempos que dice el compás), cuenta (compases de cuenta previa),
        solo_cuenta (calla al empezar a grabar) y volumen_db.
        referencia: un WAV que suena mientras se graba (una base, otra toma, una
        mezcla de `escuchar`), con referencia_db y desde referencia_desde_s;
        parte junto con la toma, después de la cuenta si hay bpm. No se graba en
        el archivo, salvo lo que se cuele por el micrófono: mejor con audífonos.
        capas: para grabar encima de varias tomas ya hechas (en vez de
        'referencia'); una lista de {"archivo", "db": 0, "paneo": 0 (-100 izquierda
        a 100 derecha), "callada": false, "desde_s": 0} o la receta .json de
        mezclar_capas. La toma nueva queda alineada con ellas y pasa a ser otra capa.
        salidas (canales, por omisión 1 y 2) e interfaz_salida (por omisión la
        misma): por dónde suenan metrónomo y referencia. La toma parte en el
        primer tiempo o al inicio de la referencia, según la latencia que informa
        el sistema más ajuste_ms (positivo si las tomas quedan atrasadas; por
        omisión TRARIN_AJUSTE_MS). En Windows, nombrar la interfaz para que use
        ASIO: sin él la partida varía unos 15 ms de una toma a otra."""
        from . import audio, grabacion, trabajos
        ent = entradas or [1]
        if proyecto and not carpeta:
            _existe(proyecto)
        destino = _dentro(grabacion.carpeta_tomas(carpeta, proyecto))
        rutas = [str(r) for r in grabacion.rutas_toma(destino, nombre, ent, nombres)]
        met = None
        if bpm > 0:
            grabacion.Metronomo(frecuencia, bpm, compas)        # un compás o bpm malo falla aquí, no en el trabajo
            met = {"bpm": bpm, "compas": compas, "cuenta": cuenta, "solo_cuenta": solo_cuenta,
                   "volumen_db": volumen_db}
        ref = None
        if referencia and capas:
            raise ValueError("indicar 'referencia' o 'capas', no ambas")
        if referencia:
            ref = [{"archivo": referencia, "db": referencia_db, "desde_s": referencia_desde_s}]
        elif capas:
            ref = [{k: v for k, v in c.items() if k != "nombre"} for c in _capas(capas)]
        for c in ref or []:
            audio.info(_existe(c["archivo"]))                   # un archivo que no es WAV falla aquí
        return {"trabajo": trabajos.lanzar("grabar", {"rutas": rutas, "entradas": ent, "nombres": nombres,
                                                      "interfaz": interfaz, "frecuencia": frecuencia, "bits": bits,
                                                      "maximo_s": maximo_s, "espera_s": espera_s, "metronomo": met,
                                                      "referencia": ref, "salidas": salidas,
                                                      "interfaz_salida": interfaz_salida, "ajuste_ms": ajuste_ms}),
                "archivos": rutas}

    @herramienta
    def grabar_parar(id: str) -> dict:
        """Termina una grabación en curso: cierra los archivos y devuelve por
        entrada el pico, la saturación (y en qué segundos), los golpes con su
        nivel, cómo cayeron contra el metrónomo y un consejo de ganancia."""
        from . import trabajos
        return trabajos.parar_grabacion(id)

    @herramienta
    def cortar_golpes(toma: str, plan: bool = True, carpeta: str = "", nombre: str = "", capas: int = 3) -> dict:
        """Corta una toma de golpes sueltos en un WAV por golpe, para un sampler:
        nombre_suave_01.wav, nombre_medio_01.wav, nombre_fuerte_01.wav… con el
        nivel original y fundidos cortos. Deja fuera, diciendo por qué, los que
        saturan y los que el golpe siguiente les corta la cola; avisa los que
        suenan distinto a los demás. plan=True (por omisión) solo muestra; con
        plan=False escribe en una carpeta nueva (<toma>_golpes al lado, o
        'carpeta'). capas: grupos de fuerza, hasta 3; usa menos si los golpes no
        se distinguen. La toma no se toca."""
        from . import tomas
        return tomas.cortar(_existe(toma), str(_dentro(carpeta)) if carpeta else "", nombre, capas, plan)

    @herramienta
    def comparar_tomas(tomas: list[str], bpm: float = 0, compas: str = "4/4") -> dict:
        """Ordena varias tomas WAV de lo mismo, de mejor a peor, y dice por qué:
        saturación (y en qué segundo), golpes disparejos y dónde se cae o corre el
        pulso. bpm: si se grabaron con metrónomo, mide contra él. Solo lee."""
        from .tomas import comparar
        return comparar([_existe(t) for t in tomas], bpm, compas)

    @herramienta
    def mezclar_capas(capas: list[dict] | str, salida: str, frecuencia: int = 48000) -> dict:
        """Junta varias tomas en un WAV estéreo nuevo, cada una con su volumen y su
        paneo, para escuchar cómo va. capas: lista de {"archivo", "db": 0,
        "paneo": 0 (-100 izquierda a 100 derecha), "callada": false, "desde_s": 0},
        o la receta .json de una mezcla anterior. Deja la receta al lado
        (<salida>.json): sirve para remezclar y como 'capas' de grabar."""
        from . import tomas
        return tomas.mezclar_capas([{k: v for k, v in c.items() if k != "nombre"} for c in _capas(capas)],
                                   str(_salida_nueva(salida)), frecuencia)

    @herramienta
    def hacer_loop(capas: list[dict] | str, salida: str, desde_compas: int, hasta_compas: int, veces: int = 8,
                   bpm: float = 0, compas: str = "4/4") -> dict:
        """Repite unos compases (los dos incluidos, contados desde 1) de una o más
        tomas en un WAV nuevo, para grabar encima: pasarlo después en 'capas' de
        grabar. bpm: el de la grabación con metrónomo; sin bpm, los compases se
        sacan del pulso de lo tocado (aproximado). capas: como en mezclar_capas."""
        from . import tomas
        return tomas.hacer_loop([{k: v for k, v in c.items() if k != "nombre"} for c in _capas(capas)],
                                str(_salida_nueva(salida)), desde_compas, hasta_compas, veces, bpm, compas)

    @herramienta
    def seguir_pulso(toma: str, bpm: float = 0, compas: str = "4/4", primer_tiempo_s: float = -1) -> dict:
        """El pulso de una toma tocada libre, golpe a golpe: bpm, los compases con
        su segundo y su tempo, y qué tan seguro es. Puede hallar el doble o la
        mitad: indicar bpm (aproximado, en los tiempos del compás) para guiarlo, y
        primer_tiempo_s, un segundo donde cae un «uno». Solo lee."""
        from . import pulso
        r = pulso.seguir(_existe(toma), bpm, compas, primer_tiempo_s)
        r["pulsos"] = len(r.pop("pulsos_s"))
        return r

    @herramienta
    def tomas_a_sesion(capas: list[dict] | str, salida: str, bpm: float = 0, compas: str = "4/4", tempo_de: str = "",
                       primer_tiempo_s: float = -1) -> dict:
        """Pasa tomas WAV a una sesión NUEVA de Pro Tools (.ptx, 48 kHz): una pista
        por capa, alineadas, con su nombre, volumen, paneo y mute; el audio se copia
        a «Audio Files» junto a ella. capas: lista de {"archivo", "nombre", "db",
        "paneo", "callada", "desde_s"} o la receta de mezclar_capas. bpm: tempo
        fijo, si se grabó con metrónomo. tempo_de: una toma tocada libre, para que
        la grilla la siga con un cambio de tempo por compás (ver seguir_pulso; ahí
        bpm y primer_tiempo_s son guías). El audio no se estira."""
        from . import sesion_tomas
        from .vistas import tras_escribir
        p = _salida_nueva(salida)
        r = sesion_tomas.escribir(_capas(capas), str(p), bpm, compas, _existe(tempo_de) if tempo_de else "", primer_tiempo_s)
        return {**r, **tras_escribir(None, str(p), "armada desde tomas")}

    # ------------------------------------------------------------ componer

    @herramienta
    def componer_midi(receta: dict | str, salida: str, mp3: bool = False) -> dict:
        """Escribe un .mid NUEVO desde una receta en texto simple (o la ruta de un
        .json con ella) y deja la receta al lado (<salida>.json), para cambiarla y
        volver a componer. Una pista MIDI por instrumento. Ejemplo:
        {"bpm": 90, "compas": "3/4", "soltura": {"ms": 6, "fuerza": 8}, "pistas": [
          {"nombre": "Kultrun", "orden": "A*3 B", "patrones": {
             "A": {"grilla": "1/8", "golpes": {"36": "X.x.x."}},
             "B": {"grilla": "1/8", "golpes": {"36": "X.xxxx", "38": "....o."}}}},
          {"nombre": "Bajo", "veces": 2,
           "notas": "D2:1/4. A2:1/8 D2:1/4 | [D2 A2]:1/2! -:1/4"}]}
        bpm: cuenta los tiempos que dice el compás (en 6/8, corcheas).
        Cada pista: 'notas' o 'golpes', con 'veces'; o 'patrones' y 'orden'. Un
        patrón es un texto de notas, un objeto, o {"orden": "a*7 b"} para juntar
        otros. Opcionales: canal (1 a 16), fuerza (la normal, 90), soltura propia.
        orden: "A*3 B -*2" (- es un compás de silencio); A[1-6] toma esos compases;
        A@70% baja la fuerza; A*4@50>100% crece a lo largo de las cuatro vueltas.
        secciones, en la receta: {"Vuelta": "Dm*2 C G", "Forma": "Vuelta@60% Vuelta"},
        órdenes que comparten las pistas; cada nombre se busca primero en los
        patrones de la pista, así cada una toca la misma forma a su manera.
        curvas, en un patrón o en una pista con notas sueltas: {"expresion":
        "40>110:1/2 110:1/2", "modulacion": "0>90:1", "pitch": "-1>0:1/8 0:1/2+3/8"}
        (pitch en semitonos; también pedal y cc74…): a>b va de uno a otro, un valor
        solo lo fija, - no lo toca; llenan compases y se repiten. Expresión para que
        una nota larga crezca; que el control haga algo depende del instrumento, y
        rango_pitch (2) tiene que ser el que él tenga.
        notas: nota:duración separadas por espacios. C4 = 60, F#3, Bb2 o número;
        [C4 E4] acorde; - silencio. Duración: 1/4, 1/8. (puntillo), 1/8t
        (tresillo), 1/2+1/8 (ligadura); sin ella, la anterior. Al final: ! acento,
        ? suave, @90 fuerza exacta.
        golpes: {nota: pasos} sobre 'grilla' (por omisión 1/16): X fuerte, x normal,
        o suave, - sigue sonando, . silencio; las líneas cortas se repiten.
        | comprueba que el compás esté completo; cada patrón llena compases enteros.
        soltura: variación al azar del momento (ms) y la fuerza, repetible con
        'semilla'. mp3=True, solo si la persona pide oírla: deja además
        <salida>.mp3 con instrumentos genéricos, según 'instrumento' ("flauta",
        "cuerdas"… o el número General MIDI), 'db' y 'paneo' de cada pista, que no
        van en el .mid."""
        from . import componer
        if isinstance(receta, str):
            receta = _existe(receta)
        return componer.escribir(receta, str(_salida_nueva(salida)), mp3)

    @herramienta
    def escuchar_midi(midi: str, salida: str = "", pistas: dict | None = None) -> dict:
        """Pasa un .mid a un MP3 (o WAV) NUEVO con instrumentos genéricos, para oírlo
        sin abrir un DAW. salida: por omisión, <midi>.mp3 al lado. Cada pista suena
        con lo que diga la receta que está junto al .mid; 'pistas' lo cambia sin
        tocarla: {"Melodia": {"instrumento": "clarinete", "db": -3, "paneo": 20}}.
        Sin instrumento, piano; el canal 10 es percusión. Hasta 10 minutos. Necesita
        FluidSynth y un banco .sf2 (si faltan, el error dice dónde ponerlos)."""
        from . import sonidos
        midi = _existe(midi)
        return sonidos.sonar(midi, str(_salida_nueva(salida or str(Path(midi).with_suffix(".mp3")))), pistas)

    @herramienta
    def audio_a_notas(toma: str, bpm: float = 0, compas: str = "4/4", grilla: str = "1/8", primer_tiempo_s: float = -1,
                      minimo_hz: float = 70, maximo_hz: float = 2000, mid: str = "") -> dict:
        """Una melodía grabada (tarareo, silbido, voz, un viento) → sus notas: segundo,
        largo, nota, cents de desafinación y nivel, y 'texto', la misma melodía como
        'notas' de componer_midi, en compases. Una nota a la vez: no sirve para
        acordes, percusión ni sonidos con varias alturas. Hasta 5 minutos.
        bpm (cuenta los tiempos del compás): el del metrónomo si lo hubo; sin él, el
        tempo se deduce y puede ser otro. primer_tiempo_s: segundo donde parte el
        primer compás (por omisión, 0 con bpm y la primera nota sin él). grilla: a qué
        se acomoda el ritmo del texto (1/8, 1/16, 1/8t…). minimo_hz y maximo_hz acotan
        la búsqueda si salen octavas equivocadas. mid: además escribe ese .mid NUEVO.
        Es un borrador: revisar 'avisos' y lo que suene raro, y preguntar si calza."""
        from . import melodia
        destino = str(_salida_nueva(mid)) if mid else ""
        r = melodia.transcribir(_existe(toma), bpm, compas, grilla, primer_tiempo_s, minimo_hz, maximo_hz)
        if destino:
            r["mid"] = melodia.a_midi(r, destino)["archivo"]
        return r

    @herramienta
    def midi_a_sesion(midi: str, salida: str) -> dict:
        """Pasa un .mid (de componer_midi o de otro programa) a una sesión NUEVA de Pro
        Tools (.ptx, 48 kHz): tempo, compás y una pista de instrumento vacía por cada
        pista con notas, con su nombre y su clip MIDI; falta ponerle el instrumento.
        No pasan los controles (expresión, modulación, pitch): se avisa."""
        from .convertir import midi_a_protools
        from .vistas import tras_escribir
        p = _salida_nueva(salida)
        r = midi_a_protools(_existe(midi), str(p))
        return {**r, **tras_escribir(None, str(p), "armada desde un MIDI")}

    # ------------------------------------------------------------ trabajos

    @herramienta
    def trabajo_esperar(id: str, segundos: int = 30, desde: int = 0) -> dict:
        """Espera hasta 'segundos' (máx. 40) a que un trabajo termine y devuelve
        su estado, las líneas nuevas del registro (desde la línea 'desde') y, al
        terminar, el resultado (con la verificación de lo escrito). Repetir con
        desde = 'siguiente' mientras siga «corriendo»."""
        from . import trabajos
        return trabajos.esperar(id, segundos, desde)

    @herramienta
    def trabajo_estado(id: str, desde: int = 0) -> dict:
        """Estado de un trabajo sin esperar (ver trabajo_esperar)."""
        from . import trabajos
        return trabajos.estado(id, desde)

    @herramienta
    def trabajo_matar(id: str) -> dict:
        """Detiene un trabajo que sigue corriendo."""
        from . import trabajos
        return trabajos.matar(id)

    @herramienta
    def trabajos_recientes(cuantos: int = 10) -> list:
        """Los últimos trabajos con su estado."""
        from . import trabajos
        return trabajos.listar(cuantos)

    return srv


def main():
    crear().run()
