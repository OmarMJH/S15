"""Piezas comunes de los proveedores de datos (PLAN.md 2.4).

- Errores tipados: los reintentables (429, 5xx, red) se reintentan; el resto pasa al siguiente
  proveedor de la cadena.
- `RateLimiter`: cubeta de fichas por proveedor.
- `Recorder`: bitácora de llamadas (`api_calls`) y respuestas crudas (`raw_responses`).
- `HttpProvider`: GET JSON con limitador, reintentos con espera creciente y registro.
- `ProviderChain`: respaldo automático según la prioridad configurada.
"""

import gzip
import json
import logging
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx2
from tenacity import RetryCallState, Retrying, retry_if_exception, stop_after_attempt

log = logging.getLogger(__name__)

# Parámetros que nunca se guardan en la base ni en los logs.
SECRET_PARAMS = frozenset({"api_key", "apikey", "token", "key"})


# --- Errores -----------------------------------------------------------------------------


class ProviderError(Exception):
    """Error de un proveedor. `retryable` indica si conviene reintentar con el mismo."""

    retryable = False

    def __init__(
        self,
        provider: str,
        message: str,
        *,
        status: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.message = message
        self.status = status
        self.retry_after = retry_after


class NotConfigured(ProviderError):
    """Falta la API key o el User-Agent del proveedor."""


class NotFound(ProviderError):
    """El recurso no existe (ticker o CIK desconocido)."""


class EmptyData(ProviderError):
    """La respuesta llegó vacía."""


class InvalidResponse(ProviderError):
    """La respuesta no tiene el formato esperado."""


class RateLimited(ProviderError):
    retryable = True


class ProviderUnavailable(ProviderError):
    """Error del servidor (5xx), timeout o falla de red."""

    retryable = True


class AllProvidersFailed(Exception):
    def __init__(self, dataset: str, errors: list[ProviderError]) -> None:
        detail = "; ".join(str(e) for e in errors) or "sin proveedores configurados"
        super().__init__(f"Ningún proveedor respondió para {dataset}: {detail}")
        self.dataset = dataset
        self.errors = errors


# --- Limitador ---------------------------------------------------------------------------


class RateLimiter:
    """Cubeta de fichas: `rate` peticiones por segundo con ráfagas de hasta `burst`."""

    def __init__(
        self,
        rate: float,
        burst: int = 1,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if rate <= 0:
            raise ValueError("rate debe ser > 0")
        self.rate = rate
        self.capacity = float(burst)
        self._tokens = float(burst)
        self._clock = clock
        self._sleep = sleep
        self._updated = clock()
        self._lock = threading.Lock()

    def acquire(self) -> float:
        """Toma una ficha; espera si no hay. Devuelve los segundos esperados."""
        with self._lock:
            now = self._clock()
            self._tokens = min(self.capacity, self._tokens + (now - self._updated) * self.rate)
            self._updated = now
            if self._tokens >= 1:
                self._tokens -= 1
                return 0.0
            wait = (1 - self._tokens) / self.rate
            self._sleep(wait)
            self._tokens = 0.0
            self._updated = self._clock()
            return wait


# --- Registro de llamadas y respuestas ---------------------------------------------------


def redact(params: Mapping[str, Any] | None) -> dict[str, Any]:
    return {k: ("***" if k.lower() in SECRET_PARAMS else v) for k, v in (params or {}).items()}


@dataclass(frozen=True)
class CallRecord:
    provider: str
    endpoint: str
    status: int | None
    latency_ms: int
    error: str | None = None


@dataclass(frozen=True)
class RawRecord:
    provider: str
    endpoint: str
    params: dict[str, Any]
    status: int | None
    payload: bytes  # comprimido con gzip
    instrument_id: int | None = None

    def decoded(self) -> Any:
        return json.loads(gzip.decompress(self.payload))


class Recorder(Protocol):
    def api_call(self, record: CallRecord) -> None: ...
    def raw_response(self, record: RawRecord) -> None: ...


class NullRecorder:
    def api_call(self, record: CallRecord) -> None:
        pass

    def raw_response(self, record: RawRecord) -> None:
        pass


@dataclass
class MemoryRecorder:
    """Para pruebas: guarda los registros en memoria."""

    calls: list[CallRecord] = field(default_factory=list)
    raws: list[RawRecord] = field(default_factory=list)

    def api_call(self, record: CallRecord) -> None:
        self.calls.append(record)

    def raw_response(self, record: RawRecord) -> None:
        self.raws.append(record)


def compress_json(data: Any) -> bytes:
    return gzip.compress(json.dumps(data, default=str, separators=(",", ":")).encode())


# --- Proveedor HTTP ----------------------------------------------------------------------


def _wait(backoff_base: float, max_wait: float) -> Callable[[RetryCallState], float]:
    def wait(state: RetryCallState) -> float:
        exc = state.outcome.exception() if state.outcome else None
        if isinstance(exc, ProviderError) and exc.retry_after is not None:
            return float(min(exc.retry_after, max_wait))
        return float(min(backoff_base * 2 ** (state.attempt_number - 1), max_wait))

    return wait


def make_retrying(
    *,
    max_attempts: int,
    backoff_base: float,
    max_wait: float,
    sleep: Callable[[float], None],
) -> Retrying:
    """Reintenta solo errores reintentables, con espera creciente o la que pida `Retry-After`."""
    return Retrying(
        retry=retry_if_exception(lambda e: isinstance(e, ProviderError) and e.retryable),
        stop=stop_after_attempt(max_attempts),
        wait=_wait(backoff_base, max_wait),
        sleep=sleep,
        reraise=True,
    )


def _retry_after(response: httpx2.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


class HttpProvider:
    """Base de los proveedores que hablan JSON por HTTP."""

    name = "http"

    def __init__(
        self,
        *,
        limiter: RateLimiter,
        recorder: Recorder | None = None,
        client: httpx2.Client | None = None,
        headers: Mapping[str, str] | None = None,
        max_attempts: int = 4,
        backoff_base: float = 1.0,
        max_wait: float = 60.0,
        timeout: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.limiter = limiter
        self.recorder: Recorder = recorder or NullRecorder()
        self.client = client or httpx2.Client(timeout=timeout, follow_redirects=True)
        self.headers = dict(headers or {})
        self.max_attempts = max_attempts
        self.backoff_base = backoff_base
        self.max_wait = max_wait
        self.sleep = sleep

    def _retrying(self) -> Retrying:
        return make_retrying(
            max_attempts=self.max_attempts,
            backoff_base=self.backoff_base,
            max_wait=self.max_wait,
            sleep=self.sleep,
        )

    def get_json(
        self,
        endpoint: str,
        url: str,
        params: Mapping[str, Any] | None = None,
        *,
        instrument_id: int | None = None,
    ) -> Any:
        """GET con limitador y reintentos. Guarda la respuesta cruda antes de devolverla."""
        return self._retrying()(self._attempt, endpoint, url, params, instrument_id)

    def _attempt(
        self,
        endpoint: str,
        url: str,
        params: Mapping[str, Any] | None,
        instrument_id: int | None,
    ) -> Any:
        self.limiter.acquire()
        started = time.perf_counter()
        try:
            response = self.client.get(url, params=dict(params or {}), headers=self.headers)
        except httpx2.HTTPError as exc:
            self._record(endpoint, None, started, f"{type(exc).__name__}: {exc}")
            raise ProviderUnavailable(self.name, f"falla de red: {type(exc).__name__}") from exc

        status = response.status_code
        if status == 429:
            self._record(endpoint, status, started, "límite de peticiones")
            raise RateLimited(
                self.name,
                "límite de peticiones (429)",
                status=status,
                retry_after=_retry_after(response),
            )
        if status >= 500:
            self._record(endpoint, status, started, f"HTTP {status}")
            raise ProviderUnavailable(self.name, f"error del servidor ({status})", status=status)
        if status == 404:
            self._record(endpoint, status, started, "no encontrado")
            raise NotFound(self.name, f"no encontrado: {endpoint}", status=status)
        if status >= 400:
            self._record(endpoint, status, started, f"HTTP {status}")
            raise ProviderError(self.name, f"respuesta {status} en {endpoint}", status=status)

        try:
            data = response.json()
        except ValueError as exc:
            self._record(endpoint, status, started, "JSON inválido")
            raise InvalidResponse(self.name, f"JSON inválido en {endpoint}", status=status) from exc

        self._record(endpoint, status, started, None)
        self.recorder.raw_response(
            RawRecord(
                provider=self.name,
                endpoint=endpoint,
                params=redact(params),
                status=status,
                payload=gzip.compress(response.content),
                instrument_id=instrument_id,
            )
        )
        return data

    def _record(self, endpoint: str, status: int | None, started: float, error: str | None) -> None:
        self.recorder.api_call(
            CallRecord(
                provider=self.name,
                endpoint=endpoint,
                status=status,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error=error,
            )
        )


# --- Cadena de respaldo ------------------------------------------------------------------


@dataclass(frozen=True)
class ChainResult[T]:
    value: T
    provider: str
    errors: list[ProviderError]


class NamedProvider(Protocol):
    @property
    def name(self) -> str: ...


class ProviderChain[P: NamedProvider]:
    """Prueba los proveedores en orden de prioridad hasta que uno responda (PLAN.md 2.4)."""

    def __init__(self, dataset: str, providers: Iterable[P]) -> None:
        self.dataset = dataset
        self.providers = list(providers)

    @property
    def names(self) -> list[str]:
        return [p.name for p in self.providers]

    def run[T](self, fn: Callable[[P], T]) -> ChainResult[T]:
        errors: list[ProviderError] = []
        for provider in self.providers:
            try:
                return ChainResult(fn(provider), provider.name, errors)
            except ProviderError as exc:
                log.warning(
                    "proveedor falló; se intenta el siguiente",
                    extra={"dataset": self.dataset, "provider": provider.name, "error": str(exc)},
                )
                errors.append(exc)
        raise AllProvidersFailed(self.dataset, errors)
