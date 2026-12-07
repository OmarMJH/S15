"""Modelo de sentimiento (3.4): descarga verificada, etiquetas y titulares pendientes."""

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx2
import numpy as np
import pytest
from sqlalchemy.orm import Session

from app.db.models import Instrument, News
from app.services.sentiment import (
    MODEL,
    DisabledSentiment,
    ModelSpec,
    OnnxSentiment,
    SentimentUnavailable,
    classifications,
    load_aliases,
    matcher_for,
    score_pending,
    softmax,
)
from tests.api.conftest import FakeSentiment

NOW = datetime(2025, 3, 3, 22, tzinfo=UTC)


def test_etiqueta_y_puntaje_de_cada_titular() -> None:
    probs = softmax(np.array([[0.0, 0.0, 2.0], [3.0, 1.0, 0.0], [0.0, 5.0, 0.0]]))

    assert probs.sum(axis=1) == pytest.approx([1, 1, 1])
    result = classifications(probs, MODEL.labels)
    assert [r.label for r in result] == ["positiva", "negativa", "neutral"]
    e2 = np.exp(2)
    assert result[0].score == pytest.approx((e2 - 1) / (e2 + 2))  # P(pos) − P(neg)
    assert result[1].score < 0
    assert result[2].score == pytest.approx(0)
    assert result[0].probabilities["positiva"] == pytest.approx(e2 / (e2 + 2))


def _spec(files: dict[str, bytes]) -> ModelSpec:
    return ModelSpec(
        name="prueba",
        repo="org/modelo",
        revision="abc123",
        files={name: hashlib.sha256(body).hexdigest() for name, body in files.items()},
        labels=MODEL.labels,
    )


def _client(files: dict[str, bytes], requests: list[str]) -> httpx2.Client:
    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request.url.path)
        name = request.url.path.split("/resolve/abc123/")[1]
        return httpx2.Response(200, content=files[name]) if name in files else httpx2.Response(404)

    return httpx2.Client(transport=httpx2.MockTransport(handler))


def test_descarga_una_vez_de_la_revision_fija(tmp_path: Path) -> None:
    files = {"tokenizer.json": b"{}", "onnx/model_quantized.onnx": b"pesos"}
    requests: list[str] = []
    model = OnnxSentiment(tmp_path, spec=_spec(files))

    folder = model.ensure_files(_client(files, requests))
    model.ensure_files(_client(files, requests))  # ya están: no se vuelve a pedir

    assert folder == tmp_path / "org--modelo" / "abc123"
    assert (folder / "onnx/model_quantized.onnx").read_bytes() == b"pesos"
    assert sorted(requests) == [
        "/org/modelo/resolve/abc123/onnx/model_quantized.onnx",
        "/org/modelo/resolve/abc123/tokenizer.json",
    ]
    assert list(folder.rglob("*.part")) == []


def test_archivo_alterado_no_se_usa(tmp_path: Path) -> None:
    model = OnnxSentiment(tmp_path, spec=_spec({"tokenizer.json": b"original"}))

    with pytest.raises(SentimentUnavailable, match="no coincide con su SHA-256"):
        model.ensure_files(_client({"tokenizer.json": b"alterado"}, []))

    assert list(tmp_path.rglob("tokenizer.json*")) == []


def test_sin_descarga_lo_dice(tmp_path: Path) -> None:
    model = OnnxSentiment(tmp_path, spec=_spec({"tokenizer.json": b"{}"}))

    with pytest.raises(SentimentUnavailable, match=r"no se pudo descargar .*HTTPStatusError"):
        model.ensure_files(_client({}, []))


def test_desactivado() -> None:
    with pytest.raises(SentimentUnavailable, match="NEWS_SENTIMENT=false"):
        DisabledSentiment().classify(["Nvidia sube"])


