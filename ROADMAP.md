# Hoja de ruta

Estado al 2026-12-26. Lo marcado ✅ está hecho y verificado; ⏳ está en curso o a medio
camino; lo demás está pendiente. Las fases van en orden: cada una se apoya en la anterior.

## Fase 1 — Servidor MCP completo ✅

- ✅ 68 herramientas: vistas acotadas (resumen por pista o canción, detalle, rutas, archivos
  de audio, comparar versiones, también por canción, uniones entre canciones, comparar con
  la sesión original), revisión (lint), notas y respaldos (reemplazar, deshacer), consolidar
  y grupos con su plan y plantillas con nombre, bpm y tempo propuesto, conversión de audio,
  paneo de Live, shows, su hoja y sus luces, fichas (audio y MIDI), parecidos y búsqueda de
  sonidos, onda dibujada, escuchar y exportar a Pizarrita, niveles y nivelar, secciones,
  editar clips por compás, MIDI (revisar, reparar, salidas, golpes), orden, cruces,
  escribir, convertir desde FL Studio, grabar y trabajar las tomas, y componer MIDI.
- ✅ Trabajos largos al estilo witral (id, avance por líneas nuevas, espera con tope de 40 s,
  matar, recientes).
- ✅ Al escribir: relee, compara con el original y anota en `trarin/notas.md` junto a la
  sesión.
- ✅ Instalado en Claude Desktop del equipo y probado con el show (consolidar por MCP da la
  misma sesión que la v2).

## Fase 2 — Ficha de sonido

- ✅ Primera parte: tiempo, nivel (con LUFS), problemas (saturación, sobre 0 dBFS, corriente
  continua), estéreo, color y la línea en palabras; series guardadas por fuente, fichas por
  archivo, pista y canción; `fichas_calcular`, `ficha` y la línea de sonido en
  `resumen_sesion`.
- ✅ Revisión de nivel básica: avisa picos sobre 0 dBFS por el clip gain.
- ✅ Segunda parte: articulación, forma y cambios, clics, cortes, bordes sin fundido,
  continua fija o variable, infrasonido, nota más presente, pérdida en mono, mapa de la
  canción y qué suena en un compás.
- ✅ Revisión de nivel con fader, automatización y mute (`revisar_niveles`) y marcadores de
  sección escritos en la sesión (`marcar_secciones`).

Objetivo: que la IA pueda conversar sobre el sonido con alguien que apenas sabe describirlo
(«la pifilka que suena aguda al final») sin abrir los archivos.

- Por archivo, por clip y por pista dentro de cada canción:
  - **Tiempo**: duración, dónde empieza y termina el sonido de verdad, silencios largos,
    cuánto del tiempo suena.
  - **Nivel**: pico, RMS, sonoridad (LUFS), dinámica, momentos más fuertes.
  - **Problemas**: saturación (dónde y cuánta), corriente continua, clics y cortes.
  - **Estéreo**: estéreo real o mono duplicado, hacia qué lado carga, ancho, fase.
  - **Color**: sub, graves, medios, agudos; brillante u opaco; tonal o ruidoso; nota o
    frecuencia dominante.
  - **Articulación**: golpes por segundo, regularidad, tempo, ataque percusivo o sostenido,
    cola.
  - **Forma**: la curva de nivel en unos 20 tramos y su palabra (constante, crescendo,
    decrescendo, intermitente…); dónde cambia el carácter.
  - **En palabras**: una línea («percusivo, grave, regular a 126 bpm, entra en el compás 5,
    crece al final, sin saturación, mono real»), con los tiempos también en compás.
- Se guarda en `trarin/fichas/` junto a la sesión. Se calcula una vez al principio (como
  trabajo largo); después solo se actualiza lo que cambió. Se recalcula entera si pasó mucho
  tiempo o si se pide. Es información de referencia, no exacta.
- `resumen_sesion` muestra la ficha de cada pista cuando existe.
- **Revisión de nivel**: con el clip gain y el fader, avisar picos sobre 0 dBFS (por ejemplo
  tras normalizar una canción con +26 dB).
