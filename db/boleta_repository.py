"""Persistencia mínima para estado de recepción de boletas."""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from db import file_repository, institucion_repository, xml_repository
from db.key_builder import build_boleta_key, is_provisionado_glosa
from db.models import Archivo, Boleta, BoletaXmlData, Docente, Institucion
from db.session import SessionLocal
from db.solicitud_row import merge_solicitud_row

_LOG = logging.getLogger(__name__)


def _normalize_boleta_key(key: Optional[str]) -> str:
    raw = (key or "").strip()
    if not raw:
        return ""
    return re.sub(r"\|IDX\|\d+$", "", raw, flags=re.IGNORECASE)


def _to_decimal(value) -> Optional[Decimal]:
    if value is None:
        return None
    texto = str(value).strip()
    if not texto or texto.lower() == "nan":
        return None
    try:
        return Decimal(texto)
    except (InvalidOperation, ValueError):
        return None


def buscar_docente(session, *, emplid: Optional[str], rut_sin_dv: Optional[str]) -> Optional[Docente]:
    if emplid:
        docente = session.execute(select(Docente).where(Docente.rut == emplid)).scalar_one_or_none()
        if docente is not None:
            return docente
    if rut_sin_dv:
        docente = session.execute(select(Docente).where(Docente.rut == rut_sin_dv)).scalar_one_or_none()
        if docente is not None:
            return docente
        return session.execute(
            select(Docente).where(Docente.rut_sin_dv == rut_sin_dv).order_by(Docente.id)
        ).scalars().first()
    return None


def clave_tipo(key: Optional[str]) -> str:
    """Tipo de clave: NB (número), XML, MTO (solo monto) o ''."""
    texto = (key or "").strip()
    for tipo in ("NB", "XML", "MTO"):
        if f"|{tipo}|" in texto:
            return tipo
    return ""


def debe_reemplazar_clave(previa: Optional[str], nueva: Optional[str]) -> bool:
    """Una clave vacía o "débil" (MTO) se reemplaza por una estable (NB/XML)."""
    if not (nueva or "").strip():
        return False
    if not (previa or "").strip():
        return True
    return clave_tipo(previa) == "MTO" and clave_tipo(nueva) in {"NB", "XML"}


def _claves_mto_anteriores(boleta_key: Optional[str]) -> list[str]:
    """Claves MTO anteriores, sin el discriminador |P|0/1 de provisionado."""
    if "|P|" not in (boleta_key or ""):
        return []
    base, _resto = (boleta_key or "").rsplit("|P|", 1)
    return [base] if base else []


def _numero_en_clave(key: Optional[str]) -> str:
    match = re.search(r"\|NB\|([^|]+)", key or "")
    return match.group(1).strip() if match else ""


def _archivo_de_boleta(boleta: Boleta) -> str:
    snapshot = boleta.solicitud_row if isinstance(boleta.solicitud_row, dict) else {}
    for campo in ("archivo_xml", "Archivo_XML_Usado"):
        valor = str(snapshot.get(campo) or "").strip()
        if valor and valor.lower() != "nan":
            return valor
    return ""


def _compatible(candidata: Boleta, *, rut_razon: Optional[str], provisionado: Optional[bool], boleta_key: Optional[str]) -> bool:
    """Misma razón social, mismo tipo (normal/PROVISIONADO) y sin números de boleta distintos."""
    previa = str(getattr(candidata, "rut_razon", None) or "").strip()
    if rut_razon and previa and previa != rut_razon:
        return False
    if provisionado is not None and is_provisionado_glosa(getattr(candidata, "glosa", None)) != provisionado:
        return False
    nuevo, anterior = _numero_en_clave(boleta_key), _numero_en_clave(getattr(candidata, "boleta_key", None))
    return not (nuevo and anterior and nuevo != anterior)


