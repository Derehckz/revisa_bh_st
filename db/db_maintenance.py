"""Operaciones de mantenimiento DB invocables desde API o CLI."""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter, defaultdict
from typing import Any

if __package__ is None or __package__ == "":
    _root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    for _p in (os.path.join(_root, "lib"), _root):
        if _p not in sys.path:
            sys.path.insert(0, _p)

from sqlalchemy import func, select, update

from db.models import Archivo, Boleta, BoletaXmlData, EnvioEmail, Periodo
from db.period_label import etiqueta_periodo, leer_etiqueta, normalizar_mes
from db.session import SessionLocal

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

VALID_ESTADOS_RECEPCION = {"RECIBIDO", "RECIBIDO CON ERROR", "NO RECIBIDO", ""}
VALID_ESTADOS_EMAIL = {"ENVIADO", "ERROR", "PENDIENTE"}


def run_alembic_upgrade() -> dict[str, Any]:
    """Aplica migraciones pendientes (alembic upgrade head)."""
    from alembic import command
    from alembic.config import Config

    ini_path = os.path.join(_REPO_ROOT, "alembic.ini")
    if not os.path.isfile(ini_path):
        raise FileNotFoundError(f"No se encontró {ini_path}")

    cfg = Config(ini_path)
    cfg.set_main_option("script_location", os.path.join(_REPO_ROOT, "alembic"))
    command.upgrade(cfg, "head")
    return {"ok": True, "message": "Migraciones aplicadas (head)"}


def dedupe_period_boletas(*, year: int, month: str) -> dict[str, Any]:
    """
    Elimina duplicados lógicos MTO cuando ya existe su par NB en el período.

    Causa típica: una boleta primero se guarda como `|MTO|...` (sin folio XML)
    y luego reaparece como `|NB|...` al obtener `numeroBoleta_XML`.
    """
    month_norm = normalizar_mes(month) or (month or "").strip().capitalize()
    with SessionLocal() as session:
        periodo = session.execute(
            select(Periodo).where(Periodo.anio == year, Periodo.mes_nombre == month_norm)
        ).scalar_one_or_none()
        if periodo is None:
            return {"ok": False, "message": f"No existe período {year}-{month_norm} en DB.", "deleted": 0}

        rows = session.execute(select(Boleta).where(Boleta.periodo_id == periodo.id)).scalars().all()
        xml_boleta_ids = set(
            session.execute(
                select(BoletaXmlData.boleta_id)
                .join(Boleta, Boleta.id == BoletaXmlData.boleta_id)
                .where(Boleta.periodo_id == periodo.id)
            ).scalars().all()
        )
        nb_fingerprints = {
            (str(r.emplid or "").strip(), str(r.monto_bruto or ""), str(r.rut_razon or "").strip())
            for r in rows
            if "|NB|" in str(r.boleta_key or "") and r.id in xml_boleta_ids
        }
        to_delete = [
            r
            for r in rows
            if "|MTO|" in str(r.boleta_key or "")
            and r.id not in xml_boleta_ids
            and (
                str(r.emplid or "").strip(),
                str(r.monto_bruto or ""),
                str(r.rut_razon or "").strip(),
            )
            in nb_fingerprints
        ]
        deleted = 0
        for row in to_delete:
            session.delete(row)
            deleted += 1
        session.commit()
        return {
            "ok": True,
            "year": year,
            "month": month_norm,
            "periodo_id": periodo.id,
            "deleted": deleted,
        }


