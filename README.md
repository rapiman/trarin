# trarin

Lee sesiones de DAW y las vuelca a texto (JSON) que cualquier persona o IA puede
leer y editar; sobre esa representación arma shows (varias canciones en una sola
sesión, sin desfases de audio, MIDI ni mapa de tempo), revisa, compara, mide el
sonido y escribe los cambios de vuelta en una sesión nueva. También graba tomas,
compone MIDI desde texto y pasa ambas cosas a un DAW. Se usa por línea de
comandos o como servidor MCP, para trabajar una sesión conversando con una IA.

*Trarin* (mapudungun): amarrar, atar.

> Proyecto independiente. No está afiliado a Avid (Pro Tools), Ableton ni
> Image-Line (FL Studio), ni cuenta con su respaldo. Los formatos se descifraron
> mirando archivos propios; pueden fallar con versiones o casos no vistos.
> **Trabajar siempre con respaldo de las sesiones.**

## Estado

Versión 0.1 (alfa).

- **Pro Tools** `.ptx` (lectura y escritura): probado con 12.5 (Windows), 12.8,
  2019 y 2026 (Mac). La escritura está verificada abriendo los resultados en
  Pro Tools 12.
- **Ableton Live** `.als` (lectura y escritura): probado con Live 12.
- **FL Studio** `.flp` (lectura y escritura): probado con FL 12, 20 y 21.

Detalle por programa y decisiones abiertas en [`docs/arquitectura.md`](docs/arquitectura.md);
lo descifrado del formato de Pro Tools, con el grado de confianza de cada dato, en
[`docs/formato_ptx.md`](docs/formato_ptx.md) (también [Ableton](docs/formato_als.md) y
[FL Studio](docs/formato_flp.md)); cómo escribir un MIDI en texto, en
[`docs/componer.md`](docs/componer.md). Lo que viene, en [`ROADMAP.md`](ROADMAP.md);
lo hecho, en [`CHANGELOG.md`](CHANGELOG.md).

Qué se lee de una sesión de Pro Tools:

| Dato de la sesión                   | Estado    |
|-------------------------------------|-----------|
| Producto, versión, frecuencia       | listo     |
| Mapa de tempo (incluidas curvas)    | listo     |
| Compases (cambios de métrica)       | listo     |
| Marcadores y selecciones, con comentario | listo |
| Archivos de audio y regiones        | listo     |
| Pistas de audio (canales, colocaciones, mute de región) | listo |
| Fundidos (entrada, salida, cruzados, pendiente y curva) | listo |
| Clip gain (fijo y curvas)           | listo     |
| Grupos de clips (contenido y fundidos) | listo  |
| Timecode: cadencia, inicio y duración de sesión | listo |
| MIDI (regiones, notas, pistas, puerto y canal) | listo |
| Pistas de instrumento               | listo     |
| Volumen, paneo, mute, solo          | listo     |
| Envíos (destino y nivel)            | listo     |
| Plugins (cuáles hay en cada canal)  | listo     |
| Automatización (volumen, mute, paneo) | listo   |
| Entrada y salida de cada canal      | listo     |
| Estado de plugins: controles genéricos, preset, valores FabFilter | listo |
| Estado propio de otros plugins      | solo tamaño |
| Colores de pista, grupos, playlists alternativas | listo |
| Significado de cada parámetro en el estado propio de un plugin | no está en el archivo |

## Instalación

Requiere Python 3.10 o posterior. El núcleo no tiene dependencias; lo demás es
opcional:

```
git clone https://github.com/rapiman/trarin
cd trarin
pip install -e .              # leer y escribir sesiones
pip install -e ".[audio]"     # numpy y soxr: fichas, escuchar, bpm, golpes, nivelar, conversión de frecuencia
pip install -e ".[mp3]"       # lameenc: escuchar en MP3
pip install -e ".[grabar]"    # sounddevice: grabar desde el micrófono o la interfaz
pip install -e ".[mcp]"       # servidor MCP
pip install -e ".[yaml]"      # shows descritos en YAML
pip install -e ".[todo]"      # todo lo anterior
```

## Uso por línea de comandos