def elegir_boleta(
    candidatas: list,
    *,
    boleta_key: Optional[str] = None,
    rut_razon: Optional[str] = None,
    monto: Optional[Decimal] = None,
    glosa: Optional[str] = None,
    para_xml: bool = False,
    numero_boleta: Optional[str] = None,
    archivo_xml: Optional[str] = None,
    numero_xml_de: Optional[Callable[[Boleta], Optional[str]]] = None,
):
    """Elige, entre las boletas del mismo docente en el período, la que corresponde a una fila.

    Un docente puede tener varias boletas el mismo mes (IP y CFT, maestro y PROVISIONADO,
    varias del mismo monto). Nunca se adivina: si la evidencia no alcanza devuelve None.

    - ``glosa``: si se informa, solo se reutiliza una boleta del mismo tipo (normal/PROVISIONADO).
    - ``para_xml``: el XML ya se asoció a este docente en el paso 3; con una sola boleta se usa
      esa, y entre varias desempatan el número del XML ya guardado (``numero_xml_de``), el
      archivo y, a igual monto, la primera que aún no tiene XML.
    """
    if not candidatas:
        return None
    clave = _normalize_boleta_key(boleta_key)
    if clave:
        for candidata in candidatas:
            if _normalize_boleta_key(getattr(candidata, "boleta_key", None)) == clave:
                return candidata

    if para_xml:
        if len(candidatas) == 1:
            return candidatas[0]
        numeros = {c.id: (numero_xml_de(c) if numero_xml_de else None) for c in candidatas}
        numero = str(numero_boleta or "").strip()
        if numero:
            for candidata in candidatas:
                if numeros[candidata.id] == numero:
                    return candidata
        archivo = str(archivo_xml or "").strip()
        if archivo:
            por_archivo = [c for c in candidatas if _archivo_de_boleta(c) == archivo]
            if len(por_archivo) == 1:
                return por_archivo[0]
            if por_archivo:
                candidatas = por_archivo

    provisionado = None if glosa is None else is_provisionado_glosa(glosa)
    compatibles = [
        c
        for c in candidatas
        if _compatible(c, rut_razon=rut_razon, provisionado=provisionado, boleta_key=boleta_key)
    ]

    if monto is not None:
        iguales = [c for c in compatibles if c.monto_bruto == monto]
        if len(iguales) == 1:
            return iguales[0]
        if iguales and not para_xml:
            mto = [c for c in iguales if clave_tipo(getattr(c, "boleta_key", None)) == "MTO"]
            return mto[0] if len(mto) == 1 else None
        if iguales:
            candidatas = iguales
        elif not para_xml:
            sin_monto = [c for c in compatibles if c.monto_bruto is None]
            return sin_monto[0] if len(compatibles) == 1 and sin_monto else None
    elif not para_xml:
        return compatibles[0] if len(compatibles) == 1 else None

    for candidata in candidatas:
        if numeros[candidata.id] is None:
            return candidata
    return None


class _IndiceSesion:
    """Busca boletas y docentes consultando la base (una fila suelta)."""

    def __init__(self, session, periodo_id: Optional[int]):
        self.session = session
        self.periodo_id = periodo_id

    def por_clave(self, clave: str) -> Optional[Boleta]:
        return self.session.execute(
            select(Boleta).where(Boleta.periodo_id == self.periodo_id, Boleta.boleta_key == clave)
        ).scalar_one_or_none()

    def del_docente(self, identificador: str) -> list[Boleta]:
        return list(
            self.session.execute(
                select(Boleta)
                .where(Boleta.periodo_id == self.periodo_id, Boleta.emplid == identificador)
                .order_by(Boleta.id)
            ).scalars()
        )

    def numero_xml(self, boleta: Boleta) -> Optional[str]:
        xml = self.xml_de(boleta.id)
        return None if xml is None else str(xml.numero_boleta or "").strip()

    def xml_de(self, boleta_id: int) -> Optional[BoletaXmlData]:
        return self.session.execute(
            select(BoletaXmlData).where(BoletaXmlData.boleta_id == boleta_id)
        ).scalar_one_or_none()

    def docente(self, emplid: Optional[str], rut_sin_dv: Optional[str]) -> Optional[Docente]:
        return buscar_docente(self.session, emplid=emplid, rut_sin_dv=rut_sin_dv)

    def agregar(self, boleta: Boleta) -> None:
        pass

    # Precargas que usa el lote; en una fila suelta cada helper consulta por su cuenta.
    archivos: Optional[list] = None
    instituciones: Optional[dict] = None
    xml_por_boleta: Optional[dict] = None