def period_check(year: int, month: str) -> dict[str, Any]:
    """Métricas operativas de un período en PostgreSQL."""
    month_norm = normalizar_mes(month) or (month or "").strip().capitalize()

    with SessionLocal() as session:
        periodo = session.execute(
            select(Periodo).where(Periodo.anio == year, Periodo.mes_nombre == month_norm)
        ).scalar_one_or_none()
        if periodo is None:
            return {
                "ok": False,
                "year": year,
                "month": month_norm,
                "message": f"No existe período {year}-{month_norm} en DB.",
            }

        total_boletas = session.execute(
            select(func.count(Boleta.id)).where(Boleta.periodo_id == periodo.id)
        ).scalar_one()
        total_xml = session.execute(
            select(func.count(BoletaXmlData.id))
            .join(Boleta, BoletaXmlData.boleta_id == Boleta.id)
            .where(Boleta.periodo_id == periodo.id)
        ).scalar_one()
        total_emails = session.execute(
            select(func.count(EnvioEmail.id)).where(EnvioEmail.periodo_id == periodo.id)
        ).scalar_one()
        recibidos = session.execute(
            select(func.count(Boleta.id)).where(
                Boleta.periodo_id == periodo.id,
                Boleta.estado_recepcion.in_(["RECIBIDO", "RECIBIDO CON ERROR"]),
            )
        ).scalar_one()
        no_recibidos = session.execute(
            select(func.count(Boleta.id)).where(
                Boleta.periodo_id == periodo.id,
                func.coalesce(Boleta.estado_recepcion, "") == "NO RECIBIDO",
            )
        ).scalar_one()
        con_error = session.execute(
            select(func.count(Boleta.id)).where(
                Boleta.periodo_id == periodo.id,
                func.coalesce(Boleta.estado_recepcion, "") == "RECIBIDO CON ERROR",
            )
        ).scalar_one()
        emails_enviados = session.execute(
            select(func.count(EnvioEmail.id)).where(
                EnvioEmail.periodo_id == periodo.id,
                EnvioEmail.estado == "ENVIADO",
            )
        ).scalar_one()
        emails_error = session.execute(
            select(func.count(EnvioEmail.id)).where(
                EnvioEmail.periodo_id == periodo.id,
                EnvioEmail.estado == "ERROR",
            )
        ).scalar_one()

        top_estados = session.execute(
            select(Boleta.estado_recepcion, func.count(Boleta.id))
            .where(Boleta.periodo_id == periodo.id)
            .group_by(Boleta.estado_recepcion)
            .order_by(func.count(Boleta.id).desc())
        ).all()

        pct_xml = (total_xml / total_boletas * 100) if total_boletas else 0.0
        pct_emails = (total_emails / total_boletas * 100) if total_boletas else 0.0
        pct_recibidos = (recibidos / total_boletas * 100) if total_boletas else 0.0

        return {
            "ok": True,
            "year": year,
            "month": month_norm,
            "periodo_id": periodo.id,
            "total_boletas": total_boletas,
            "total_xml": total_xml,
            "xml_coverage_pct": round(pct_xml, 2),
            "total_emails": total_emails,
            "email_coverage_pct": round(pct_emails, 2),
            "recibidos": recibidos,
            "recibidos_pct": round(pct_recibidos, 2),
            "no_recibidos": no_recibidos,
            "recibidos_con_error": con_error,
            "emails_enviados": emails_enviados,
            "emails_error": emails_error,
            "estados_recepcion": [
                {"estado": estado or "(vacío)", "count": cnt} for estado, cnt in top_estados
            ],
        }


def consistency_check(*, limit: int = 20) -> dict[str, Any]:
    """Chequeos de integridad global del dominio."""
    limit = max(1, min(int(limit), 200))
    findings: list[dict[str, Any]] = []
    samples: dict[str, list[str]] = {}

    with SessionLocal() as session:
        boletas_sin_xml = session.execute(
            select(func.count(Boleta.id)).where(~Boleta.id.in_(select(BoletaXmlData.boleta_id)))
        ).scalar_one()
        findings.append({"name": "Boletas sin XML", "severity": "warning", "count": boletas_sin_xml})

        xml_huerfanos = session.execute(
            select(func.count(BoletaXmlData.id)).where(~BoletaXmlData.boleta_id.in_(select(Boleta.id)))
        ).scalar_one()
        findings.append({"name": "XML huérfanos", "severity": "critical", "count": xml_huerfanos})

        estados_invalidos = session.execute(
            select(func.count(Boleta.id)).where(
                ~func.coalesce(Boleta.estado_recepcion, "").in_(VALID_ESTADOS_RECEPCION)
            )
        ).scalar_one()
        findings.append(
            {"name": "Boletas con estado recepción inválido", "severity": "warning", "count": estados_invalidos}
        )

        estados_email_invalidos = session.execute(
            select(func.count(EnvioEmail.id)).where(~EnvioEmail.estado.in_(VALID_ESTADOS_EMAIL))
        ).scalar_one()
        findings.append(
            {"name": "Emails con estado inválido", "severity": "warning", "count": estados_email_invalidos}
        )

        boletas_sin_periodo = session.execute(
            select(func.count(Boleta.id)).where(Boleta.periodo_id.is_(None))
        ).scalar_one()
        findings.append({"name": "Boletas sin período", "severity": "warning", "count": boletas_sin_periodo})

        periodos_sin_boletas = session.execute(
            select(func.count(Periodo.id)).where(~Periodo.id.in_(select(Boleta.periodo_id)))
        ).scalar_one()
        findings.append({"name": "Períodos sin boletas", "severity": "info", "count": periodos_sin_boletas})

        total_boletas = session.execute(select(func.count(Boleta.id))).scalar_one()
        total_emails = session.execute(select(func.count(EnvioEmail.id))).scalar_one()
        total_xml = session.execute(select(func.count(BoletaXmlData.id))).scalar_one()
        cobertura = (total_emails / total_boletas * 100) if total_boletas else 0.0

        if boletas_sin_xml > 0:
            rows = session.execute(
                select(Boleta.id, Boleta.emplid, Boleta.estado_recepcion)
                .where(~Boleta.id.in_(select(BoletaXmlData.boleta_id)))
                .limit(limit)
            ).all()
            samples["boletas_sin_xml"] = [
                f"id={r.id} emplid={r.emplid} estado={r.estado_recepcion}" for r in rows
            ]

        if xml_huerfanos > 0:
            rows = session.execute(
                select(BoletaXmlData.id, BoletaXmlData.boleta_id)
                .where(~BoletaXmlData.boleta_id.in_(select(Boleta.id)))
                .limit(limit)
            ).all()
            samples["xml_huerfanos"] = [f"id={r.id} boleta_id={r.boleta_id}" for r in rows]

    critical = sum(1 for f in findings if f["severity"] == "critical" and f["count"] > 0)
    warnings = sum(1 for f in findings if f["severity"] == "warning" and f["count"] > 0)

    return {
        "ok": critical == 0,
        "total_boletas": total_boletas,
        "total_xml": total_xml,
        "total_emails": total_emails,
        "email_coverage_pct": round(cobertura, 2),
        "findings": findings,
        "critical_count": critical,
        "warning_count": warnings,
        "samples": samples,
    }