- **Mapa de la canción**: marcadores, tempo y fichas juntos: «qué suena en el compás 40 de
  una canción», «dónde entra el bombo»; proponer marcadores de sección.

## Fase 3 — Comparar sonidos ✅

- ✅ Parecido entre fichas (`parecidos`): «busca en el show lo que se parezca a este golpe»,
  con una pista o un WAV de referencia, y en qué difiere cada resultado.
- ✅ Búsquedas por descripción (`buscar_sonidos`): «qué pistas son agudas y percusivas en
  una canción», «nota la», «que saturen».
- ✅ Comparar tramos (un golpe o una frase, no la pista entera): `desde_compas`,
  `hasta_compas` y `ventana_compases` en `parecidos`.
- Pendiente: afinar los pesos de los rasgos con casos reales (hoy calibrados a ojo con el
  show real). Necesita ejemplos de pares que suenan parecidos y el orden no lo refleja.

## Fase 4 — Escuchar sin abrir Pro Tools

- ✅ `escuchar`: mezcla rápida de un tramo a WAV de 16 bits o MP3 (lameenc), con el fader de
  los auxiliares por los que pasa cada pista y el master (sin plugins); una pista sola o
  todas por separado, con mezcla o en crudo.
- ✅ Puente con Pizarrita (`exportar_pizarrita`): montaje de Edit Pro + mezcla MP3 + WAV.

Una mezcla rápida de un tramo (clips, clip gain, fundidos, paneo, fader y su automatización,
mute; sin plugins) en un archivo liviano para escuchar desde cualquier lado.

Lo aprendido en Pizarrita Edit Pro y PizarriSound, que se reutiliza:

- **La onda se calcula una vez y se guarda** (`picos.php`): pares mínimo/máximo por
  centésima, en una caché cuya llave lleva la fecha del archivo. Lo mismo sirve para las
  fichas de la fase 2 y para dibujar la onda de una pista.
- **El montaje es una lista de datos y nunca toca los archivos**: pistas con clips
  `{f, a, b, en}` (pedazo `a–b` del archivo `f` en el segundo `en`), volumen, fundidos, paneo.
  Es casi el mismo modelo común de trarin: una canción o el show se pueden pasar a ese
  montaje.
- **Se arma en una sola pasada** (en Pizarrita, ffmpeg con `atrim`, `volume`, `adelay` y la
  mezcla sobre un silencio del largo total). En trarin, con numpy y soxr (ya instalados) o
  ffmpeg si está.
- **El resultado es un archivo nuevo**, como la «versión nueva» de Edit Pro.
- Posible puente: exportar una canción del show como montaje de Edit Pro para escucharla y
  comentarla en Pizarrita.

## Fase 5 — Lo que sale de lo anterior

- ✅ **Plantillas de reglas** con nombre (`plantillas`; cada quien guarda las suyas), usables como
  `reglas="plantilla:nombre[+extra.json]"` en consolidar y grupos.
- ✅ **Luces por MIDI** (`luces`): las tres pistas del show según la convención.
- ✅ **Hoja del show** para los músicos (`hoja_show`): orden, inicio, duración, tempo, compás,
  secciones y dónde entra cada pista, en Markdown junto a la sesión.

## Grabar sin DAW ✅

Grabar desde el chat, medir, sumar capas y terminar en Pro Tools.

- ✅ `entradas_audio`, `grabar`, `grabar_parar`: un WAV por entrada, midiendo cada segundo, con
  metrónomo, referencia o capas; ASIO en Windows.
- ✅ `cortar_golpes`, `comparar_tomas`, `mezclar_capas`, `hacer_loop`.
- ✅ `seguir_pulso` y `tomas_a_sesion`: sesión nueva de Pro Tools con una pista por toma y la
  grilla siguiendo lo tocado. Una de prueba abrió en Pro Tools 12.5.