class _IndiceLote(_IndiceSesion):
    """Datos del período precargados: una consulta por tabla en vez de varias por fila."""

    def __init__(self, session, periodo_id: Optional[int], ruts: set[str]):
        super().__init__(session, periodo_id)
        self.boletas: list[Boleta] = list(
            session.execute(
                select(Boleta).where(Boleta.periodo_id == periodo_id).order_by(Boleta.id)
            ).scalars()
        )
        self.xml_por_boleta: dict[int, Optional[BoletaXmlData]] = {
            x.boleta_id: x
            for x in session.execute(
                select(BoletaXmlData)
                .join(Boleta, Boleta.id == BoletaXmlData.boleta_id)
                .where(Boleta.periodo_id == periodo_id)
            ).scalars()
        }
        self.archivos = list(session.execute(select(Archivo).where(Archivo.periodo_id == periodo_id)).scalars())
        self.instituciones = {i.codigo_location: i for i in session.execute(select(Institucion)).scalars()}
        self._por_rut: dict[str, Docente] = {}
        self._por_rut_sin_dv: dict[str, Docente] = {}
        if ruts:
            docentes = session.execute(
                select(Docente)
                .where(or_(Docente.rut.in_(ruts), Docente.rut_sin_dv.in_(ruts)))
                .order_by(Docente.id)
            ).scalars()
            for d in docentes:
                self._por_rut.setdefault(d.rut, d)
                if d.rut_sin_dv:
                    self._por_rut_sin_dv.setdefault(d.rut_sin_dv, d)

    def por_clave(self, clave: str) -> Optional[Boleta]:
        return next((b for b in self.boletas if b.boleta_key == clave), None)

    def del_docente(self, identificador: str) -> list[Boleta]:
        return [b for b in self.boletas if b.emplid == identificador]

    def xml_de(self, boleta_id: int) -> Optional[BoletaXmlData]:
        return self.xml_por_boleta.get(boleta_id)

    def docente(self, emplid: Optional[str], rut_sin_dv: Optional[str]) -> Optional[Docente]:
        for rut in (emplid, rut_sin_dv):
            if rut and rut in self._por_rut:
                return self._por_rut[rut]
        return self._por_rut_sin_dv.get(rut_sin_dv) if rut_sin_dv else None

    def agregar(self, boleta: Boleta) -> None:
        if boleta not in self.boletas:
            self.boletas.append(boleta)


def _buscar_en_indice(
    indice: _IndiceSesion,
    *,
    boleta_key: Optional[str],
    emplid: Optional[str],
    rut_sin_dv: Optional[str],
    rut_razon: Optional[str] = None,
    monto: Optional[Decimal] = None,
    glosa: Optional[str] = None,
    para_xml: bool = False,
    numero_boleta: Optional[str] = None,
    archivo_xml: Optional[str] = None,
) -> Optional[Boleta]:
    if indice.periodo_id is None:
        return None
    if boleta_key:
        row = indice.por_clave(boleta_key)
        if row is not None:
            return row
    provisionado = None if glosa is None else is_provisionado_glosa(glosa)
    for clave in _claves_mto_anteriores(boleta_key):
        row = indice.por_clave(clave)
        if row is not None and (provisionado is None or is_provisionado_glosa(row.glosa) == provisionado):
            return row
    for identificador in dict.fromkeys(i for i in (emplid, rut_sin_dv) if i):
        elegida = elegir_boleta(
            indice.del_docente(identificador),
            boleta_key=boleta_key,
            rut_razon=rut_razon,
            monto=monto,
            glosa=glosa,
            para_xml=para_xml,
            numero_boleta=numero_boleta,
            archivo_xml=archivo_xml,
            numero_xml_de=indice.numero_xml,
        )
        if elegida is not None:
            return elegida
    return None


def buscar_boleta(session, *, periodo_id: Optional[int], **criterios) -> Optional[Boleta]:
    """Único algoritmo para encontrar la boleta existente de una fila (proyección, importación y XML)."""
    return _buscar_en_indice(_IndiceSesion(session, periodo_id), **criterios)