def _backup_root() -> str:
    path = os.path.join(_REPO_ROOT, ".backups", "postgres")
    os.makedirs(path, exist_ok=True)
    return path


def create_postgres_backup(*, keep: int = 14) -> dict[str, Any]:
    """Ejecuta pg_dump hacia .backups/postgres/."""
    import subprocess
    from datetime import datetime

    from db.session import _get_db_setting

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(_backup_root(), f"bh_{stamp}.dump")
    env = os.environ.copy()
    password = _get_db_setting("PASSWORD", "")
    if password:
        env["PGPASSWORD"] = password
    cmd = [
        "pg_dump",
        "-h",
        _get_db_setting("HOST", "localhost"),
        "-p",
        str(_get_db_setting("PORT", "5432")),
        "-U",
        _get_db_setting("USER", "boletas_app"),
        "-d",
        _get_db_setting("NAME", "boletas_honorarios"),
        "-Fc",
        "-f",
        out_path,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=600)
    except FileNotFoundError as exc:
        raise RuntimeError(
            "No se encontró pg_dump en PATH. Instala cliente PostgreSQL o agrega bin/ al PATH."
        ) from exc
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "pg_dump falló")

    size = os.path.getsize(out_path) if os.path.isfile(out_path) else 0
    # Retención
    dumps = sorted(
        (
            os.path.join(_backup_root(), name)
            for name in os.listdir(_backup_root())
            if name.endswith(".dump")
        ),
        key=os.path.getmtime,
        reverse=True,
    )
    removed = 0
    for old in dumps[max(1, int(keep)) :]:
        try:
            os.remove(old)
            removed += 1
        except OSError:
            pass
    return {
        "ok": True,
        "path": out_path,
        "filename": os.path.basename(out_path),
        "size_bytes": size,
        "kept": min(len(dumps), max(1, int(keep))),
        "removed": removed,
        "message": f"Backup creado: {os.path.basename(out_path)}",
    }


def list_postgres_backups(*, limit: int = 20) -> dict[str, Any]:
    root = _backup_root()
    rows = []
    for name in os.listdir(root):
        if not name.endswith(".dump"):
            continue
        path = os.path.join(root, name)
        try:
            st = os.stat(path)
        except OSError:
            continue
        rows.append(
            {
                "filename": name,
                "path": path,
                "size_bytes": st.st_size,
                "mtime": st.st_mtime,
            }
        )
    rows.sort(key=lambda r: r["mtime"], reverse=True)
    return {"backups_dir": root, "backups": rows[: max(1, min(int(limit), 100))]}



# ---------------------------------------------------------------------------
# Reparación de datos ya guardados (antes scripts/db_reparar_consistencia.py)
# ---------------------------------------------------------------------------

_RE_BOLETA = re.compile(r"boleta n°\s*(\d+)", re.IGNORECASE)
_RE_RUT_ASUNTO = re.compile(r" - (\d{7,8}-[\dkK])-")


