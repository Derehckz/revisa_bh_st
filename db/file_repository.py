"""Persistencia de periodos y de los archivos (PDF/XML) de cada mes."""
from __future__ import annotations

import hashlib
import logging
import os
from datetime import UTC, datetime
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from db.models import Archivo, Periodo
from db.period_label import mes_numero, normalizar_mes
from db.session import SessionLocal

_LOG = logging.getLogger(__name__)

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_EXTENSIONES = {".pdf": "PDF", ".xml": "XML"}


def get_or_create_periodo(anio: int, mes_num: int, mes_nombre: str) -> Optional[int]:
    """Id del período; si dos procesos lo crean a la vez, el segundo reintenta y lee el del primero."""
    try:
        for intento in range(2):
            with SessionLocal() as session:
                existing = session.execute(
                    select(Periodo).where(Periodo.anio == anio, Periodo.mes_num == mes_num)
                ).scalar_one_or_none()
                if existing is not None:
                    return existing.id

                row = Periodo(
                    anio=anio,
                    mes_num=mes_num,
                    mes_nombre=mes_nombre,
                    estado="abierto",
                )
                session.add(row)
                try:
                    session.commit()
                except IntegrityError:
                    session.rollback()
                    if intento:
                        raise
                    continue
                session.refresh(row)
                return row.id
        return None
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en get_or_create_periodo")
        return None


def buscar_periodo_id(anio, mes) -> Optional[int]:
    """Id del período sin crearlo; None si no existe o la base no responde."""
    num = mes_numero(mes)
    try:
        anio_int = int(str(anio).strip())
    except (TypeError, ValueError):
        return None
    if num < 1:
        return None
    try:
        with SessionLocal() as session:
            return session.execute(
                select(Periodo.id).where(Periodo.anio == anio_int, Periodo.mes_num == num)
            ).scalar_one_or_none()
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en buscar_periodo_id")
        return None


def periodo_id_para(anio, mes) -> Optional[int]:
    nombre = normalizar_mes(mes)
    if not nombre:
        return None
    try:
        return get_or_create_periodo(int(str(anio).strip()), mes_numero(nombre), nombre)
    except (TypeError, ValueError):
        return None


def raiz_datos() -> str:
    try:
        from settings import get_setting

        return os.path.abspath(get_setting("BH_RAIZ", _REPO_ROOT))
    except Exception:
        return _REPO_ROOT


def ruta_para_bd(ruta: str, raiz: Optional[str] = None) -> str:
    """Ruta relativa a la raíz de datos, con "/" para que sea igual en Windows y macOS."""
    base = os.path.abspath(raiz or raiz_datos())
    absoluta = os.path.abspath(ruta)
    try:
        relativa = os.path.relpath(absoluta, base)
    except ValueError:
        relativa = absoluta
    if relativa.startswith(".."):
        relativa = absoluta
    return relativa.replace("\\", "/")


def hash_y_tamano(ruta: str) -> tuple[Optional[str], Optional[int]]:
    """(sha256, tamaño) del archivo; (None, None) si no se puede leer."""
    try:
        h = hashlib.sha256()
        with open(ruta, "rb") as f:
            for bloque in iter(lambda: f.read(1024 * 1024), b""):
                h.update(bloque)
        return h.hexdigest(), os.path.getsize(ruta)
    except OSError:
        return None, None



def _fecha_modificacion(ruta: str) -> Optional[datetime]:
    try:
        return datetime.fromtimestamp(os.path.getmtime(ruta), tz=UTC)
    except OSError:
        return None


def _mismo_contenido(row: Archivo, ruta: str, fecha_mod: Optional[datetime]) -> bool:
    """El archivo no cambió desde el último hash: mismo tamaño y misma fecha de modificación."""
    if not row.hash_sha256 or row.tamano_bytes is None or fecha_mod is None or row.fecha_modificacion is None:
        return False
    try:
        tamano = os.path.getsize(ruta)
    except OSError:
        return False
    previa = row.fecha_modificacion
    if previa.tzinfo is None:
        previa = previa.replace(tzinfo=UTC)
    return tamano == row.tamano_bytes and abs((previa - fecha_mod).total_seconds()) < 1e-3


def _tipo_archivo(nombre: str) -> str:
    ext = os.path.splitext(nombre)[1].lower()
    return _EXTENSIONES.get(ext, ext.replace(".", "").upper() or "OTRO")


