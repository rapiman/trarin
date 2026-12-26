# Componer un MIDI desde texto

`componer_midi` (o `trarin componer idea.json -o idea.mid`) escribe un `.mid` nuevo desde una
receta en JSON, con una pista por instrumento. Está pensada para que una persona o una IA
escriba música sin conocer el formato MIDI: los errores dicen en qué pista, patrón y compás
están, y la receta queda junto al `.mid` para cambiarla y volver a componer.

## Ejemplo

```json
{"bpm": 90, "compas": "3/4",
 "soltura": {"ms": 6, "fuerza": 8},
 "secciones": {"Tema": "Dm Dm C Dm", "Forma": "Tema@50>100% Tema*2 Dm@60%"},
 "pistas": [
   {"nombre": "Kultrun", "orden": "Forma",
    "patrones": {"a": {"grilla": "1/8", "golpes": {"36": "X.x.x."}},
                 "b": {"grilla": "1/8", "golpes": {"36": "X.xxxx", "38": "....o."}},
                 "Tema": {"orden": "a*3 b"}, "Dm": {"orden": "a"}}},
   {"nombre": "Bajo", "orden": "Forma", "instrumento": "contrabajo",
    "patrones": {"Dm": "D2:1/4. A2:1/8 D2:1/4", "C": "C2:1/4. G2:1/8 C2:1/4"}},
   {"nombre": "Cuerdas", "veces": 13, "notas": "[D3 A3]:1/2.", "instrumento": "cuerdas", "db": -4,
    "curvas": {"expresion": "40>110:1/4. 110>40:1/4."}}]}
```

## La receta

| Campo | Qué es |
|---|---|
| `bpm` | Cuenta los tiempos que dice el compás, como el metrónomo de `grabar`: en 6/8, corcheas |
| `compas` | `"4/4"` por omisión; uno solo para todo el archivo |
| `soltura` | Variación al azar del momento (`ms`) y de la `fuerza` de cada nota; también por pista |
| `semilla` | La misma semilla da siempre la misma variación |
| `secciones` | Órdenes con nombre que comparten las pistas |
| `pistas` | La lista de pistas |

## Las pistas

| Campo | Qué es |
|---|---|
| `nombre` | El de la pista en el `.mid` |
| `notas` o `golpes` (con `grilla`) | La música, si es un solo trozo; `veces` lo repite |
| `patrones` y `orden` | Trozos con nombre y cómo se suceden |
| `curvas` | Controles que se mueven en el tiempo (dentro de cada patrón, si hay patrones) |
| `canal` | 1 a 16; por omisión, 10 para golpes y uno distinto para cada una de las demás |
| `fuerza` | La de una nota normal, 90 por omisión |
| `rango_pitch` | Semitonos que abarca el pitch, 2 por omisión; tiene que ser el del instrumento |
| `instrumento`, `db`, `paneo` | Solo para oírla (ver abajo): no van en el `.mid` |

### Notas

`nota:duración`, separadas por espacios.

- **Nota**: `C4` (= 60), `F#3`, `Bb2` o el número MIDI. `[C4 E4 G4]` es un acorde y `-` un
  silencio. Pro Tools muestra la nota 60 como C3 y FL Studio como C5.
- **Duración**: fracción de redonda. `1/4`, `1/8.` (con puntillo), `1/8t` (tresillo),
  `1/2+1/8` (ligadura). Sin ella, se repite la anterior.
- **Fuerza**: `!` acentúa, `?` suaviza, `@90` la fija.
- `|` marca el fin de un compás y se comprueba.

### Golpes

`{nota: pasos}`, un carácter por paso de la `grilla` (`1/16` por omisión): `X` fuerte, `x` normal,
`o` suave, `-` sigue sonando, `.` silencio. Una línea corta se repite hasta completar la más larga.

### Orden

| Se escribe | Qué hace |
|---|---|
| `A*3 B` | Tres veces A y una B |
| `-*2` | Dos compases de silencio |
| `A[1-6]` | Solo los compases 1 a 6 de A (para repetirla con otro final) |
| `A@70%` | A con las notas al 70 % de su fuerza |
| `A*4@50>100%` | Va del 50 al 100 % a lo largo de las cuatro vueltas |

