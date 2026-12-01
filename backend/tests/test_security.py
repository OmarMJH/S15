from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    get_settings.cache_clear()
    yield TestClient(create_app(), base_url="http://localhost:8000")
    get_settings.cache_clear()


def test_host_ajeno_es_rechazado(client: TestClient) -> None:
    # DNS rebinding: la página llega a 127.0.0.1 pero con el Host de su propio dominio.
    res = client.get("/api/glossary", headers={"host": "atacante.example"})
    assert res.status_code == 400


def test_localhost_y_127_son_aceptados(client: TestClient) -> None:
    assert client.get("/api/glossary").status_code == 200
    assert client.get("/api/glossary", headers={"host": "127.0.0.1:8000"}).status_code == 200


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_otra_pagina_no_puede_modificar_datos(client: TestClient, method: str) -> None:
    res = client.request(
        method, "/api/jobs/refresh", headers={"origin": "https://atacante.example"}
    )
    assert res.status_code == 403


def test_origin_null_es_rechazado(client: TestClient) -> None:
    # iframes con sandbox y archivos locales mandan `Origin: null`.
    res = client.post("/api/jobs/refresh", headers={"origin": "null"})
    assert res.status_code == 403


def test_otro_puerto_de_localhost_es_otro_sitio(client: TestClient) -> None:
    res = client.post("/api/jobs/refresh", headers={"origin": "http://localhost:3000"})
    assert res.status_code == 403


def test_misma_pagina_pasa_la_proteccion(client: TestClient) -> None:
    # Sin base de pruebas el endpoint falla más adelante, pero no con el 403 del middleware.
    res = client.post("/api/no-existe", headers={"origin": "http://localhost:8000"})
    assert res.status_code == 404


def test_sin_origin_pasa_la_proteccion(client: TestClient) -> None:
    # curl y scripts no mandan Origin: no hay una página de por medio.
    assert client.post("/api/no-existe").status_code == 404


def test_lecturas_desde_otra_pagina_no_se_bloquean(client: TestClient) -> None:
    # El navegador no deja que la otra página lea la respuesta (no hay CORS).
    res = client.get("/api/glossary", headers={"origin": "https://atacante.example"})
    assert res.status_code == 200


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", ["localhost", "127.0.0.1"]),
        ("localhost, mi-pc ,", ["localhost", "mi-pc"]),
    ],
)
def test_allowed_hosts_desde_el_entorno(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str, expected: list[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ALLOWED_HOSTS", value)
    get_settings.cache_clear()
    try:
        assert get_settings().allowed_hosts == expected
    finally:
        get_settings.cache_clear()
