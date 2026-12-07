"""Devolver al sistema la memoria que el proceso ya no usa (PLAN.md 3.5).

glibc conserva la memoria liberada para reusarla, así que el worker se quedaba con lo que usó el
job más pesado (en la prueba del VPS, 349 MB después de un pico de 390). `malloc_trim` la
regresa. Fuera de Linux (o sin glibc) no hace nada.
"""

import ctypes
import gc
from functools import lru_cache
from typing import Any


@lru_cache(maxsize=1)
def _libc() -> Any:
    try:
        return ctypes.CDLL("libc.so.6")
    except OSError:
        return None


def release_memory() -> None:
    gc.collect()
    libc = _libc()
    if libc is not None:
        libc.malloc_trim(0)
