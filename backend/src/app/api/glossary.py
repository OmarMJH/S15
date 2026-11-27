"""Glosario: qué mide cada dato de la ficha y cómo se calcula (vista /glosario).

El texto vive en `glossary.yaml`. Las partidas de los estados financieros agregan sus tags
XBRL desde `normalization/concepts.yaml`, así que el glosario muestra el mapa vigente.
"""

from functools import lru_cache
from pathlib import Path

import yaml
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas import GlossaryEntryOut, GlossaryOut, GlossarySectionOut
from app.normalization.xbrl import load_concepts

GLOSSARY_FILE = Path(__file__).with_name("glossary.yaml")

router = APIRouter(tags=["glosario"])


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    term: str
    aliases: list[str] = []
    summary: str
    formula: str | None = None
    details: str | None = None
    reading: str | None = None
    na: list[str] = []
    keys: list[str] = []
    concept: str | None = None


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    label: str
    intro: str | None = None
    where: list[str]
    entries: list[_Entry] = Field(min_length=1)


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sections: list[_Section]


@lru_cache
def load_glossary(path: Path = GLOSSARY_FILE) -> GlossaryOut:
    """Lee y valida el glosario: ids y claves únicos, conceptos que existan en el mapa."""
    data = _File.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    concepts = load_concepts()
    ids: set[str] = set()
    keys: dict[str, str] = {}
    sections: list[GlossarySectionOut] = []
    for section in data.sections:
        entries: list[GlossaryEntryOut] = []
        for entry in section.entries:
            if entry.id in ids:
                raise ValueError(f"{path.name}: id repetido {entry.id!r}")
            ids.add(entry.id)
            for key in entry.keys:
                if key in keys:
                    raise ValueError(
                        f"{path.name}: la clave {key!r} está en {keys[key]!r} y en {entry.id!r}"
                    )
                keys[key] = entry.id
            spec = None
            if entry.concept is not None:
                spec = concepts.get(entry.concept)
                if spec is None:
                    raise ValueError(f"{path.name}: concepto desconocido {entry.concept!r}")
            entries.append(
                GlossaryEntryOut(
                    **entry.model_dump(exclude={"concept"}),
                    xbrl_tags=list(spec.tags) if spec else [],
                    xbrl_sum_of=list(spec.sum_of) if spec else [],
                )
            )
        sections.append(
            GlossarySectionOut(
                key=section.key,
                label=section.label,
                intro=section.intro,
                where=section.where,
                entries=entries,
            )
        )
    return GlossaryOut(sections=sections)


@router.get("/glossary", response_model=GlossaryOut, summary="Glosario de métricas")
def glossary() -> GlossaryOut:
    return load_glossary()
