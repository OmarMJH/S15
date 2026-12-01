"""Respaldo semanal de la base (PLAN.md 6.5).

El job `mantenimiento` corre `pg_dump` en formato custom (el mismo de `make backup`, se restaura
con `make restore`). El archivo se escribe primero con un nombre temporal y se renombra al
terminar, así que nunca queda un respaldo a medias con nombre válido.

- `BACKUP_DIR`: carpeta principal (en Docker, el volumen `backups` del worker).
- `BACKUP_COPY_DIR`: copia fuera de WSL (una carpeta de Windows, idealmente sincronizada con
  OneDrive o Drive). Si falla la copia, el respaldo principal se conserva y el job lo avisa.
- En cada carpeta se conservan los últimos `BACKUP_KEEP` (8). Solo se borran archivos con el
  nombre de los respaldos (`s15-AAAAMMDD-HHMMSS.dump`); nada más de la carpeta se toca.
"""

import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url

BACKUP_NAME = re.compile(r"^s15-\d{8}-\d{6}\.dump$")
DUMP_TIMEOUT = 30 * 60

Runner = Callable[..., subprocess.CompletedProcess[Any]]


class BackupError(Exception):
    """No se pudo generar el respaldo principal."""


@dataclass(frozen=True)
class BackupResult:
    file: str
    size_bytes: int
    copied: bool
    copy_error: str | None
    removed: int


def backup_name(now: datetime) -> str:
    return f"s15-{now:%Y%m%d-%H%M%S}.dump"


def pg_dump_command(database_url: str, target: Path) -> tuple[list[str], dict[str, str]]:
    """Argumentos y entorno de `pg_dump`. La contraseña va en `PGPASSWORD`, no en la línea de
    comandos (que cualquiera ve con `ps`)."""
    url = make_url(database_url)
    if not url.database:
        raise BackupError("DATABASE_URL no indica la base de datos")
    args = ["pg_dump", "--format=custom", f"--file={target}", f"--dbname={url.database}"]
    if url.host:
        args.append(f"--host={url.host}")
    if url.port:
        args.append(f"--port={url.port}")
    if url.username:
        args.append(f"--username={url.username}")
    env = {**os.environ, "PGCONNECT_TIMEOUT": "10"}
    if url.password:
        env["PGPASSWORD"] = str(url.password)
    return args, env


def prune(folder: Path, keep: int) -> int:
    """Deja los `keep` respaldos más recientes de la carpeta. Devuelve cuántos borró."""
    backups = sorted(p for p in folder.iterdir() if p.is_file() and BACKUP_NAME.match(p.name))
    old = backups[:-keep] if keep > 0 else backups
    for path in old:
        path.unlink()
    return len(old)


def _copy(source: Path, folder: Path) -> None:
    """Copia con nombre temporal y renombra al final (la carpeta puede sincronizarse a la nube)."""
    partial = folder / f".{source.name}.partial"
    shutil.copyfile(source, partial)
    partial.replace(folder / source.name)


def run_backup(
    *,
    database_url: str,
    backup_dir: Path,
    copy_dir: Path | None,
    keep: int,
    now: datetime,
    runner: Runner = subprocess.run,
) -> BackupResult:
    """Genera el respaldo, lo copia y aplica la retención. `BackupError` si no hay respaldo."""
    if not backup_dir.is_dir():
        raise BackupError(f"no existe la carpeta de respaldos {backup_dir}")
    name = backup_name(now)
    target = backup_dir / name
    partial = backup_dir / f".{name}.partial"
    args, env = pg_dump_command(database_url, partial)
    try:
        done = runner(args, env=env, capture_output=True, text=True, timeout=DUMP_TIMEOUT)
    except FileNotFoundError as exc:
        raise BackupError("pg_dump no está instalado") from exc
    except subprocess.TimeoutExpired as exc:
        partial.unlink(missing_ok=True)
        raise BackupError("pg_dump tardó más de 30 minutos") from exc
    if done.returncode != 0:
        partial.unlink(missing_ok=True)
        detail = (done.stderr or "").strip().splitlines()
        raise BackupError(f"pg_dump falló: {detail[-1] if detail else done.returncode}")
    partial.replace(target)
    removed = prune(backup_dir, keep)

    copied, copy_error = False, None
    if copy_dir is not None:
        try:
            if not copy_dir.is_dir():
                raise FileNotFoundError(f"no existe {copy_dir}")
            if not copy_dir.samefile(backup_dir):
                _copy(target, copy_dir)
                removed += prune(copy_dir, keep)
            copied = True
        except OSError as exc:
            copy_error = f"{type(exc).__name__}: {exc}"
    return BackupResult(
        file=name,
        size_bytes=target.stat().st_size,
        copied=copied,
        copy_error=copy_error,
        removed=removed,
    )