- Pendiente: probar pulso y loop con un ritmo real seguido (hasta ahora, con audio simulado) y
  la ganancia automática de la interfaz.

## Componer MIDI ✅

Que la IA escriba música en texto, sin ocuparse del formato (`docs/componer.md`).

- ✅ `componer_midi`: notas, golpes por pasos, patrones, secciones compartidas, fuerza por
  sección y curvas de expresión, modulación, pedal, pitch o cualquier CC.
- ✅ `escuchar_midi`: MP3 o WAV con FluidSynth e instrumentos genéricos, solo a pedido.
- ✅ `audio_a_notas`: las notas de un tarareo o de un viento, una a la vez, y su texto en compases.
  Probado con melodías sintéticas; falta una voz real. Las notas repetidas muy ligadas se juntan.
- ✅ `midi_a_sesion`: un `.mid` a una sesión nueva de Pro Tools. Sin abrir todavía en Pro Tools.
- Pendiente: un `.flp` nuevo (hay que crear canales y patrones; mientras, el `.mid` se importa en
  FL Studio).
- Descartado, para que trarin siga liviano: la partitura desde la receta.
- Pendiente: abrir un `.mid` en un DAW. Sin hacer: cambios de tempo y de compás, transponer patrones y
  pasar un `.mid` a receta.

## Para llevar a Pizarrita

- La ficha de sonido al subir un audio (la IA de Pizarrita sabría qué es sin escucharlo).
- Comparar versiones de un montaje y verificar después de escribir.
- Lo aprendido de rendimiento: nunca recorrer todo por cada cambio (ver abajo).

## Armador de shows

- ✅ Plan, armado, match, ruteo, automatización, plugins, buses, instrumentos.
- ✅ Frecuencias distintas (conversión con soxr), corte por compás, pistas desde
  archivos WAV y MIDI, buses propios del show.
- ✅ Grupos por nombre (también MIDI) y consolidar pistas por instrumento.
- ✅ **Primer show real**: hecho y tocado.
  Archivo de trabajo `base_show.ptx`, respaldos en Session File Backups, notas en
  `trarin/notas.md`.
- **Borrar o rehacer un clip que tiene un fundido cruzado** (por `aplicar`): sigue sin
  poderse. Para agregar crossfades ya no hace falta (`cruces` no toca los clips).

## Red de seguridad

Los tres últimos errores graves (ancla de la línea de tiempo, convención CERO de las notas,
regiones con desplazamiento) se descubrieron abriendo Pro Tools. Pendiente:

- ✅ **Pruebas de regresión** (`python -m unittest discover -s pruebas`, 97 pruebas, 30 s; corren solas en GitHub en Linux,
  Windows y Mac con cada cambio):
  descifrar → cifrar mismos bytes; aplicar sin cambios deja el modelo igual; tempo con ancla,
  renombrar y mezcla sobreviven la ida y vuelta; la revisión da limpio en lo guardado por Pro
  Tools y acusa un ancla distinta de 0 en un show; una nota MIDI escrita por trarin se lee
  igual que la que dibujó Pro Tools (oráculo `PRUEBA_una_nota`); quitar en lote = de a una;
  reordenar; cambiar canal MIDI. Sesiones chicas en `pruebas/sesiones/`.
- ✅ **`trarin revisar`, lint de una sesión**, corre solo después de cada escritura:
  regiones con largo cero, fuera de su archivo o con el `0x2628` inconsistente; cantidad de
  hijos de `0x262A` y `0x1004` contra su campo u32; eventos de tempo contra el largo del
  bloque `0x2028`; notas fuera de la ventana de su región; ancla distinta de 0 en un show;
  archivos que no existen; avisos por regiones con la forma antigua, clips que cruzan un
  marcador y huecos largos. Pendiente: sumar reglas a medida que aparezcan errores nuevos.
