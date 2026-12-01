"""Respaldo semanal: `pg_dump` simulado, copia fuera de WSL y retención."""

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.services.backup import BackupError, pg_dump_command, prune, run_backup

NOW = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)
URL = "postgresql+psycopg://s15:secreta@db:5432/s15"


class FakeDump:
    """Escribe el archivo que pide `--file`, como `pg_dump`."""

    def __init__(self, returncode: int = 0, stderr: str = "") -> None:
        self.returncode = returncode
        self.stderr = stderr
        self.calls: list[tuple[list[str], dict[str, str]]] = []

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((args, kwargs["env"]))
        target = Path(next(a for a in args if a.startswith("--file=")).removeprefix("--file="))
        target.write_bytes(b"PGDMP" + b"x" * 95)
        return subprocess.CompletedProcess(args, self.returncode, "", self.stderr)


def old_backups(folder: Path, n: int) -> list[Path]:
    paths = [folder / f"s15-202611{day:02d}-030000.dump" for day in range(1, n + 1)]
    for p in paths:
        p.write_bytes(b"viejo")
    return paths


def test_la_contrasena_va_en_el_entorno_y_no_en_los_argumentos(tmp_path: Path) -> None:
    args, env = pg_dump_command(URL, tmp_path / "x.dump")

    assert args == [
        "pg_dump",
        "--format=custom",
        f"--file={tmp_path / 'x.dump'}",
        "--dbname=s15",
        "--host=db",
        "--port=5432",
        "--username=s15",
    ]
    assert not any("secreta" in a for a in args)
    assert env["PGPASSWORD"] == "secreta"


def test_respalda_copia_y_conserva_los_ultimos_ocho(tmp_path: Path) -> None:
    main, copy = tmp_path / "main", tmp_path / "copia"
    main.mkdir()
    copy.mkdir()
    old_backups(main, 9)
    old_backups(copy, 3)
    (copy / "notas.txt").write_text("no se toca")

    result = run_backup(
        database_url=URL, backup_dir=main, copy_dir=copy, keep=8, now=NOW, runner=FakeDump()
    )

    assert result.file == "s15-20261206-080000.dump"
    assert (result.size_bytes, result.copied, result.copy_error) == (100, True, None)
    assert result.removed == 2  # 10 en la principal → 8
    kept = sorted(p.name for p in main.iterdir())
    assert len(kept) == 8
    assert kept[-1] == result.file
    assert "s15-20261101-030000.dump" not in kept
    assert (copy / result.file).read_bytes().startswith(b"PGDMP")
    assert (copy / "notas.txt").exists()
    assert not list(main.glob(".*partial"))
    assert not list(copy.glob(".*partial"))


def test_si_pg_dump_falla_no_deja_archivos_a_medias(tmp_path: Path) -> None:
    dump = FakeDump(returncode=1, stderr="pg_dump: error: connection to server failed\n")

    with pytest.raises(BackupError, match="connection to server failed"):
        run_backup(
            database_url=URL, backup_dir=tmp_path, copy_dir=None, keep=8, now=NOW, runner=dump
        )
    assert list(tmp_path.iterdir()) == []


def test_sin_pg_dump_instalado(tmp_path: Path) -> None:
    def missing(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("pg_dump")

    with pytest.raises(BackupError, match="no está instalado"):
        run_backup(
            database_url=URL, backup_dir=tmp_path, copy_dir=None, keep=8, now=NOW, runner=missing
        )


def test_si_falla_la_copia_se_conserva_el_respaldo(tmp_path: Path) -> None:
    result = run_backup(
        database_url=URL,
        backup_dir=tmp_path,
        copy_dir=tmp_path / "no-existe",
        keep=8,
        now=NOW,
        runner=FakeDump(),
    )

    assert not result.copied
    assert result.copy_error is not None
    assert "no-existe" in result.copy_error
    assert (tmp_path / result.file).exists()


def test_la_misma_carpeta_no_se_copia_dos_veces(tmp_path: Path) -> None:
    result = run_backup(
        database_url=URL, backup_dir=tmp_path, copy_dir=tmp_path, keep=8, now=NOW, runner=FakeDump()
    )

    assert result.copied
    assert [p.name for p in tmp_path.iterdir()] == [result.file]


def test_sin_carpeta_principal(tmp_path: Path) -> None:
    with pytest.raises(BackupError, match="no existe"):
        run_backup(
            database_url=URL,
            backup_dir=tmp_path / "x",
            copy_dir=None,
            keep=8,
            now=NOW,
            runner=FakeDump(),
        )


def test_prune_solo_toca_respaldos(tmp_path: Path) -> None:
    old_backups(tmp_path, 3)
    (tmp_path / "s15-manual.dump").write_text("otro nombre")

    assert prune(tmp_path, 1) == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "s15-20261103-030000.dump",
        "s15-manual.dump",
    ]