Un patrón también puede ser un orden de otros: `"Tema": {"orden": "a*3 b"}`. Cada nombre se busca
primero en los patrones de la pista y después en `secciones`: así la forma de la canción o una
sucesión de acordes se escribe una vez y cada pista la toca a su manera. Si una sección no dura lo
mismo en todas las pistas, se avisa.

### Curvas

`{control: valores}`, con `expresion` (CC 11), `modulacion` (CC 1), `pedal` (CC 64), `pitch` (en
semitonos) o cualquier `cc0` a `cc119`. `20>110:1/2` va de un valor a otro en una blanca, `80:1/4` lo
fija y `-:1/4` no lo toca. Llenan compases enteros y se repiten hasta completar el patrón. En los
patrones sin esa curva, el control vuelve a su reposo (expresión 127, los demás 0).

En una pista con pitch no se aplica la soltura de tiempo, para que las notas calcen con la curva.
Que un control haga algo depende del instrumento.

## Partir de un tarareo

`audio_a_notas` (`trarin audio-a-notas tarareo.wav --bpm 90`) escucha una melodía grabada, una nota
a la vez, y devuelve cada nota con su segundo, su largo y cuánto se desafina, más un `texto` que es
la misma melodía escrita como `notas`. Con `mid` la deja además en un `.mid`.

- **Con metrónomo sale mucho mejor**: con `bpm`, el primer compás parte en el segundo 0, como en las
  tomas de `grabar`. Sin él, el tempo se deduce de lo cantado y puede ser otro.
- **Separar las notas repetidas** («ta ta», no «taaa»): dos iguales y muy ligadas se leen como una.
- La `grilla` (por omisión `1/8`) es a qué se acomoda el ritmo; `1/16` para más detalle, `1/8t` para
  tresillos.
- La afinación se compara con la de la propia toma, así que no importa partir de cualquier altura.
- No sirve para acordes, percusión ni sonidos con varias alturas a la vez.

Pide `trarin[audio]`.

## Llevarla a Pro Tools

`midi_a_sesion` (`trarin midi-a-sesion idea.mid -o idea.ptx`) arma una sesión nueva a 48 kHz con el
tempo, el compás y una pista de instrumento vacía por cada pista, con su nombre y sus notas. Los
controles (expresión, modulación, pitch) no pasan: para tenerlos hay que importar el `.mid` en Pro
Tools. En FL Studio y Ableton, el `.mid` se importa directo.

## Oírla sin un DAW

`escuchar_midi` (`trarin escuchar-midi idea.mid`), o `mp3` al componer (`--mp3`), deja un MP3 o WAV
con instrumentos genéricos y el pico en −1 dB. Sirve para cualquier `.mid` de hasta 10 minutos. Cada pista suena con
el `instrumento` (un nombre como `"flauta"` o `"cuerdas"`, o su número General MIDI de 0 a 127), los
`db` (−60 a 4) y el `paneo` (−100 a 100) que diga la receta junto al `.mid`; esos datos no van en el
`.mid`, para que no molesten al importarlo. La lista de nombres está en `trarin/sonidos.py`.

Necesita dos cosas que no vienen con trarin:

- [FluidSynth](https://www.fluidsynth.org): en el PATH, descomprimido en `~/.trarin/sonidos` o
  indicado en `TRARIN_FLUIDSYNTH`.
- Un banco General MIDI (`.sf2`) en `~/.trarin/sonidos`, en `/usr/share/sounds/sf2` o indicado en
  `TRARIN_BANCO`. Basta uno liviano: TimGM6mb (6 MB, paquete `timgm6mb-soundfont` de Debian) trae
  todos los instrumentos. FluidR3 (148 MB, paquete `fluid-soundfont-gm`) suena mejor y es opcional:
  si están los dos en la carpeta, se usa el más grande.

Y `trarin[audio]` y `trarin[mp3]`.

## Lo que no hace

Cambios de tempo o de compás dentro del archivo, transponer un patrón, o pasar un `.mid` existente a
receta.
