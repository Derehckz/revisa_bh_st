"""Utilidades compartidas por varios tests (XML de boleta mínimo y base SQLite en memoria)."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from db.base import Base


@compiles(JSONB, "sqlite")
def _jsonb_en_sqlite(_type, _compiler, **_kw):
    return "JSON"


def sesiones_sqlite_en_memoria() -> sessionmaker:
    """Fábrica de sesiones sobre una base SQLite en memoria con todas las tablas creadas."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def escribir_xml_boleta(path: Path, *, rut: str, dv: str, receptor: str, total: int, glosa: str, folio: int) -> None:
    """XML de boleta de honorarios con lo justo para que lo lean los pasos 2 a 4."""
    path.write_text(
        f"""<?xml version="1.0" encoding="ISO-8859-1"?>
<Documento>
  <rutEmisor>{rut}</rutEmisor>
  <dvEmisor>{dv}</dvEmisor>
  <rutReceptor>{receptor}</rutReceptor>
  <dvReceptor>6</dvReceptor>
  <totalHonorarios>{total}</totalHonorarios>
  <liquidoHonorarios>{total}</liquidoHonorarios>
  <impuestoHonorarios>0</impuestoHonorarios>
  <numeroBoleta>{folio}</numeroBoleta>
  <Descripcion>
    <numeroLinea>1</numeroLinea>
    <descripcionLinea>{glosa}</descripcionLinea>
  </Descripcion>
</Documento>
""",
        encoding="latin-1",
    )