def registrar_archivo_en_sesion(
    session,
    *,
    periodo_id: Optional[int],
    ruta: str,
    nombre_original: Optional[str] = None,
    fecha_origen: Optional[datetime] = None,
    raiz: Optional[str] = None,
    existentes: Optional[dict[str, Archivo]] = None,
) -> Archivo:
    """Crea o actualiza la fila del archivo; nunca deja dos filas para la misma ruta del mes.

    ``existentes`` (ruta relativa -> fila, precargado) evita una consulta por archivo.
    """
    ruta_bd = ruta_para_bd(ruta, raiz)
    if existentes is not None:
        row = existentes.get(ruta_bd)
    else:
        row = session.execute(
            select(Archivo).where(Archivo.periodo_id == periodo_id, Archivo.ruta_relativa == ruta_bd)
        ).scalar_one_or_none()
    if row is None:
        row = Archivo(
            periodo_id=periodo_id,
            tipo_archivo=_tipo_archivo(ruta),
            nombre_original=nombre_original or os.path.basename(ruta),
            ruta_relativa=ruta_bd,
        )
        session.add(row)
        if existentes is not None:
            existentes[ruta_bd] = row
    elif nombre_original:
        row.nombre_original = nombre_original
    fecha_mod = _fecha_modificacion(ruta)
    if not _mismo_contenido(row, ruta, fecha_mod):
        digest, tamano = hash_y_tamano(ruta)
        if digest is not None:
            row.hash_sha256 = digest
            row.tamano_bytes = tamano
            row.fecha_modificacion = fecha_mod
    if fecha_origen is not None:
        row.fecha_origen = fecha_origen
    session.flush()
    return row


def save_archivo_event(
    *,
    periodo_id: Optional[int],
    tipo_archivo: str,
    nombre_original: str,
    ruta_relativa: str,
    tamano_bytes: Optional[int] = None,
    fecha_origen: Optional[datetime] = None,
) -> bool:
    """Registra un archivo guardado por el paso 2 (idempotente por período y ruta)."""
    try:
        with SessionLocal() as session:
            registrar_archivo_en_sesion(
                session,
                periodo_id=periodo_id,
                ruta=ruta_relativa,
                nombre_original=os.path.basename(ruta_relativa) or nombre_original,
                fecha_origen=fecha_origen,
            )
            session.commit()
            return True
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en save_archivo_event")
        return False


def sincronizar_archivos_del_mes(
    periodo_id: Optional[int],
    carpeta_mes: str,
    *,
    raiz: Optional[str] = None,
) -> dict[str, int]:
    """Deja en la base un registro por cada PDF/XML que hay en la carpeta del mes."""
    stats = {"en_carpeta": 0, "nuevos": 0, "sin_archivo_en_disco": 0}
    if periodo_id is None or not os.path.isdir(carpeta_mes):
        return stats
    nombres = sorted(
        n
        for n in os.listdir(carpeta_mes)
        if os.path.splitext(n)[1].lower() in _EXTENSIONES
        and os.path.isfile(os.path.join(carpeta_mes, n))
    )
    stats["en_carpeta"] = len(nombres)
    try:
        with SessionLocal() as session:
            existentes = {
                a.ruta_relativa: a
                for a in session.execute(select(Archivo).where(Archivo.periodo_id == periodo_id)).scalars()
            }
            antes = len(existentes)
            rutas_bd: set[str] = set()
            for nombre in nombres:
                row = registrar_archivo_en_sesion(
                    session,
                    periodo_id=periodo_id,
                    ruta=os.path.join(carpeta_mes, nombre),
                    raiz=raiz,
                    existentes=existentes,
                )
                rutas_bd.add(row.ruta_relativa)
            session.commit()
            stats["nuevos"] = len(existentes) - antes
            prefijo = ruta_para_bd(carpeta_mes, raiz).rstrip("/") + "/"
            stats["sin_archivo_en_disco"] = sum(
                1 for ruta in existentes if ruta.startswith(prefijo) and ruta not in rutas_bd
            )
    except SQLAlchemyError:
        _LOG.exception("No se pudieron sincronizar los archivos del período %s", periodo_id)
    return stats


def ligar_archivos_a_boleta(
    session,
    *,
    periodo_id: Optional[int],
    boleta_id: int,
    archivo_xml: Optional[str],
    archivos_del_periodo: Optional[list[Archivo]] = None,
) -> Optional[int]:
    """Asocia el XML usado y su PDF (mismo nombre) a la boleta. Devuelve el id del XML.

    ``archivos_del_periodo`` (precargados) evita una consulta por boleta al proyectar en lote.
    """
    if periodo_id is None:
        return None
    nombre_xml = os.path.basename(str(archivo_xml or "").strip())
    if nombre_xml.lower() in ("", "nan", "none"):
        nombre_xml = ""
    raiz_nombre = os.path.splitext(nombre_xml)[0] if nombre_xml else ""
    nombres = {f"{raiz_nombre}.xml".lower(), f"{raiz_nombre}.pdf".lower()} if raiz_nombre else set()

    xml_id: Optional[int] = None
    condiciones = [Archivo.boleta_id == boleta_id]
    if nombres:
        condiciones.append(func.lower(Archivo.nombre_original).in_(nombres))
    if archivos_del_periodo is not None:
        candidatos = [
            a
            for a in archivos_del_periodo
            if a.boleta_id == boleta_id or (nombres and a.nombre_original.lower() in nombres)
        ]
    else:
        candidatos = session.execute(
            select(Archivo).where(Archivo.periodo_id == periodo_id, or_(*condiciones))
        ).scalars()
    for archivo in candidatos:
        if archivo.nombre_original.lower() in nombres:
            archivo.boleta_id = boleta_id
            if archivo.tipo_archivo == "XML":
                xml_id = archivo.id
        elif archivo.boleta_id == boleta_id:
            archivo.boleta_id = None
    return xml_id