def reparar_archivos(session, raiz: str) -> dict[str, int]:
    """Una fila por archivo (ruta relativa a la raíz), con hash y tamaño."""
    from db import file_repository

    filas = list(session.execute(select(Archivo).order_by(Archivo.id)).scalars())
    grupos: dict[tuple, list[Archivo]] = defaultdict(list)
    for a in filas:
        grupos[(a.periodo_id, file_repository.ruta_para_bd(a.ruta_relativa, raiz))].append(a)
    borradas = 0
    for (_, ruta), copias in grupos.items():
        queda = copias[0]
        for extra in copias[1:]:
            session.execute(
                update(BoletaXmlData)
                .where(BoletaXmlData.archivo_id == extra.id)
                .values(archivo_id=queda.id)
            )
            if queda.boleta_id is None and extra.boleta_id is not None:
                queda.boleta_id = extra.boleta_id
            if queda.fecha_origen is None and extra.fecha_origen is not None:
                queda.fecha_origen = extra.fecha_origen
            session.delete(extra)
            borradas += 1
        queda.ruta_relativa = ruta
        queda.nombre_original = os.path.basename(ruta)
        ruta_abs = ruta if os.path.isabs(ruta) else os.path.join(raiz, ruta)
        digest, tamano = file_repository.hash_y_tamano(ruta_abs)
        if digest is not None:
            queda.hash_sha256 = digest
            queda.tamano_bytes = tamano
    session.flush()
    return {"antes": len(filas), "despues": len(filas) - borradas, "copias_borradas": borradas}


def _email_de_boleta(b: Boleta) -> str:
    return str((b.solicitud_row or {}).get("Email_Docente") or "").strip().lower()


def reparar_correos(session) -> dict[str, int]:
    """Etiqueta única del mes, período, boleta y docente de cada correo cuando no hay ambigüedad."""
    periodos = {(p.anio, p.mes_nombre): p.id for p in session.execute(select(Periodo)).scalars()}
    boletas_por_periodo: dict[int, list[Boleta]] = defaultdict(list)
    for b in session.execute(select(Boleta)).scalars():
        if b.periodo_id is not None:
            boletas_por_periodo[b.periodo_id].append(b)
    numero_por_boleta = {
        x.boleta_id: str(x.numero_boleta or "").strip()
        for x in session.execute(select(BoletaXmlData)).scalars()
    }

    stats: Counter = Counter()
    for envio in session.execute(select(EnvioEmail).order_by(EnvioEmail.id)).scalars():
        stats["total"] += 1
        leido = leer_etiqueta(envio.periodo_label)
        if leido is None:
            stats["sin_periodo_reconocible"] += 1
            continue
        anio, mes = leido
        label = etiqueta_periodo(anio, mes)
        if envio.periodo_label != label:
            envio.periodo_label = label
            stats["etiqueta_corregida"] += 1
        periodo_id = periodos.get((anio, mes))
        if periodo_id is None:
            stats["periodo_no_existe"] += 1
            continue
        if envio.periodo_id != periodo_id:
            envio.periodo_id = periodo_id
            stats["periodo_ligado"] += 1
        if envio.boleta_id is not None:
            stats["ya_tenia_boleta"] += 1
            continue

        para = (envio.to_email or "").strip().lower()
        candidatas = [b for b in boletas_por_periodo[periodo_id] if _email_de_boleta(b) == para]
        asunto = envio.subject or ""
        numero = _RE_BOLETA.search(asunto)
        if numero:
            por_numero = [b for b in candidatas if numero_por_boleta.get(b.id) == numero.group(1)]
            if por_numero:
                candidatas = por_numero
        rut = _RE_RUT_ASUNTO.search(asunto)
        if rut:
            por_rut = [b for b in candidatas if (b.emplid or "").upper() == rut.group(1).upper()]
            if por_rut:
                candidatas = por_rut

        if len(candidatas) == 1:
            envio.boleta_id = candidatas[0].id
            envio.docente_id = candidatas[0].docente_id
            stats["boleta_ligada"] += 1
        elif candidatas:
            docentes = {b.docente_id for b in candidatas if b.docente_id is not None}
            if len(docentes) == 1:
                envio.docente_id = docentes.pop()
                stats["solo_docente_varias_boletas"] += 1
            else:
                stats["ambiguo"] += 1
        else:
            stats["sin_boleta_del_correo"] += 1
    session.flush()
    return dict(stats)


