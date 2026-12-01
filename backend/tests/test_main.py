import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.logging import JsonFormatter
from app.main import create_app


@pytest.fixture
def client_con_frontend(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    (tmp_path / "index.html").write_text("<html>SPA</html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('ok')")
    monkeypatch.setenv("FRONTEND_DIST", str(tmp_path))
    get_settings.cache_clear()
    try:
        return TestClient(create_app())
    finally:
        get_settings.cache_clear()


def test_sirve_index_en_la_raiz(client_con_frontend: TestClient) -> None:
    res = client_con_frontend.get("/")
    assert res.status_code == 200
    assert "SPA" in res.text


def test_rutas_del_cliente_devuelven_index(client_con_frontend: TestClient) -> None:
    res = client_con_frontend.get("/empresa/AAPL/resumen")
    assert res.status_code == 200
    assert "SPA" in res.text


def test_sirve_archivos_estaticos(client_con_frontend: TestClient) -> None:
    res = client_con_frontend.get("/assets/app.js")
    assert res.status_code == 200
    assert "console.log" in res.text


def test_api_desconocida_es_404_json(client_con_frontend: TestClient) -> None:
    res = client_con_frontend.get("/api/no-existe")
    assert res.status_code == 404
    assert res.json() == {"detail": "Not Found"}


def test_sin_frontend_compilado_solo_hay_api() -> None:
    client = TestClient(create_app())
    assert client.get("/").status_code == 404


def test_formato_json_incluye_campos_extra() -> None:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "hola %s", ("mundo",), None)
    record.ticker = "AAPL"

    payload = json.loads(JsonFormatter().format(record))

    assert payload["msg"] == "hola mundo"
    assert payload["level"] == "INFO"
    assert payload["ticker"] == "AAPL"


def test_el_cliente_http_no_registra_urls_con_keys(capsys: pytest.CaptureFixture[str]) -> None:
    from app.core.logging import QUIET_LOGGERS, configure_logging

    root = logging.getLogger()
    saved = (root.handlers[:], root.level, {n: logging.getLogger(n).level for n in QUIET_LOGGERS})
    try:
        configure_logging("INFO", json_output=False)
        logging.getLogger("httpx2").info("HTTP Request: GET https://x?token=SECRETO")
        logging.getLogger("httpx2").warning("reintento")
        out = capsys.readouterr().out
    finally:
        root.handlers[:], root.level = saved[0], saved[1]
        for name, level in saved[2].items():
            logging.getLogger(name).setLevel(level)
    assert "SECRETO" not in out
    assert "reintento" in out
