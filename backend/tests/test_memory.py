"""release_memory: regresa la memoria libre al sistema sin romper fuera de glibc."""

import pytest

from app.core import memory


def test_libera_memoria_con_glibc() -> None:
    memory._libc.cache_clear()
    memory.release_memory()  # en Linux con glibc llama a malloc_trim


def test_sin_glibc_no_hace_nada(monkeypatch: pytest.MonkeyPatch) -> None:
    def falta(name: str) -> None:
        raise OSError(name)

    memory._libc.cache_clear()
    monkeypatch.setattr(memory.ctypes, "CDLL", falta)
    try:
        assert memory._libc() is None
        memory.release_memory()
    finally:
        memory._libc.cache_clear()
