"""Sentimiento de titulares con un modelo de lenguaje local (PLAN.md 1.12 y 3.4).

- Modelo: DistilRoBERTa ajustado con noticias financieras (mrm8488, licencia Apache 2.0), en
  la versión ONNX cuantizada de Xenova (83 MB). Corre en CPU con onnxruntime, sin servicios
  externos ni costo por consulta. En 2,388 titulares etiquetados de un conjunto que no usó al
  entrenarse (zeroshot/twitter-financial-news-sentiment) acertó 77 % (FinBERT, 75 %; el
  diccionario VADER, 49 %) y confundió positivo con negativo en 2 %.
- Un titular a la vez, sin lotes: la cuantización dinámica calcula su escala con todo el lote,
  así que en lote la calificación de un titular cambiaba según los demás (3.7 ms por titular).
- Se descarga la primera vez en `MODELS_DIR`, de una revisión fija de Hugging Face, y se
  verifica el SHA-256 de cada archivo: si no coincide, no se usa.
- Se carga para cada lote (0.1 s, ~100 MB) y se libera al terminar (`release_memory`), para no
  ocupar memoria en la API ni en el worker entre una revisión y otra; queda la librería de
  onnxruntime (~40 MB) en el proceso que ya calificó.
- Califica solo el titular: el resumen de Finnhub suele venir cortado o ser genérico.
- Sin telemetría: onnxruntime 1.32 trae la de Microsoft (1DS) activada en Linux; se apaga con
  ORT_DISABLE_TELEMETRY antes de importarlo.
"""

import hashlib
import logging
import os
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx2
import numpy as np
import yaml
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.analytics.news import Label, Matcher, Scored, company_aliases
from app.core.memory import release_memory
from app.db.models import Instrument, News

log = logging.getLogger(__name__)

# Antes de cualquier importación de onnxruntime (ver el docstring).
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

MAX_TOKENS = 64
# Sube cuando cambia cómo se califica con el mismo modelo: se vuelve a calificar todo.
SCORING_VERSION = 2  # 2: un titular a la vez
# Las noticias se conservan 90 días; más atrás no hay nada que calificar.
HORIZON = timedelta(days=90)
ALIASES_FILE = Path(__file__).resolve().parents[3] / "config" / "news_aliases.yaml"


@dataclass(frozen=True)
class ModelSpec:
    name: str
    repo: str
    revision: str
    # ruta en el repositorio → SHA-256
    files: dict[str, str]
    # índice de salida del modelo → etiqueta
    labels: tuple[Label, ...]

    @property
    def version(self) -> str:
        """Se guarda con cada calificación: si cambia el modelo, se vuelve a calificar."""
        return f"{self.repo.split('/')[-1][:40]}@{self.revision[:8]}:{SCORING_VERSION}"


MODEL = ModelSpec(
    name="DistilRoBERTa de noticias financieras",
    repo="Xenova/distilroberta-finetuned-financial-news-sentiment-analysis",
    revision="e6953e30167c7fc3d1ad62f3df31617dd712fbc1",
    files={
        "onnx/model_quantized.onnx": (
            "8fcf4873bf5e1679c77205ce621acecdd2cd8dd5baf18e930f10428008ed48ec"
        ),
        "tokenizer.json": "1f325de61b2d8f48f2580c234ef57f927ffb952ea8617a9820559ec6b7b687e5",
    },
    labels=("negativa", "neutral", "positiva"),  # id2label de config.json
)


class SentimentUnavailable(Exception):
    """El modelo no se pudo usar (desactivado, sin descarga, archivo alterado)."""


@dataclass(frozen=True)
class Classification:
    label: Label
    score: float  # P(positiva) − P(negativa), de −1 a 1
    probabilities: dict[str, float]


class SentimentModel(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def version(self) -> str: ...

    def classify(self, texts: Sequence[str]) -> list[Classification]: ...


class DisabledSentiment:
    """Sin modelo: lo que pida calificar queda pendiente, con el motivo."""

    name = "sin modelo"
    version = "ninguno"

    def __init__(self, reason: str = "desactivado (NEWS_SENTIMENT=false)") -> None:
        self.reason = reason

    def classify(self, texts: Sequence[str]) -> list[Classification]:
        raise SentimentUnavailable(self.reason)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=1, keepdims=True)
    exp = np.exp(shifted)
    result: np.ndarray = exp / exp.sum(axis=1, keepdims=True)
    return result


def classifications(probs: np.ndarray, labels: Sequence[Label]) -> list[Classification]:
    """Etiqueta (la más probable) y puntaje P(positiva) − P(negativa) de cada fila."""
    pos, neg = labels.index("positiva"), labels.index("negativa")
    return [
        Classification(
            label=labels[int(row.argmax())],
            score=float(row[pos] - row[neg]),
            probabilities={label: float(p) for label, p in zip(labels, row, strict=True)},
        )
        for row in probs
    ]