def test_nombres_extra_del_yaml(tmp_path: Path) -> None:
    path = tmp_path / "aliases.yaml"
    path.write_text("goog: [Google]\nmeta:\n", encoding="utf-8")

    assert load_aliases(path) == {"GOOG": ["Google"], "META": []}
    assert load_aliases(tmp_path / "no-existe.yaml") == {}
    inst = Instrument(symbol="GOOG", type="stock", name="Alphabet Inc.", currency="USD")
    assert matcher_for(inst, load_aliases(path)).names == ["GOOG", "ALPHABET", "GOOGLE"]
    # El archivo del repositorio trae las marcas que no salen del nombre legal.
    assert load_aliases()["GOOG"] == ["Google"]


# --- Titulares pendientes ----------------------------------------------------------------


def _news(session: Session, inst: Instrument, headline: str, days_ago: int) -> News:
    row = News(
        instrument_id=inst.id,
        url=f"https://n/{headline}",
        published_at=NOW - timedelta(days=days_ago),
        headline=headline,
        source="finnhub",
    )
    session.add(row)
    return row


@pytest.mark.db
def test_califica_solo_lo_pendiente(db_session: Session) -> None:
    inst = Instrument(symbol="DEMO", type="stock", name="Demo Corp", currency="USD")
    db_session.add(inst)
    db_session.flush()
    up = _news(db_session, inst, "Demo sube 5 %", 1)
    down = _news(db_session, inst, "Demo cae tras su reporte", 2)
    old = _news(db_session, inst, "Demo sube hace mucho", 95)  # fuera de los 90 días
    db_session.flush()
    model = FakeSentiment()

    result = score_pending(db_session, inst, model, NOW)

    assert (result.scored, result.warning) == (2, None)
    assert (up.sentiment, up.sentiment_score, up.sentiment_model) == ("positiva", 0.8, "prueba@1")
    assert (down.sentiment, down.sentiment_score) == ("negativa", -0.7)
    assert old.sentiment is None
    assert score_pending(db_session, inst, model, NOW).scored == 0  # ya calificadas
    assert len(model.calls) == 1

    # Otro modelo: se vuelve a calificar todo.
    model.version = "prueba@2"  # type: ignore[misc]
    assert score_pending(db_session, inst, model, NOW).scored == 2
    assert up.sentiment_model == "prueba@2"


@pytest.mark.db
def test_sin_modelo_quedan_pendientes_con_el_motivo(db_session: Session) -> None:
    inst = Instrument(symbol="DEMO", type="stock", name="Demo Corp", currency="USD")
    db_session.add(inst)
    db_session.flush()
    row = _news(db_session, inst, "Demo sube", 1)
    db_session.flush()
    model = FakeSentiment()
    model.unavailable = "no se pudo descargar el modelo de sentimiento (ConnectError)"

    result = score_pending(db_session, inst, model, NOW)

    assert result.scored == 0
    assert result.warning == (
        "Sentimiento sin calcular: no se pudo descargar el modelo de sentimiento (ConnectError)"
    )
    assert row.sentiment is None


# --- Modelo real (solo si ya está descargado; en CI no se descarga) -----------------------

REAL = OnnxSentiment(Path.home() / ".cache" / "s15" / "models")
HAS_MODEL = all(
    (REAL.folder / name).exists()
    and hashlib.sha256((REAL.folder / name).read_bytes()).hexdigest() == digest
    for name, digest in MODEL.files.items()
)


@pytest.mark.skipif(not HAS_MODEL, reason="modelo de sentimiento sin descargar")
def test_modelo_real_con_titulares_claros() -> None:
    result = REAL.classify(
        [
            "Nvidia shares surge after record quarterly revenue",
            "Intel shares tumble after weak guidance",
            "Apple to hold annual shareholder meeting on March 1",
            "Boeing cuts 10% of workforce as losses widen",
            "Microsoft raises dividend by 10%",
        ]
    )

    assert [r.label for r in result] == [
        "positiva",
        "negativa",
        "neutral",
        "negativa",
        "positiva",
    ]
    assert result[0].score > 0.9
    assert result[1].score < -0.9
    # La calificación de un titular no depende de los que se califican con él.
    alone = REAL.classify(["Boeing cuts 10% of workforce as losses widen"])[0]
    assert alone.score == pytest.approx(result[3].score)
