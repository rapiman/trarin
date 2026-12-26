"""Archivos MIDI estándar (.mid): `leer` (formatos 0 y 1: pistas con sus notas,
tempo y compás) y `armar` (los bytes de uno nuevo, formato 1)."""

import struct

PPQ = 960                      # ticks por negra de lo que arma trarin


class ErrorMidi(Exception):
    pass


def _vlq(b, i):
    v = 0
    while True:
        c = b[i]
        i += 1
        v = (v << 7) | (c & 0x7F)
        if c < 0x80:
            return v, i


def _a_vlq(v):
    out = [v & 0x7F]
    while v > 0x7F:
        v >>= 7
        out.append(0x80 | (v & 0x7F))
    return bytes(reversed(out))


def _trozo(eventos, fin):
    """MTrk con los eventos [(tick, orden, bytes)] y el final de pista en 'fin'."""
    partes, antes = [], 0
    for t, _, ev in sorted(eventos, key=lambda e: e[:2]):
        partes.append(_a_vlq(t - antes) + ev)
        antes = t
    b = b"".join(partes) + _a_vlq(max(fin - antes, 0)) + b"\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(b)) + b


def armar(pistas, bpm, numerador, denominador, fin):
    """Bytes de un .mid formato 1: una pista de tempo y compás, y una por cada
    {'nombre', 'canal' (1 a 16), 'notas': [(tick, largo, nota, velocidad)]}, más
    'controles': [(tick, número de CC o 'pitch', valor)] y 'rango_pitch' (semitonos)
    si los tiene. bpm en negras; todas las pistas terminan en el tick 'fin'."""
    conductor = [(0, 0, b"\xff\x58\x04" + bytes([numerador, denominador.bit_length() - 1, 24, 8])),
                 (0, 1, b"\xff\x51\x03" + round(60e6 / bpm).to_bytes(3, "big"))]
    trozos = [_trozo(conductor, fin)]
    for p in pistas:
        nombre = p["nombre"].encode("latin-1", "replace")
        ev = [(0, 0, b"\xff\x03" + _a_vlq(len(nombre)) + nombre)]
        c = p["canal"] - 1
        if p.get("rango_pitch"):
            for cc, v in ((101, 0), (100, 0), (6, p["rango_pitch"]), (38, 0), (101, 127), (100, 127)):
                ev.append((0, 0, bytes([0xB0 | c, cc, v])))
        for t, control, v in p.get("controles") or []:                 # después de apagar y antes de tocar
            ev.append((t, 1.5, bytes([0xE0 | c, v & 0x7F, v >> 7]) if control == "pitch" else bytes([0xB0 | c, control, v])))
        for t, largo, nota, vel in p["notas"]:
            ev.append((t, 2, bytes([0x90 | c, nota, vel])))
            ev.append((t + largo, 1, bytes([0x80 | c, nota, 0])))      # apagar antes que volver a tocar
        trozos.append(_trozo(ev, fin))
    return b"MThd" + struct.pack(">IHHH", 6, 1, len(trozos), PPQ) + b"".join(trozos)


def leer(ruta):
    """{'formato', 'ppq', 'tempo': [(tick, bpm)], 'compases': [(tick, num, den)],
    'pistas': [{'nombre', 'notas': [(tick, largo, nota, velocidad, canal)],
    'controles': [(tick, número de CC o 'pitch', valor, canal)]}]}.
    Los ticks son del archivo (ppq por negra)."""
    b = open(ruta, "rb").read()
    if b[:4] != b"MThd":
        raise ErrorMidi(f"{ruta} no es un archivo MIDI")
    formato, ntr, div = struct.unpack(">HHH", b[8:14])
    if div & 0x8000:
        raise ErrorMidi(f"{ruta}: división SMPTE no soportada")
    i = 8 + struct.unpack(">I", b[4:8])[0]
    out = {"formato": formato, "ppq": div, "tempo": [], "compases": [], "pistas": []}
    for _ in range(ntr):
        while b[i:i + 4] != b"MTrk":
            if i + 8 > len(b):
                raise ErrorMidi(f"{ruta}: faltan pistas")
            i += 8 + struct.unpack(">I", b[i + 4:i + 8])[0]
        ln = struct.unpack(">I", b[i + 4:i + 8])[0]
        j, fin = i + 8, i + 8 + ln
        tick, estado, nombre = 0, 0, ""
        abiertas, notas, controles = {}, [], []
        while j < fin:
            dt, j = _vlq(b, j)
            tick += dt
            c = b[j]
            if c == 0xFF:
                tipo = b[j + 1]
                n, k = _vlq(b, j + 2)
                datos = b[k:k + n]
                j = k + n
                if tipo == 0x03 and not nombre:
                    nombre = datos.decode("latin-1")
                elif tipo == 0x51 and n == 3:
                    out["tempo"].append((tick, round(60e6 / int.from_bytes(datos, "big"), 6)))
                elif tipo == 0x58 and n >= 2:
                    out["compases"].append((tick, datos[0], 2 ** datos[1]))
                continue
            if c in (0xF0, 0xF7):
                n, k = _vlq(b, j + 1)
                j = k + n
                continue
            if c & 0x80:
                estado = c
                j += 1
            alto, canal = estado & 0xF0, estado & 0x0F
            if alto in (0xC0, 0xD0):
                j += 1
                continue
            d1, d2 = b[j], b[j + 1]
            j += 2
            if alto == 0xB0:
                controles.append((tick, d1, d2, canal))
            elif alto == 0xE0:
                controles.append((tick, "pitch", d1 | d2 << 7, canal))
            elif alto == 0x90 and d2 > 0:
                abiertas.setdefault((canal, d1), []).append((tick, d2))
            elif alto == 0x80 or (alto == 0x90 and d2 == 0):
                pila = abiertas.get((canal, d1))
                if pila:
                    t0, vel = pila.pop(0)
                    notas.append((t0, max(tick - t0, 1), d1, vel, canal))
        for (canal, nota), pila in abiertas.items():      # notas sin apagar: hasta el final de la pista
            for t0, vel in pila:
                notas.append((t0, max(tick - t0, 1), nota, vel, canal))
        notas.sort()
        out["pistas"].append({"nombre": nombre, "notas": notas, "controles": controles})
        i = fin
    return out
