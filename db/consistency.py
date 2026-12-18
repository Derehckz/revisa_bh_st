"""Revisa que la base calce con el Excel del mes y avisa lo que no calza.

Se ejecuta al terminar cada paso (web o job). Las etapas ya proyectan su Excel, así que
aquí solo se verifica; si alguna fila no calza con la base, se reproyecta el mes y se
vuelve a revisar. Los archivos de la carpeta se registran siempre (el hash solo se
recalcula si cambian tamaño o fecha de modificación).
"""
from __future__ import annotations

import logging
import os
from collections import Counter
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from db import file_repository
from db.models import Archivo, Boleta, BoletaXmlData, EnvioEmail, PipelineRun
from db.period_label import etiqueta_periodo, mes_numero, normalizar_mes
from db.session import SessionLocal
from domain.cells import texto_celda as _texto

_LOG = logging.getLogger(__name__)


def _filas_excel(ruta: str) -> list[dict[str, Any]]:
    import pandas as pd

    df = pd.read_excel(ruta, sheet_name=0, engine="openpyxl")
    return [r.to_dict() for _, r in df.iterrows()]


def _proyectar_pagos(solicitud: str, year, mes: str) -> dict[str, int] | None:
    import pandas as pd

    try:
        xl = pd.ExcelFile(solicitud, engine="openpyxl")
        if "Pagos" not in xl.sheet_names:
            return None
        df = pd.read_excel(xl, sheet_name="Pagos")
        from db.payment_repository import project_pagos_dataframe

        return project_pagos_dataframe(year=year, month=mes, df=df)
    except Exception as exc:
        _LOG.warning("No se pudo proyectar la hoja Pagos de %s %s: %s", mes, year, exc)
        return None


def reparar_y_revisar(year, month, *, raiz: str | None = None) -> dict[str, Any]:
    mes = normalizar_mes(month)
    reporte: dict[str, Any] = {"avisos": [], "reparado": {}}
    if not mes:
        return reporte
    base = raiz or file_repository.raiz_datos()
    carpeta = os.path.join(base, str(year), mes)
    solicitud = os.path.join(carpeta, "Solicitud.xlsx")
    if not os.path.isdir(carpeta):
        return reporte

    periodo_id = file_repository.periodo_id_para(year, mes)
    if periodo_id is None:
        reporte["avisos"].append("La base de datos no responde; no se pudo revisar el período.")
        return reporte

    reporte["reparado"]["archivos"] = file_repository.sincronizar_archivos_del_mes(
        periodo_id, carpeta, raiz=base
    )

    filas: list[dict[str, Any]] = []
    ids: list[int] = []
    if os.path.isfile(solicitud):
        from db import period_projector

        try:
            filas = _filas_excel(solicitud)
            revision = period_projector.revisar_filas(year=int(year), month_name=mes, rows=filas)
            if revision["desvios"]:
                reporte["reparado"]["boletas"] = period_projector.project_solicitud_rows(
                    year=int(year),
                    month_num=mes_numero(mes),
                    month_name=mes,
                    rows=filas,
                    ids_out=ids,
                )
            else:
                ids = list(revision["ids"])
        except Exception as exc:
            reporte["avisos"].append(f"No se pudo leer la Solicitud para alinear la base: {exc}")
            filas = []

        pagos = _proyectar_pagos(solicitud, year, mes)
        if pagos is not None:
            reporte["reparado"]["pagos"] = pagos
            if pagos.get("sin_boleta"):
                reporte["avisos"].append(
                    f"{pagos['sin_boleta']} fila(s) de la hoja Pagos no calzan con ninguna boleta del mes."
                )

    try:
        reporte["avisos"].extend(_revisar(periodo_id, year, mes, filas, ids))
    except SQLAlchemyError as exc:
        _LOG.exception("Error de base de datos en reparar_y_revisar")
        reporte["avisos"].append(f"No se pudo revisar la base: {exc.__class__.__name__}")
    for aviso in reporte["avisos"]:
        _LOG.warning("Consistencia %s %s: %s", mes, year, aviso)
    return reporte


def _revisar(periodo_id: int, year, mes: str, filas: list[dict], ids: list[int]) -> list[str]:
    avisos: list[str] = []
    with SessionLocal() as session:
        boletas = list(session.execute(select(Boleta).where(Boleta.periodo_id == periodo_id)).scalars())

        if filas:
            if len(ids) < len(filas):
                avisos.append(
                    f"{len(filas) - len(ids)} fila(s) de la Solicitud no se pudieron guardar en la base."
                )
            repetidas = sum(n - 1 for n in Counter(ids).values() if n > 1)
            if repetidas:
                avisos.append(
                    f"{repetidas} fila(s) de la Solicitud quedaron sobre la misma boleta de la base "
                    "(mismo docente, monto y razón social sin número de boleta)."
                )
            sobrantes = [b for b in boletas if b.id not in set(ids)]
            if sobrantes:
                avisos.append(
                    f"La base tiene {len(sobrantes)} boleta(s) que ya no están en la Solicitud."
                )

            con_xml_excel = sum(1 for f in filas if _texto(f.get("numeroBoleta_XML")))
            con_xml_bd = session.execute(
                select(func.count())
                .select_from(BoletaXmlData)
                .join(Boleta, Boleta.id == BoletaXmlData.boleta_id)
                .where(Boleta.periodo_id == periodo_id, Boleta.id.in_(ids or [-1]))
            ).scalar_one()
            if con_xml_bd != con_xml_excel:
                avisos.append(
                    f"El Excel tiene {con_xml_excel} boleta(s) con datos XML y la base {con_xml_bd}."
                )

        sin_institucion = sum(
            1
            for b in boletas
            if b.institucion_id is None and _texto((b.solicitud_row or {}).get("LOCATION"))
        )
        if sin_institucion:
            avisos.append(f"{sin_institucion} boleta(s) sin institución asociada.")

        con_xml_ligado = {
            boleta_id
            for (boleta_id,) in session.execute(
                select(Archivo.boleta_id)
                .join(Boleta, Boleta.id == Archivo.boleta_id)
                .where(Boleta.periodo_id == periodo_id, Archivo.tipo_archivo == "XML")
                .group_by(Archivo.boleta_id)
            )
        }
        xml_sin_archivo = sum(1 for b in boletas if _texto(b.descripcion) and b.id not in con_xml_ligado)
        if xml_sin_archivo:
            avisos.append(
                f"{xml_sin_archivo} boleta(s) usan un XML que no está en la carpeta del mes."
            )

        label = etiqueta_periodo(year, mes)
        correos_sueltos = session.execute(
            select(func.count())
            .select_from(EnvioEmail)
            .where(EnvioEmail.periodo_label == label, EnvioEmail.periodo_id.is_(None))
        ).scalar_one()
        if correos_sueltos:
            avisos.append(f"{correos_sueltos} correo(s) registrados sin período.")

        colgadas = session.execute(
            select(func.count())
            .select_from(PipelineRun)
            .where(PipelineRun.period_label == label, PipelineRun.status == "RUNNING")
        ).scalar_one()
        if colgadas > 1:
            avisos.append(f"Hay {colgadas} ejecuciones del período marcadas en curso a la vez.")
    return avisos