```
trarin leer "Mi canción.ptx" --resumen
trarin leer "Mi canción.ptx" -o "Mi canción.json"       # también .als y .flp; --yaml con pyyaml
trarin escribir tema.json --plantilla "Mi tema.als" -o "Mi tema v2.als"
trarin revisar show.ptx                                  # lo que Pro Tools mostraría roto
trarin compatibilidad "Canción 1.ptx" "Canción 2.ptx"   # antes de juntarlas
trarin show plan show.json                               # cómo quedarían las canciones juntas (solo lee)
trarin show armar show.json                              # escribe la sesión del show
trarin grupos show.ptx grupos.json -o show_grupos.ptx    # grupos de pistas por nombre
trarin consolidar show.ptx reglas.json -o show_v2.ptx    # junta pistas del mismo instrumento (--plan: solo muestra)
trarin bpm bombo.wav                                     # tempo de un audio
trarin convertir-audio voz.wav voz48 --frecuencia 48000 --mono   # voz48.L.wav y voz48.R.wav
trarin entradas                                          # interfaces de audio del computador
trarin grabar bombo --interfaz MOTU --entradas 1 --bpm 90   # graba y mide, con metrónomo (Ctrl+C termina)
trarin mezclar bombo.wav pifilka.wav@-6@-40 -o idea1.wav  # capas con volumen y paneo
trarin grabar voz --interfaz MOTU --capas idea1.json     # graba otra capa encima
trarin loop idea1.json -o vuelta.wav --desde 5 --hasta 8 --bpm 90   # repite unos compases
trarin sesion bombo.wav pifilka.wav -o tema.ptx --tempo-de bombo.wav --compas 3/4   # a Pro Tools, con su tempo
trarin tomas bombo_toma1.wav bombo_toma2.wav             # cuál quedó mejor y por qué
trarin cortar bombo_toma1.wav --escribir                 # un WAV por golpe, por fuerza, para un sampler
trarin componer idea.json -o idea.mid                    # MIDI desde una receta en texto (ver docs/componer.md)
trarin audio-a-notas tarareo.wav --bpm 90 --mid idea.mid   # las notas de una melodía grabada
trarin midi-a-sesion idea.mid -o idea.ptx                # a una sesión nueva de Pro Tools
trarin escuchar-midi idea.mid                            # a MP3, con instrumentos genéricos (FluidSynth, ver abajo)
trarin convertir tema.flp tema.ptx                       # de FL Studio a una sesión nueva de Pro Tools (--audio, ver abajo)
trarin repartir tema.flp -o tema_separado.flp            # cada canal en su insert, para exportar un audio por canal
```

