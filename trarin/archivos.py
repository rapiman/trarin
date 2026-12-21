"""Escribir archivos enteros o no escribirlos.

`escribir_bytes` deja los datos en un temporal junto al destino y lo renombra al
final: si el proceso muere a mitad de camino (un trabajo matado, un corte de
luz, el disco lleno), en el nombre definitivo no queda una sesión a medias, que
Pro Tools abriría rota o no abriría."""

import os
from pathlib import Path


def escribir_bytes(ruta, datos):
    """Escribe 'datos' en 'ruta' de una vez (temporal + renombrar). Devuelve la ruta."""
    ruta = Path(ruta)
    tmp = ruta.with_name(f".{ruta.name}.trarin-{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(datos)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ruta)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return ruta