def _aplicar_recepcion(
    session,
    indice: _IndiceSesion,
    *,
    periodo_id: Optional[int],
    boleta_key: Optional[str],
    emplid: Optional[str],
    rut_sin_dv: Optional[str],
    rut_razon: Optional[str],
    estado_recepcion: Optional[str],
    observaciones_recepcion: Optional[str],
    glosa: Optional[str],
    monto_bruto,
    archivo_xml: Optional[str],
    recepcion_status: Optional[str] = None,
    xml_status: Optional[str] = None,
    mail_recepcion_status: Optional[str] = None,
    glosa_match_mode: Optional[str] = None,
    effective_status_reason: Optional[str] = None,
    solicitud_row: Optional[dict] = None,
    empl_rcd: Optional[str] = None,
) -> Boleta:
    monto_decimal = _to_decimal(monto_bruto)
    row = _buscar_en_indice(
        indice,
        boleta_key=boleta_key,
        emplid=emplid,
        rut_sin_dv=rut_sin_dv,
        rut_razon=rut_razon,
        monto=monto_decimal,
        glosa=glosa or "",
    )
    docente = indice.docente(emplid, rut_sin_dv)
    if row is None:
        row = Boleta(
            periodo_id=periodo_id,
            boleta_key=boleta_key,
            emplid=emplid or rut_sin_dv,
            docente_id=docente.id if docente else None,
        )
        session.add(row)
    elif debe_reemplazar_clave(row.boleta_key, boleta_key):
        row.boleta_key = boleta_key
    if row.docente_id is None and docente is not None:
        row.docente_id = docente.id

    row.estado_recepcion = estado_recepcion
    row.observaciones_recepcion = observaciones_recepcion
    row.recepcion_status = recepcion_status
    row.xml_status = xml_status
    row.mail_recepcion_status = mail_recepcion_status
    row.glosa_match_mode = glosa_match_mode
    row.effective_status_reason = effective_status_reason
    row.glosa = glosa
    row.rut_razon = rut_razon
    row.monto_bruto = monto_decimal
    row.descripcion = archivo_xml
    if empl_rcd is not None:
        row.empl_rcd = str(empl_rcd).strip() or None
    if solicitud_row is not None:
        row.solicitud_row = merge_solicitud_row(row.solicitud_row, solicitud_row)
    institucion_id = institucion_repository.asegurar_institucion(
        session, row.solicitud_row, cache=indice.instituciones
    )
    if institucion_id is not None:
        row.institucion_id = institucion_id
    row.updated_at = datetime.now(UTC)
    session.flush()
    indice.agregar(row)
    xml_archivo_id = file_repository.ligar_archivos_a_boleta(
        session,
        periodo_id=periodo_id,
        boleta_id=row.id,
        archivo_xml=archivo_xml,
        archivos_del_periodo=indice.archivos,
    )
    if solicitud_row is not None:
        xml_repository.sincronizar_xml_desde_fila(
            session, row, solicitud_row, cache=indice.xml_por_boleta, archivos=indice.archivos
        )
    if xml_archivo_id is not None:
        xml_data = indice.xml_de(row.id)
        if xml_data is not None:
            xml_data.archivo_id = xml_archivo_id
    return row


def proyectar_recepciones(periodo_id: Optional[int], registros: list[dict]) -> dict:
    """Guarda muchas filas en una sesión y una transacción, con un savepoint por fila.

    Devuelve ``{"projected", "failed", "ids"}``; ``ids`` trae el id de cada fila guardada
    (None si esa fila falló), en el mismo orden de ``registros``.
    """
    resultado: dict = {"projected": 0, "failed": 0, "ids": []}
    if not registros:
        return resultado
    ruts = {str(r.get(c) or "").strip() for r in registros for c in ("emplid", "rut_sin_dv")} - {""}
    try:
        with SessionLocal() as session:
            indice = _IndiceLote(session, periodo_id, ruts)
            for registro in registros:
                try:
                    with session.begin_nested():
                        row = _aplicar_recepcion(session, indice, **registro)
                    resultado["ids"].append(row.id)
                    resultado["projected"] += 1
                except SQLAlchemyError:
                    _LOG.exception(
                        "No se pudo guardar la boleta %s del período %s",
                        registro.get("boleta_key"),
                        periodo_id,
                    )
                    resultado["ids"].append(None)
                    resultado["failed"] += 1
                    indice = _IndiceLote(session, periodo_id, ruts)
            session.commit()
    except SQLAlchemyError:
        _LOG.exception("No se pudo proyectar el período %s", periodo_id)
        return {"projected": 0, "failed": len(registros), "ids": [None] * len(registros)}
    return resultado