`trarin escuchar-midi` (y `componer --mp3`) usa [FluidSynth](https://www.fluidsynth.org) y un banco
de sonidos General MIDI (`.sf2`), que se instalan aparte. Basta uno liviano como TimGM6mb (6 MB);
FluidR3 (148 MB) suena mejor y es opcional. Los busca en el PATH
y en `~/.trarin/sonidos`; `TRARIN_FLUIDSYNTH` y `TRARIN_BANCO` indican otros.

`trarin convertir` pasa el tempo, el compás, los marcadores y las notas (cada canal
con notas queda como pista de instrumento vacía, con un clip MIDI por cada aparición
del patrón en la playlist). No pasan los plugins, el mezclador ni la automatización, y
por ahora tampoco los clips de audio de la playlist; la orden avisa de todo lo que dejó
afuera. La sesión queda a 48 kHz. Con `--audio carpeta` recoge además lo que FL Studio
exportó con «Split mixer tracks» para sumar una pista de audio por canal; necesita una
plantilla con un archivo de audio (`--plantilla`), que la de trarin para esto aún no tiene.

`trarin --help` lista todas las órdenes (`midi`, `ordenar`, `cruces`, `golpes`,
`luces`, `onda`, `nivelar`, `editar`, `origen`, `respaldos`, `tempo`, `hoja`,
`parecidos`, `ficha-midi`, `buscar`, `uniones`, `pizarrita`, `instalar`) y
`trarin <orden> --help`, sus opciones. Sin instalar el paquete, `python -m trarin`
hace lo mismo.

### Describir un show

El show se describe en un JSON (`canciones`, `separacion`, `cambio_tempo`, `base`,
`match`); el formato completo está al comienzo de `trarin/show.py`. Opciones:

* `"buses": "juntar"` (por defecto: el bus «Aux 1» de cada canción va al «Aux 1»
  del show) o `"separar"` (cada canción usa buses y auxiliares propios,
  «Aux 1 (canción)»), y `"copiar_solo": true` para copiar el solo de las pistas
  (por defecto no, para que una canción no silencie a las demás).
* `"frecuencia": 48000`: el show va a esa frecuencia; el audio de las canciones
  con otra se convierte (a «Audio Files» junto al show) y las posiciones se
  recalculan.
* En una canción, `"fin_compas": 65` la corta al inicio de ese compás (clips,
  notas, automatización, marcadores, tempo y compases posteriores no se copian;
  `"cortar": false` solo la usa para ubicar la siguiente).
* En una canción, `"cambio_tempo"` propio; con `{"modo": "fin"}` el tempo de esa
  canción rige desde que termina la anterior (si la anterior acaba muy lenta).
* En una canción, `"pistas_extra"`: pistas armadas desde archivos WAV (con su
  posición en segundos) o desde un .mid (con el tempo con que se leen sus negras
  y el tramo); ver `_con_extras` en `show.py`. `"sesion"` también puede ser un
  modelo común (una canción sin sesión de Pro Tools, armada solo con
  `pistas_extra`).
* `"buses_show"`: buses y auxiliares del show. Cada pista de audio va al bus
  cuyo patrón calza con su nombre (o a la salida principal), sin envíos, y los
  auxiliares de las canciones no se copian; cada bus tiene un auxiliar estéreo
  que lo recibe. Ver el ejemplo en `docs/arquitectura.md`.

## Servidor MCP

```
pip install -e ".[mcp]"
trarin instalar            # agrega «trarin» a la configuración de Claude Desktop y revisa dependencias
trarin instalar --revisar  # solo revisa, no escribe
```

`trarin instalar` escribe la entrada en `claude_desktop_config.json` apuntando al
Python con que se corrió. A mano, dentro de `mcpServers`:

```json
"trarin": {"command": "/ruta/a/python", "args": ["-m", "trarin", "mcp"],
           "env": {"PYTHONIOENCODING": "utf-8"}}
```

Cualquier otro cliente MCP sirve igual: el servidor es `trarin mcp`, por stdio.

Herramientas (68), pensadas para que la IA sepa lo necesario sin leer la sesión
entera:

| Grupo | Herramientas |
|---|---|
| Mirar (solo leen) | `resumen_sesion`, `detalle_pista`, `rutas_sesion`, `archivos_audio`, `leer_sesion`, `comparar_sesiones`, `comparar_con_original`, `uniones`, `revisar`, `revisar_midi`, `paneo_live` |
| Notas del proyecto | `notas`, `anotar` |
| Shows | `compatibilidad`, `planear_show`, `armar_show`, `hoja_show`, `luces` |
| Cambiar una sesión | `plan_consolidar`, `consolidar`, `plan_grupos`, `crear_grupos`, `plantillas`, `ordenar_pistas`, `editar_clips`, `cruces`, `marcar_secciones`, `reparar_midi`, `salidas_midi`, `golpes_a_midi`, `nivelar`, `proponer_tempo`, `escribir_sesion` |
| De un programa a otro | `convertir_sesion` (FL Studio → Pro Tools), `repartir_inserts` (un insert por canal en una copia del `.flp`, para exportar un audio por canal) |
| Una sola sesión con respaldos | `reemplazar_sesion`, `respaldos_sesion`, `deshacer` |
| Sonido | `fichas_calcular`, `ficha`, `ficha_midi`, `parecidos`, `buscar_sonidos`, `mapa_cancion`, `que_suena`, `revisar_niveles`, `onda`, `escuchar`, `exportar_pizarrita`, `medir_bpm`, `convertir_audio` |
| Grabar | `entradas_audio`, `grabar`, `grabar_parar`, `comparar_tomas`, `cortar_golpes`, `mezclar_capas`, `hacer_loop`, `seguir_pulso`, `tomas_a_sesion` |
| Componer | `componer_midi` (un `.mid` nuevo desde una receta en texto simple), `escuchar_midi` (un `.mid` a MP3), `audio_a_notas` (un tarareo a notas), `midi_a_sesion` (un `.mid` a Pro Tools) |
| Trabajos | `trabajo_esperar`, `trabajo_estado`, `trabajo_matar`, `trabajos_recientes` |

- Lo que tarda (armar, consolidar, fichas, escuchar, bpm, convertir audio) corre
  como **trabajo** en un proceso aparte: la herramienta devuelve un id y
  `trabajo_esperar` entrega el avance hasta 40 s por llamada.
- **Grabar**: `grabar` abre el micrófono o la interfaz y escribe un WAV por entrada; cada
  segundo informa nivel, saturación y golpes, y al terminar da un consejo de ganancia.
  Con metrónomo opcional (cuenta previa, volumen, salida propia, o solo la cuenta): el
  archivo parte en el primer tiempo, con la latencia que informa el sistema, así que esa
  partida es aproximada. También puede sonar un WAV de referencia (una base, otra toma)
  mientras se graba, alineado con la toma. En Windows usa ASIO si
  la interfaz que se nombra lo tiene (la partida cae siempre igual) y si no WASAPI, a la
  frecuencia que tenga la interfaz. Lo que falte se corrige con `ajuste_ms`.
- **De las tomas al DAW**: `comparar_tomas` dice cuál quedó mejor en lo técnico,
  `cortar_golpes` las parte en samples por fuerza, `mezclar_capas` y `hacer_loop` arman una
  base para grabar encima, y `tomas_a_sesion` las pasa a una sesión de Pro Tools, si hace
  falta con la grilla siguiendo lo tocado (`seguir_pulso`).
- **Componer**: `componer_midi` escribe un `.mid` desde una receta en texto y `escuchar_midi`
  lo pasa a MP3 con instrumentos genéricos. `audio_a_notas` parte de un tarareo y
  `midi_a_sesion` termina en Pro Tools. Ver [`docs/componer.md`](docs/componer.md).
- **Fichas de sonido**: se calculan una vez por sesión, a pedido, y quedan en
  `trarin/fichas/` junto a ella. Por pista, canción o archivo: dónde suena de
  verdad, silencios, pico, RMS, LUFS (BS.1770), saturación, clics, cortes, mono o
  estéreo, bandas, nota más presente, golpes y pulso, forma de la curva de nivel
  y una línea en palabras. Son aproximadas: con el clip gain, sin fader, plugins
  ni fundidos.
- **Notas del proyecto**: `trarin/notas.md` junto a la sesión, con decisiones, lo
  hecho y lo pendiente, para retomar en otra conversación.
- **Plantillas de reglas** (categorías, buses, grupos) con nombre, para reutilizar
  entre shows: van en `~/.trarin/plantillas/`.

## Qué toca trarin en el disco

- **Las herramientas que escriben una sesión piden un archivo de salida que no
  exista**; la sesión de origen no se modifica. Después de escribir, vuelven a
  leer lo escrito, lo revisan, lo comparan con el origen y agregan una línea en
  las notas.
- **`reemplazar_sesion` y `deshacer` (y `trarin respaldos`) sí mueven la sesión
  de trabajo**: es su función. La sesión vigente pasa a `Session File Backups`
  (`<nombre>.trarin.<fecha>_<n>.ptx`) y la nueva queda en su lugar; `deshacer`
  vuelve atrás y tampoco borra nada.
- Junto a cada sesión se crea una carpeta `trarin/` (notas, fichas, escuchas,
  ondas, hoja del show).
- Las tomas de `grabar` van a `trarin/tomas` junto al proyecto, si se indica uno; si no, a
  `~/.trarin/tomas`. Cada toma es un archivo nuevo.
- En la carpeta del usuario: `~/.trarin/cache` (modelos ya leídos),
  `~/.trarin/plantillas`, `~/.trarin/sonidos` (FluidSynth y el banco, si se dejan ahí;
  trarin no la crea ni escribe en ella) y los trabajos (`%LOCALAPPDATA%\trarin\trabajos` en
  Windows, `~/.trarin/trabajos` en los demás).
- El servidor MCP lee y escribe en cualquier ruta que le indique el cliente, con
  los permisos de quien lo corre. Para acotarlo, `TRARIN_RAICES` lleva una o más
  carpetas (separadas por `;` en Windows y `:` en los demás): las rutas que
  entrega el cliente (sesiones, salidas, reglas, las rutas absolutas dentro de
  la descripción de un show) tienen que caer dentro de ellas. No alcanza al
  audio que una sesión referencia por su cuenta, que se lee de donde la sesión
  diga.
- Las herramientas del servidor declaran lo que hacen: las que solo leen van
  marcadas así (el cliente puede aprobarlas sin preguntar) y las que mueven la
  sesión de trabajo o detienen un trabajo (`reemplazar_sesion`, `deshacer`,
  `trabajo_matar`), como destructivas.

Variables de entorno: `TRARIN_TRABAJOS`, `TRARIN_CACHE`, `TRARIN_PLANTILLAS` y `TRARIN_TOMAS`
cambian esas carpetas; `TRARIN_RAICES` limita las del servidor; `TRARIN_AJUSTE_MS` corrige la
partida de las tomas; `TRARIN_FLUIDSYNTH` y `TRARIN_BANCO` indican el sintetizador y su
banco; `TRARIN_SIN_CACHE=1` apaga la caché. La caché se guarda
con `pickle`, pero al leerla solo se aceptan datos: un archivo que intente
cargar código se descarta sin ejecutarlo.

## Representación (`formato: trarin/0`)

- Toda posición musical se guarda en **ticks**: 960.000 por negra, el mismo
  valor que usa Pro Tools internamente. Es el dato exacto.
- Cada evento agrega, como ayuda de lectura, `posicion` (`compás|tiempo|ticks`,
  como la muestra Pro Tools), `segundos` y `muestra` (según la frecuencia de la
  sesión), calculados con el mapa de tempo.
- `tempo[].pulso_ticks` indica la figura que lleva el BPM: 960000 = negra,
  480000 = corchea.
- Antes del primer evento de tempo rige el BPM de ese primer evento.

El modelo común a los tres programas (`trarin leer … --comun`, `formato: trarin/1`)
está en [`docs/modelo_comun.md`](docs/modelo_comun.md).

## Pruebas

```
python -m unittest discover -s pruebas
```

Corren sin dependencias (las que necesitan numpy, soxr, mcp o FluidSynth se saltan si
no están), sobre sesiones chicas guardadas por Pro Tools
(`pruebas/sesiones/`), varias de ellas «oráculos»: lo que escribe trarin se
compara con lo que guardó Pro Tools al hacer lo mismo a mano.

## Preguntas abiertas

- En algunas sesiones el compás que declara un cambio de métrica no coincide
  con el cálculo desde el compás 1 (p. ej. compás 101 en la negra 248 con
  5/8 desde el inicio, donde se esperaría 250).
- Mapas de tempo cuyo primer evento no está en el cero.

## Licencia

Copyright (C) 2026 Juan Pablo Rapiman Risco

trarin es software libre: puede redistribuirse y modificarse bajo los términos de la
[GNU Affero General Public License](LICENSE) publicada por la Free Software Foundation,
versión 3 o (a elección) cualquier versión posterior (`AGPL-3.0-or-later`).

Se distribuye con la esperanza de que sea útil, pero SIN NINGUNA GARANTÍA. Quien
ofrezca una versión modificada a usuarios a través de una red debe poner a su
disposición el código fuente correspondiente (sección 13 de la licencia).

`trarin/protools/descifrado.py` es un port de
[libptformat](https://github.com/zamaudio/ptformat) (Damien Zammit), publicado
bajo GNU LGPL 2.1 o posterior. Ese módulo se distribuye aquí bajo GNU GPL versión 3
o posterior, como permite la sección 3 de la LGPL 2.1, y se combina con el resto de
trarin según la sección 13 de la GPL 3 y de la AGPL 3.

Pro Tools, Ableton Live y FL Studio son marcas de sus respectivos dueños.