- ✅ **Ida y vuelta por Pro Tools** (2026-11-02): abrir lo que escribió trarin en Pro Tools,
  guardarlo como `*_pt.ptx` y comparar los dos modelos. Así se vio el clip gain de `nivelar`,
  la grilla de `proponer_tempo` y las pistas de `luces`, y apareció el cuarto error grave:
  los **grupos de clips** (byte +20 del `0x104F`) se leían como regiones (10 clips del show
  real eran otro clip). ✅ Resuelto el mismo día con el oráculo `PRUEBA_grupos.ptx`:
  trarin lee el contenido de los grupos y sus fundidos (ver `docs/formato_ptx.md` 6.x).
  ✅ Duplicar o mover grupos al escribir, verificado en Pro Tools (abre, muestra y guarda
  igual). ✅ Crear grupos nuevos (agrupar clips, mono y estéreo) contra el oráculo
  `PRUEBA_crear_grupo.ptx`; pendiente: agrupar a través de un fundido que cruza el borde
  (Pro Tools recorta el clip y crea regiones) y grupos dentro de grupos.

## Cuidado del disco y del servidor

- ✅ Trabajos: id validado, «después» de una lista fija, proceso reconocido por su inicio,
  `matar` solo si sigue corriendo.
- ✅ No pisar: `instalar` respalda la configuración, `reemplazar_sesion` exige una sesión
  legible, `convertir_audio` y `golpes --mid` no sobrescriben.
- ✅ Sesiones dañadas: `ErrorSesion` con mensaje claro; `revisar` acusa el archivo cortado.
- ✅ `TRARIN_RAICES` (carpetas permitidas) y herramientas anotadas como de solo lectura o
  destructivas.
- ✅ **Escritura entera o nada** (`archivos.escribir_bytes`: temporal y renombrar) en todo lo
  que escribe una sesión (`.ptx`, `.als`, `.flp`).
- ✅ La línea de comandos **revisa y anota como el servidor** después de escribir una sesión
  (`golpes`, `cruces`, `ordenar`, `midi`, `consolidar`, `grupos`, `show armar`, `escribir`).
- ✅ `trarin instalar` encuentra la configuración de la versión de la tienda de Windows de
  Claude Desktop (`%LOCALAPPDATA%\Claude-Data\claude_<id>`), vista en una instalación.
- ✅ La caché (`pickle`) solo acepta datos al leer: un archivo que pida cargar una clase o
  una función se descarta sin ejecutarlo.

## Rendimiento

- ✅ Árbol de bloques: salta al siguiente 0x5A (13 veces más rápido).
- ✅ `reconstruir`: búsqueda binaria y corrimientos acumulados (quitar una pista: de minutos
  a segundos).
- ✅ Quitar varias pistas en una pasada (55 pistas: de 37 s a 0,7 s) y agregar varias de
  audio en una pasada (20 pistas: de 24 s a 4 s), con los mismos bytes que de a una.
- ✅ Agregar varias MIDI y auxiliares en una pasada; ruteo, color, plugins y automatización
  en lote; lectura con el mapa de tempo preparado y descifrado de una vez (leer el show: de
  8,7 s a 1,1 s; consolidar: de 6,7 min a menos de 2).
- ✅ Armador de shows en lotes: un show real de 132 s a 53 s, mismos bytes.
- ✅ Caché del modelo común en disco (`~/.trarin/cache`, llave ruta + fecha + tamaño): leer el
  show de 0,45 s a 0,04 s en las llamadas repetidas del MCP.

## Ayuda para masterizar

Objetivo: que la IA que llama a trarin proponga valores a partir de las fichas (LUFS,
espectro) y trarin los escriba en la sesión. Los criterios los decide la IA; trarin
recibe el mandado y lo ejecuta. Nada construido todavía.

- Plugins: FabFilter Pro-Q (corta bajos, pasa bajos, bandas) y Pro-L (techo, ganancia), en
  la versión instalada. Un saturador queda para después.
