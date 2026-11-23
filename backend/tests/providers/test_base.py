from collections.abc import Callable

import httpx2
import pytest

from app.providers.base import (
    AllProvidersFailed,
    EmptyData,
    HttpProvider,
    InvalidResponse,
    MemoryRecorder,
    NotFound,
    ProviderChain,
    ProviderError,
    ProviderUnavailable,
    RateLimited,
    RateLimiter,
    redact,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_provider(
    handler: Callable[[httpx2.Request], httpx2.Response],
    recorder: MemoryRecorder,
    sleeps: list[float],
    max_attempts: int = 4,
) -> HttpProvider:
    provider = HttpProvider(
        limiter=RateLimiter(rate=1000, burst=1000),
        recorder=recorder,
        client=httpx2.Client(transport=httpx2.MockTransport(handler)),
        max_attempts=max_attempts,
        backoff_base=1.0,
        sleep=sleeps.append,
    )
    provider.name = "prueba"
    return provider


def test_limitador_permite_rafaga_y_luego_espera() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rate=2, burst=2, clock=clock, sleep=clock.sleep)

    waits = [limiter.acquire() for _ in range(4)]

    assert waits[:2] == [0.0, 0.0]
    assert waits[2:] == [pytest.approx(0.5), pytest.approx(0.5)]


def test_limitador_recupera_fichas_con_el_tiempo() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rate=1, burst=1, clock=clock, sleep=clock.sleep)
    limiter.acquire()
    clock.now += 5
    assert limiter.acquire() == 0.0


def test_limitador_rechaza_tasa_invalida() -> None:
    with pytest.raises(ValueError, match="rate"):
        RateLimiter(rate=0)


def test_redact_oculta_secretos() -> None:
    assert redact({"api_key": "secreto", "series_id": "DTB3"}) == {
        "api_key": "***",
        "series_id": "DTB3",
    }


def test_respuesta_correcta_registra_llamada_y_crudo() -> None:
    recorder, sleeps = MemoryRecorder(), []
    provider = make_provider(lambda r: httpx2.Response(200, json={"ok": True}), recorder, sleeps)

    data = provider.get_json("demo", "https://example.test/x", {"api_key": "k", "q": 1})

    assert data == {"ok": True}
    assert [(c.endpoint, c.status, c.error) for c in recorder.calls] == [("demo", 200, None)]
    assert recorder.raws[0].decoded() == {"ok": True}
    assert recorder.raws[0].params == {"api_key": "***", "q": 1}  # nunca se guarda la key


def test_429_respeta_retry_after_y_reintenta() -> None:
    responses = iter(
        [httpx2.Response(429, headers={"Retry-After": "7"}), httpx2.Response(200, json=[1])]
    )
    recorder, sleeps = MemoryRecorder(), []
    provider = make_provider(lambda r: next(responses), recorder, sleeps)

    assert provider.get_json("demo", "https://example.test/x") == [1]
    assert sleeps == [7.0]
    assert [c.status for c in recorder.calls] == [429, 200]


def test_error_5xx_reintenta_con_espera_creciente_y_se_rinde() -> None:
    recorder, sleeps = MemoryRecorder(), []
    provider = make_provider(lambda r: httpx2.Response(503), recorder, sleeps, max_attempts=4)

    with pytest.raises(ProviderUnavailable):
        provider.get_json("demo", "https://example.test/x")
    assert sleeps == [1.0, 2.0, 4.0]
    assert len(recorder.calls) == 4
    assert recorder.raws == []


def test_falla_de_red_se_reintenta() -> None:
    attempts = {"n": 0}

    def handler(request: httpx2.Request) -> httpx2.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx2.ConnectError("sin red", request=request)
        return httpx2.Response(200, json={})

    recorder, sleeps = MemoryRecorder(), []
    provider = make_provider(handler, recorder, sleeps)

    assert provider.get_json("demo", "https://example.test/x") == {}
    assert recorder.calls[0].status is None
    assert recorder.calls[0].error is not None


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx2.Response(404), NotFound),
        (httpx2.Response(400), ProviderError),
        (httpx2.Response(200, content=b"<html>"), InvalidResponse),
    ],
)
def test_errores_no_reintentables(response: httpx2.Response, error: type[Exception]) -> None:
    recorder, sleeps = MemoryRecorder(), []
    provider = make_provider(lambda r: response, recorder, sleeps)

    with pytest.raises(error):
        provider.get_json("demo", "https://example.test/x")
    assert sleeps == []
    assert len(recorder.calls) == 1


class Fake:
    def __init__(self, name: str, result: object = None, error: Exception | None = None) -> None:
        self.name = name
        self.result = result
        self.error = error

    def fetch(self) -> object:
        if self.error:
            raise self.error
        return self.result


def test_cadena_usa_el_respaldo_si_el_primero_falla() -> None:
    chain = ProviderChain(
        "precios",
        [Fake("a", error=EmptyData("a", "vacío")), Fake("b", result=42), Fake("c", result=0)],
    )

    result = chain.run(lambda p: p.fetch())

    assert (result.value, result.provider) == (42, "b")
    assert [e.provider for e in result.errors] == ["a"]
    assert chain.names == ["a", "b", "c"]


def test_cadena_falla_si_todos_fallan() -> None:
    chain = ProviderChain(
        "precios",
        [Fake("a", error=RateLimited("a", "429")), Fake("b", error=NotFound("b", "404"))],
    )

    with pytest.raises(AllProvidersFailed) as info:
        chain.run(lambda p: p.fetch())
    assert [e.provider for e in info.value.errors] == ["a", "b"]


def test_cadena_vacia_explica_que_no_hay_proveedores() -> None:
    with pytest.raises(AllProvidersFailed, match="sin proveedores configurados"):
        ProviderChain[Fake]("macro", []).run(lambda p: p.fetch())