@dataclass
class OnnxSentiment:
    """El modelo de `MODEL` con onnxruntime; descarga sus archivos la primera vez."""

    directory: Path
    spec: ModelSpec = MODEL
    threads: int = 2
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def name(self) -> str:
        return self.spec.name

    @property
    def version(self) -> str:
        return self.spec.version

    @property
    def folder(self) -> Path:
        return self.directory / self.spec.repo.replace("/", "--") / self.spec.revision

    def ensure_files(self, client: httpx2.Client | None = None) -> Path:
        """Descarga lo que falte y verifica cada archivo; devuelve la carpeta del modelo."""
        with self._lock:
            for name, expected in self.spec.files.items():
                path = self.folder / name
                if path.exists() and _sha256(path) == expected:
                    continue
                self._download(name, path, expected, client)
        return self.folder

    def _download(self, name: str, path: Path, expected: str, client: httpx2.Client | None) -> None:
        url = f"https://huggingface.co/{self.spec.repo}/resolve/{self.spec.revision}/{name}"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
        log.info("descargando el modelo de sentimiento", extra={"file": name})
        own = client is None
        http = client or httpx2.Client(timeout=120, follow_redirects=True)
        try:
            with http.stream("GET", url) as response:
                response.raise_for_status()
                with tmp.open("wb") as fh:
                    for chunk in response.iter_bytes(1 << 20):
                        fh.write(chunk)
        except httpx2.HTTPError as exc:
            tmp.unlink(missing_ok=True)
            raise SentimentUnavailable(
                f"no se pudo descargar el modelo de sentimiento ({type(exc).__name__})"
            ) from exc
        finally:
            if own:
                http.close()
        if _sha256(tmp) != expected:
            tmp.unlink(missing_ok=True)
            raise SentimentUnavailable(f"el archivo {name} del modelo no coincide con su SHA-256")
        tmp.replace(path)  # atómico: la API y el worker pueden descargar a la vez

    def classify(self, texts: Sequence[str]) -> list[Classification]:
        if not texts:
            return []
        folder = self.ensure_files()
        # Importación tardía: solo el proceso que califica carga onnxruntime.
        import onnxruntime as ort
        from tokenizers import Tokenizer

        ort.disable_telemetry_events()

        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=MAX_TOKENS)
        options = ort.SessionOptions()
        options.intra_op_num_threads = self.threads
        session = ort.InferenceSession(
            str(folder / "onnx/model_quantized.onnx"),
            options,
            providers=["CPUExecutionProvider"],
        )
        rows = []
        try:
            for text in texts:  # uno por uno: en lote el resultado depende de los vecinos
                encoded = tokenizer.encode(text)
                feed: dict[str, Any] = {
                    "input_ids": np.array([encoded.ids], dtype=np.int64),
                    "attention_mask": np.array([encoded.attention_mask], dtype=np.int64),
                }
                rows.append(np.asarray(session.run(None, feed)[0])[0])
        finally:
            del session, tokenizer
            release_memory()  # el modelo no se queda en la API ni en el worker
        return classifications(softmax(np.array(rows)), self.spec.labels)


# --- Calificar lo pendiente --------------------------------------------------------------


@dataclass(frozen=True)
class ScoringResult:
    scored: int
    warning: str | None = None


def score_pending(
    session: Session, inst: Instrument, model: SentimentModel, now: datetime
) -> ScoringResult:
    """Califica los titulares del ticker sin calificación o calificados con otro modelo."""
    rows = session.scalars(
        select(News).where(
            News.instrument_id == inst.id,
            News.published_at >= now - HORIZON,
            or_(News.sentiment_model.is_(None), News.sentiment_model != model.version),
        )
    ).all()
    if not rows:
        return ScoringResult(0)
    try:
        results = model.classify([n.headline for n in rows])
    except SentimentUnavailable as exc:
        if not isinstance(model, DisabledSentiment):
            log.warning(
                "sentimiento sin calcular", extra={"ticker": inst.symbol, "reason": str(exc)}
            )
        return ScoringResult(0, f"Sentimiento sin calcular: {exc}")
    for row, result in zip(rows, results, strict=True):
        row.sentiment = result.label
        row.sentiment_score = round(result.score, 4)
        row.sentiment_model = model.version
    session.commit()
    return ScoringResult(len(rows))


# --- Lectura -----------------------------------------------------------------------------


def load_aliases(path: Path = ALIASES_FILE) -> dict[str, list[str]]:
    """Otros nombres por ticker de `config/news_aliases.yaml` (se lee en cada consulta)."""
    if not path.exists():
        return {}
    data: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: se esperaba un mapa ticker → [nombres]")
    return {str(k).upper(): [str(v) for v in (names or [])] for k, names in data.items()}


def matcher_for(inst: Instrument, aliases: dict[str, list[str]] | None = None) -> Matcher:
    extra = (aliases if aliases is not None else load_aliases()).get(inst.symbol, [])
    return Matcher(inst.symbol, company_aliases(inst.name, extra))


def load_scored(
    session: Session, inst: Instrument, since: datetime, matcher: Matcher
) -> list[Scored]:
    """Titulares desde `since` con su calificación y si mencionan a la empresa."""
    rows = session.execute(
        select(News.published_at, News.headline, News.sentiment, News.sentiment_score).where(
            News.instrument_id == inst.id, News.published_at >= since
        )
    )
    return [
        Scored(published_at, label, score, matcher.mentions(headline))  # type: ignore[arg-type]
        for published_at, headline, label, score in rows
    ]