- Dónde: en el show entero, una canción, un auxiliar o una pista.
- Objetivos de sonoridad integrada y pico real según el destino (streaming y otros).
- Ciclo: proponer, bounce en Pro Tools, medir, corregir.
- Punto de partida: trarin ya lee los valores de un plugin de FabFilter (chunk `FFBS`,
  lista de float32 sin nombres) y copia inserts entre sesiones. Falta saber qué valor es
  qué parámetro, escribirlos y poner un plugin en una pista que no lo tiene.

## Conversión entre programas

Objetivo: convertir en todas las direcciones entre Pro Tools, Ableton y FL Studio,
todo salvo los plugins (no se pueden traducir).

Decidido (2026-12-21): se parte por FL Studio; Ableton queda para después (Live no
está autorizado en el equipo y no deja guardar una plantilla); el audio hacia Pro Tools
va en copias convertidas en `Audio Files`; las pistas con instrumento pasan como pista
de instrumento vacía; los clips de la vista Session de Ableton se llevan.

- ✅ **FL Studio → Pro Tools, primera parte** (`trarin convertir`, herramienta
  `convertir_sesion`, `trarin/convertir.py`): sesión nueva a 48 kHz desde la plantilla
  con una pista de cada tipo (`plantillas/pistas_48k.ptx`); tempo, compás, marcadores y
  cada canal con notas como pista de instrumento con un clip MIDI por aparición del
  patrón; de un clip cortado en la playlist pasan solo las notas de su tramo. Probado
  con 49 proyectos reales de FL 21: 41 pasan con las mismas notas (124 690) y la
  revisión limpia; 8 no tienen nada en la playlist. Falta abrir una en Pro Tools.
- ⏳ **Audio de la playlist**: el código está (copias a WAV mono a la frecuencia de la
  sesión, pistas mono o estéreo, tramo del archivo de los clips cortados), pero Pro
  Tools escribe cada archivo nuevo copiando otro de la sesión y la plantilla que usa la
  conversión no tiene ninguno. Ya hay una que sí (`plantillas/pistas_audio_48k.ptx`, de
  `tomas_a_sesion`); falta que la conversión la use.
- ⏳ **Audio generado más MIDI** (decidido el 2026-12-21): cada canal pasa como una pista
  de audio con lo que suena en FL Studio, seco, y además su pista de instrumento con el
  MIDI. El audio se exporta a mano desde FL Studio con «Split mixer tracks», a una
  carpeta junto al proyecto. ✅ `trarin repartir` (`repartir_inserts`) deja una copia del
  `.flp` con un insert por canal (comprobado en FL Studio 21). ✅ `convertir --audio`
  recoge los `…_Insert N.wav` y suma una pista de audio por canal; FL Studio no exporta
  la pista de un canal silenciado. Falta lo mismo que arriba: usar la plantilla con audio.
- Pendiente en esta dirección: patrones que no están en la playlist, mezclador de FL
  Studio (volumen y paneo de inserts hacia auxiliares), audio estirado, audio que no es
  WAV, sesiones a 44,1 y 96 kHz, canales de sampler como audio colocado en cada nota
  (depende de qué sea el canal; por ahora todo canal con notas pasa como MIDI).
- Después: Pro Tools → FL Studio (crear canales, patrones y elementos de la playlist) y
  Ableton en las dos direcciones (crear pistas, clips, envíos y automatización en el XML).

## Modelo común

- ✅ Crear (vacías) o quitar pistas de instrumento desde el modelo común, contra el
  oráculo `PRUEBA_instrumento.ptx`.
- Pendiente: automatización de pistas MIDI (volumen, paneo y mute MIDI) y de parámetros de
  plugins. La del fader de las pistas de instrumento ya se escribe.

## Audio

- ✅ Detector de bpm (`trarin bpm`) y conversor de frecuencia (`trarin convertir-audio`).
- ✅ Medición de RMS por tramos con sonido (en `consolidar`).
- ✅ Proponer el tempo de una sesión con el detector (`proponer_tempo`): grilla alineada al
  primer pulso por el ancla; en un show, cambio de tempo en el pulso más cercano. ✅ Verificado
  en Pro Tools: la grilla cae en los golpes del kultrun.