def _desalineada(indice: _IndiceSesion, row: Boleta, registro: dict) -> bool:
    """True si proyectar la fila cambiaría la boleta (lo que ``_aplicar_recepcion`` escribiría)."""
    if debe_reemplazar_clave(row.boleta_key, registro.get("boleta_key")):
        return True
    esperados = {
        "estado_recepcion": registro.get("estado_recepcion"),
        "observaciones_recepcion": registro.get("observaciones_recepcion"),
        "recepcion_status": registro.get("recepcion_status"),
        "xml_status": registro.get("xml_status"),
        "mail_recepcion_status": registro.get("mail_recepcion_status"),
        "glosa_match_mode": registro.get("glosa_match_mode"),
        "effective_status_reason": registro.get("effective_status_reason"),
        "glosa": registro.get("glosa"),
        "rut_razon": registro.get("rut_razon"),
        "descripcion": registro.get("archivo_xml"),
    }
    if any(getattr(row, campo) != valor for campo, valor in esperados.items()):
        return True
    if row.monto_bruto != _to_decimal(registro.get("monto_bruto")):
        return True
    empl_rcd = registro.get("empl_rcd")
    if empl_rcd is not None and row.empl_rcd != (str(empl_rcd).strip() or None):
        return True
    if row.docente_id is None and indice.docente(registro.get("emplid"), registro.get("rut_sin_dv")) is not None:
        return True
    fila = registro.get("solicitud_row")
    if fila is not None:
        if merge_solicitud_row(row.solicitud_row, fila) != row.solicitud_row:
            return True
        if row.institucion_id is None and institucion_repository.codigo_location(fila.get("LOCATION")):
            return True
        if xml_repository.xml_desalineado(indice.xml_de(row.id), fila):
            return True
    return False


def revisar_recepciones(periodo_id: Optional[int], registros: list[dict]) -> dict:
    """Sin escribir: a qué boleta corresponde cada fila y cuántas filas no calzan con la base.

    Devuelve ``{"ids", "desvios"}``; una fila sin boleta o con datos distintos cuenta como desvío.
    """
    resultado: dict = {"ids": [], "desvios": 0}
    if not registros:
        return resultado
    ruts = {str(r.get(c) or "").strip() for r in registros for c in ("emplid", "rut_sin_dv")} - {""}
    try:
        with SessionLocal() as session:
            indice = _IndiceLote(session, periodo_id, ruts)
            for registro in registros:
                row = _buscar_en_indice(
                    indice,
                    boleta_key=registro.get("boleta_key"),
                    emplid=registro.get("emplid"),
                    rut_sin_dv=registro.get("rut_sin_dv"),
                    rut_razon=registro.get("rut_razon"),
                    monto=_to_decimal(registro.get("monto_bruto")),
                    glosa=registro.get("glosa") or "",
                )
                if row is None:
                    resultado["desvios"] += 1
                    continue
                resultado["ids"].append(row.id)
                if _desalineada(indice, row, registro):
                    resultado["desvios"] += 1
            session.rollback()
    except SQLAlchemyError:
        _LOG.exception("No se pudo revisar el período %s", periodo_id)
        return {"ids": [], "desvios": len(registros)}
    return resultado


def upsert_boleta_recepcion(**campos) -> Optional[int]:
    """Guarda una fila de la Solicitud y devuelve el id de la boleta (None si la base falla)."""
    resultado = proyectar_recepciones(campos.get("periodo_id"), [campos])
    return resultado["ids"][0] if resultado["ids"] else None


def buscar_boleta_de_fila(periodo_id: Optional[int], fila: Optional[dict]) -> tuple[Optional[int], Optional[int]]:
    """(boleta_id, docente_id) de una fila de la Solicitud, sin crear nada."""
    if periodo_id is None or not isinstance(fila, dict):
        return None, None

    def _campo(nombre: str) -> Optional[str]:
        valor = fila.get(nombre)
        texto = str(valor if valor is not None else "").strip()
        return texto if texto and texto.lower() not in ("nan", "none") else None

    try:
        with SessionLocal() as session:
            row = buscar_boleta(
                session,
                periodo_id=periodo_id,
                boleta_key=build_boleta_key(fila),
                emplid=_campo("EMPLID"),
                rut_sin_dv=_campo("RUT_SIN_DV"),
                rut_razon=_campo("RUT RAZON"),
                monto=_to_decimal(fila.get("CUS_TOT_HON")),
                glosa=_campo("GLOSA") or "",
            )
            if row is not None:
                return row.id, row.docente_id
            docente = buscar_docente(session, emplid=_campo("EMPLID"), rut_sin_dv=_campo("RUT_SIN_DV"))
            if docente is not None:
                return None, docente.id
    except SQLAlchemyError:
        _LOG.exception("No se pudo buscar la boleta de la fila en el período %s", periodo_id)
    return None, None