def reparar(*, aplicar: bool) -> int:
    """Archivos, períodos (carpeta y Solicitud), correos y corridas. Sólo imprime conteos."""
    from db import consistency, file_repository, pipeline_repository

    raiz = file_repository.raiz_datos()
    with SessionLocal() as session:
        print("Archivos:", reparar_archivos(session, raiz))
        session.commit() if aplicar else session.rollback()

    if aplicar:
        with SessionLocal() as session:
            periodos = [(p.anio, p.mes_nombre) for p in session.execute(select(Periodo)).scalars()]
        for anio, mes in periodos:
            reporte = consistency.reparar_y_revisar(anio, mes, raiz=raiz)
            print(f"Período {mes} {anio}:", reporte.get("reparado"))
            for aviso in reporte.get("avisos") or []:
                print("  aviso:", aviso)
    else:
        print("Períodos: se sincronizarían carpeta y Solicitud al aplicar.")

    with SessionLocal() as session:
        print("Correos:", reparar_correos(session))
        session.commit() if aplicar else session.rollback()

    if aplicar:
        print("Corridas cerradas:", pipeline_repository.cerrar_corridas_colgadas())
    else:
        print("Corridas: se cerrarían las que quedaron en curso.")
    print("Cambios guardados." if aplicar else "Simulación: no se guardó nada. Use --aplicar.")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cli_check_period(args) -> int:
    import utils

    utils.asegurar_utf8_salida()
    out = period_check(args.year, args.month)
    utils.print_header("CHECK PERIOD", f"{out['year']}-{out['month']}")
    if not out.get("ok"):
        utils.print_error(out.get("message") or "Período no encontrado.")
        return 1
    utils.print_table(
        "Resumen período",
        [
            ("Período ID", out["periodo_id"]),
            ("Total boletas", out["total_boletas"]),
            ("Total XML", out["total_xml"]),
            ("Cobertura XML", f"{out['xml_coverage_pct']:.2f}%"),
            ("Total emails", out["total_emails"]),
            ("Cobertura emails", f"{out['email_coverage_pct']:.2f}%"),
            ("Recibidos (OK + error)", f"{out['recibidos']} ({out['recibidos_pct']:.2f}%)"),
            ("No recibidos", out["no_recibidos"]),
            ("Recibidos con error", out["recibidos_con_error"]),
            ("Emails enviados", out["emails_enviados"]),
            ("Emails con error", out["emails_error"]),
        ],
    )
    if out["estados_recepcion"]:
        utils.print_section("Distribución estado recepción")
        utils.print_list("Estados", [f"{e['estado']}: {e['count']}" for e in out["estados_recepcion"]])
    return 0


def _cli_check_consistency(args) -> int:
    import utils

    utils.asegurar_utf8_salida()
    out = consistency_check(limit=args.limit)
    utils.print_header("CHECK CONSISTENCY", "Integridad de tablas de dominio")
    utils.print_table(
        "Resumen consistencia",
        [
            ("Total boletas", out["total_boletas"]),
            ("Total XML", out["total_xml"]),
            ("Total emails", out["total_emails"]),
            ("Cobertura email/boleta (%)", f"{out['email_coverage_pct']:.2f}%"),
        ],
    )
    utils.print_section("Hallazgos")
    for f in out["findings"]:
        icon = {"critical": "❌", "warning": "⚠️", "info": "ℹ️"}.get(f["severity"], "•")
        utils.console.print(f"{icon} {f['name']}: {f['count']}")
    titulos = {"boletas_sin_xml": "Muestra boletas sin XML", "xml_huerfanos": "Muestra XML huérfanos"}
    for clave, filas in out["samples"].items():
        utils.print_section(titulos.get(clave, clave))
        utils.print_list("Registros", filas)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mantenimiento de la base de boletas")
    sub = parser.add_subparsers(dest="comando", required=True)
    p = sub.add_parser("check-period", help="Métricas de un período")
    p.add_argument("--year", type=int, required=True, help="Año, ej: 2026")
    p.add_argument("--month", type=str, required=True, help="Mes, ej: Abril")
    p = sub.add_parser("check-consistency", help="Integridad global del dominio")
    p.add_argument("--limit", type=int, default=10, help="Muestras máximas por hallazgo")
    p = sub.add_parser("reparar", help="Repara archivos, períodos, correos y corridas")
    p.add_argument("--aplicar", action="store_true", help="Guarda los cambios (sin esto sólo simula).")
    args = parser.parse_args(argv)
    if args.comando == "check-period":
        return _cli_check_period(args)
    if args.comando == "check-consistency":
        return _cli_check_consistency(args)
    return reparar(aplicar=args.aplicar)


if __name__ == "__main__":
    raise SystemExit(main())
