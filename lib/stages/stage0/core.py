"""Etapa 0 — genera Solicitud.xlsx combinando el maestro del mes con BD-DOCENTES.xlsx."""
from __future__ import annotations

import os
from datetime import datetime
from typing import Optional

import pandas as pd

import bh_errors
import director_catalog
import maestro_contacto
import utils
from arrastre_provisionados import aplicar_arrastre_provisionados as _aplicar_arrastre_lib
from domain import institutions
from interaction.port import InteractionPort

MAPPING_INSTITUCIONES = {
    inst.location: {
        "RUT RAZON": inst.rut_razon,
        "NOMBRE RAZON": inst.nombre_razon,
        "DireccionRazon": inst.direccion_razon,
        "LOCATION.1": inst.location,
        "GLOSA_BASE": inst.glosa_base,
    }
    for inst in institutions.POR_LOCATION.values()
}

COLUMNAS_MAESTRO = [
    "EMPLID", "NAME", "LOCATION", "EMPL_RCD", "HR_STATUS",
    "DESCR", "MONTH", "YEAR",
    "CUS_INCIDENCIA", "CUS_MTO_CTA", "CUS_MTO_BONO", "CUS_MTO_DAPTO", "CUS_TOT_HON",
]
COLUMNAS_BD = ["RUT", "NOMBRE_COMPLETO", "Correo_Personal", "Email_DP", "SEDE"]
COLUMNAS_SOLICITUD = [
    "EMPLID", "RUT_SIN_DV", "NAME", "EMPL_RCD", "HR_STATUS", "LOCATION",
    "RUT RAZON", "NOMBRE RAZON", "DireccionRazon",
    "LOCATION.1", "GLOSA", "DESCR", "MONTH", "YEAR",
    "CUS_INCIDENCIA", "CUS_MTO_CTA", "CUS_MTO_BONO",
    "CUS_MTO_DAPTO", "CUS_TOT_HON",
    "Email_Docente", "SEDE", "Email_DP",
    "Correo Enviado", "Estado_Recepcion",
]


def limpiar_emplid(emplid):
    """
    Limpia EMPLID: Quita el 0 antepuesto
    Ejemplo: 06717063-6 → 6717063-6
    """
    if pd.isna(emplid):
        return ""
    
    emplid = str(emplid).strip()
    
    # Si comienza con 0 y tiene DV (formato RUT con guión)
    if emplid.startswith("0") and "-" in emplid:
        emplid = emplid[1:]  # Quitar primer 0
    
    return emplid


def normalizar_rut(rut):
    """Normaliza RUT a formato consistente"""
    if pd.isna(rut):
        return ""
    return str(rut).strip()


def cargar_nuevos_docentes_desde_csv(
    ruta_csv: str,
    no_encontrados: pd.DataFrame,
) -> tuple[list[dict], Optional[str]]:
    """Construye filas para BD-DOCENTES desde CSV (batch). Columnas: EMPLID|RUT, Correo_Personal, SEDE, Email_DP; opcional Telefono_Personal, Direccion."""
    try:
        df_csv = pd.read_csv(ruta_csv, dtype=str)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        return [], bh_errors.format_bh("CSV_ALTAS_READ", f"No se pudo leer el CSV: {e}")
    except Exception as e:
        return [], bh_errors.format_bh("CSV_ALTAS_READ", f"No se pudo interpretar el CSV: {e}")
    norm = {str(c).strip().lower(): c for c in df_csv.columns}

    def pick_col(*cands: str) -> Optional[str]:
        for k in cands:
            if k.lower() in norm:
                return norm[k.lower()]
        return None

    c_empl = pick_col("emplid", "rut")
    c_mail = pick_col("correo_personal", "email")
    c_sede = pick_col("sede")
    c_dp = pick_col("email_dp")
    c_tel = pick_col("telefono_personal", "telefono")
    c_dir = pick_col("direccion")
    if not all([c_empl, c_mail, c_sede]):
        return [], bh_errors.format_bh(
            "CSV_ALTAS_COLUMNS",
            "CSV debe incluir columnas: EMPLID (o RUT), Correo_Personal, SEDE. Email_DP es opcional si la sede tiene DP en el catálogo.",
        )

    need = {limpiar_emplid(str(x).strip()) for x in no_encontrados["EMPLID"].unique()}
    nuevas: list[dict] = []
    seen: set[str] = set()
    for _, row in df_csv.iterrows():
        empl_raw = str(row[c_empl]).strip()
        empl_k = limpiar_emplid(empl_raw)
        if not empl_k or empl_k not in need or empl_k in seen:
            continue
        seen.add(empl_k)
        fila_ejemplo = no_encontrados[no_encontrados["EMPLID"].apply(lambda x: limpiar_emplid(str(x).strip()) == empl_k)].iloc[0]
        nombre = fila_ejemplo["NAME"]
        rut_merge = limpiar_emplid(str(fila_ejemplo["EMPLID"]).strip())
        telefono = str(row[c_tel]).strip() if c_tel and pd.notna(row.get(c_tel)) else ""
        direccion = str(row[c_dir]).strip() if c_dir and pd.notna(row.get(c_dir)) else ""
        correo = str(row[c_mail]).strip()
        sede = str(row[c_sede]).strip()
        err_ficha = maestro_contacto.ficha_error(correo, sede)
        if err_ficha:
            return [], bh_errors.format_bh(
                "CSV_ALTAS_FICHA",
                f"EMPLID {rut_merge}: {err_ficha}",
            )
        email_dp = str(row[c_dp]).strip() if c_dp else ""
        email_dp_auto = director_catalog.email_dp_for_sede(sede)
        if email_dp_auto:
            email_dp = email_dp_auto
        nuevas.append(
            {
                "RUT": rut_merge,
                "RUT_SIN_DV": rut_merge.split("-")[0] if "-" in rut_merge else rut_merge,
                "NOMBRE_COMPLETO": nombre,
                "Correo_Personal": correo,
                "Telefono_Personal": telefono,
                "Direccion": direccion,
                "SEDE": director_catalog.canonical_sede(sede) or sede,
                "Email_DP": email_dp,
                "PS": "",
                "BANNER": "",
                "TI": "",
                "ST": "",
                "OBSERVACIONES": f"[AUTO] CSV {datetime.now().strftime('%Y-%m-%d')}",
            }
        )

    faltan = need - seen
    if faltan:
        return [], bh_errors.format_bh(
            "CSV_ALTAS_INCOMPLETE",
            f"Faltan EMPLID en el CSV para docentes: {', '.join(sorted(faltan)[:12])}{'...' if len(faltan) > 12 else ''}",
        )
    return nuevas, None



def _period_is_closed(year: int, month: str) -> bool:
    """Punto de parcheo de tests; delega a la política de períodos."""
    from arrastre_provisionados import _period_is_closed as _closed

    return _closed(year, month)


def aplicar_arrastre_provisionados(df_resultado: pd.DataFrame, mes: str, año: int):
    """Usa el arrastre compartido; respeta parches de `_period_is_closed` en tests."""
    return _aplicar_arrastre_lib(
        df_resultado, mes, año, period_is_closed=_period_is_closed
    )


def listar_archivos_xlsx(ruta: str) -> list[str]:
    return [f for f in os.listdir(ruta)
            if os.path.isfile(os.path.join(ruta, f))
            and f.lower().endswith('.xlsx')]



def validar_preservacion_datos_maestro(
    df_original: pd.DataFrame,
    df_resultado: pd.DataFrame,
    columnas: list[str]
) -> list[str]:
    """Valida que los valores de las columnas originales del maestro se preserven fila a fila."""
    errores = []
    for col in columnas:
        if col not in df_resultado.columns:
            errores.append(f"Columna {col} no encontrada en resultado")
            continue

        original = df_original[col].fillna("").astype(str).reset_index(drop=True)
        resultado = df_resultado[col].fillna("").astype(str).reset_index(drop=True)

        if not original.equals(resultado):
            diferencias = (original != resultado)
            indices = [str(i + 1) for i, diff in enumerate(diferencias) if diff][:5]
            errores.append(
                f"Diferencias en columna {col} en filas {', '.join(indices)}"
            )
    return errores


def validar_mapping_institucion(df: pd.DataFrame) -> list[str]:
    """Valida que todas las filas tengan mapping de institución completo."""
    errores = []
    filas_faltantes = df[
        df["RUT RAZON"].isna() | (df["RUT RAZON"] == "") |
        df["NOMBRE RAZON"].isna() | (df["NOMBRE RAZON"] == "") |
        df["GLOSA"].isna() | (df["GLOSA"] == "")
    ]

    if len(filas_faltantes) > 0:
        errores.append(
            f"{len(filas_faltantes)} filas sin mapping de institución completo"
        )
        for idx, row in filas_faltantes.head(5).iterrows():
            errores.append(
                f"Fila {idx + 1}: LOCATION={row['LOCATION']} sin información de institución"
            )
    return errores


def sync_solicitud_a_db(ruta_solicitud: str, *, mes: str, año: int) -> dict:
    """
    Upsert de Solicitud.xlsx hacia PostgreSQL (misma lógica que import_excel_snapshot).
    No debe tumbar el paso 0 si la BD falla: retorna stats con ok=False y error.
    """
    out = {
        "ok": False,
        "boletas_insertadas": 0,
        "boletas_actualizadas": 0,
        "errores": 0,
        "error": None,
    }
    try:
        from db.import_excel_snapshot import detect_solicitud_sheet, run_import

        sheet = detect_solicitud_sheet(ruta_solicitud)
        stats = run_import(
            path=ruta_solicitud,
            sheet_solicitud=sheet,
            sheet_resumen="Resumen Boletas",
            anio=int(año),
            mes_nombre=str(mes).strip().capitalize(),
        )
        out["ok"] = True
        out["boletas_insertadas"] = int(stats.get("boletas_insertadas") or 0)
        out["boletas_actualizadas"] = int(stats.get("boletas_actualizadas") or 0)
        out["errores"] = int(stats.get("errores") or 0)
        return out
    except Exception as exc:
        out["error"] = str(exc)
        return out




def completar_datos_institucion(df_abril: pd.DataFrame, mes: str, ui: InteractionPort) -> pd.DataFrame:
    """Completa las columnas de institución basadas en LOCATION."""
    ui.log("Agregando datos de instituciones...", level="info")
    df_abril["RUT RAZON"] = ""
    df_abril["NOMBRE RAZON"] = ""
    df_abril["DireccionRazon"] = ""
    df_abril["LOCATION.1"] = df_abril["LOCATION"]
    df_abril["GLOSA"] = ""
    for idx, row in df_abril.iterrows():
        location = row["LOCATION"]
        if location in MAPPING_INSTITUCIONES:
            institucion = MAPPING_INSTITUCIONES[location]
            df_abril.at[idx, "RUT RAZON"] = institucion["RUT RAZON"]
            df_abril.at[idx, "NOMBRE RAZON"] = institucion["NOMBRE RAZON"]
            df_abril.at[idx, "DireccionRazon"] = institucion["DireccionRazon"]
            df_abril.at[idx, "LOCATION.1"] = institucion["LOCATION.1"]
            df_abril.at[idx, "GLOSA"] = institucion["GLOSA_BASE"].format(MES=mes.upper())
        else:
            ui.log(f"LOCATION {location} no encontrado en mapping", level="warning")
    ui.log("Datos de instituciones completados", level="success")
    return df_abril


def cargar_archivo(ruta: str, nombre: str, ui: InteractionPort) -> pd.DataFrame:
    try:
        df = pd.read_excel(ruta, engine="openpyxl")
    except FileNotFoundError:
        ui.log(f"No se encontró: {ruta}", level="error")
        raise
    except Exception as e:
        ui.log(f"Error cargando {nombre}: {e}", level="error")
        raise
    ui.log(f"{nombre} cargado ({len(df)} filas)", level="success")
    return df


def validar_columnas(df: pd.DataFrame, columnas_requeridas: list[str], nombre_archivo: str, ui: InteractionPort) -> bool:
    faltantes = [col for col in columnas_requeridas if col not in df.columns]
    if faltantes:
        ui.log(f"{nombre_archivo} falta columnas:", level="warning")
        for col in faltantes:
            ui.log(f"   • {col}", level="info")
        return False
    return True


def seleccionar_archivo_excel_en_carpeta(ruta: str, mensaje: str, ui: InteractionPort, *, interactivo: bool) -> str:
    archivos = listar_archivos_xlsx(ruta)
    if not archivos:
        raise FileNotFoundError(f"No se encontró ningún archivo .xlsx en {ruta}")
    if not interactivo:
        # La salida del propio paso nunca es un maestro válido.
        candidatos = [f for f in archivos if f.lower() != "solicitud.xlsx" and not f.startswith("~$")]
        if len(candidatos) != 1:
            raise ValueError(
                f"Hay {len(candidatos)} posibles archivos maestro en {ruta}; indique --archivo-maestro."
            )
        ui.log(f"Archivo maestro: {candidatos[0]}", level="info")
        return candidatos[0]
    if len(archivos) == 1:
        ui.log(f"Archivo encontrado: {archivos[0]}", level="info")
        return archivos[0]
    return str(ui.choose_option("Archivo maestro", mensaje, sorted(archivos), icon="📄"))


def _pedir_fichas(ui: InteractionPort, faltantes: pd.DataFrame, ruts_faltantes: list) -> list[dict]:
    ui.log("Se solicitarán correo y sede para completar la ficha.", level="info")
    nuevas: list[dict] = []
    for rut_docente in ruts_faltantes:
        nombre = faltantes[faltantes["EMPLID"] == rut_docente].iloc[0]["NAME"]
        ui.header("DATOS DE DOCENTE", f"RUT: {rut_docente} - Nombre: {nombre}")
        correo_personal = ui.prompt_text("📧 Correo personal")
        while not utils.validar_email(correo_personal):
            ui.log("Correo inválido.", level="error")
            correo_personal = ui.prompt_text("📧 Correo personal")
        sede_raw = ui.prompt_text("🏫 SEDE")
        sede = director_catalog.canonical_sede(sede_raw) or sede_raw
        email_dp = director_catalog.email_dp_for_sede(sede)
        if email_dp:
            ui.log(f"DP de {sede}: {email_dp}", level="success")
        else:
            email_dp = ui.prompt_text("📧 Email coordinador (DP) — sede sin DP asignado")
        telefono = ui.prompt_text("📞 Teléfono [Enter para vacío]", optional=True)
        direccion = ui.prompt_text("📍 Dirección [Enter para vacío]", optional=True)
        nuevas.append(
            {
                "RUT": rut_docente,
                "RUT_SIN_DV": rut_docente.split("-")[0] if "-" in str(rut_docente) else rut_docente,
                "NOMBRE_COMPLETO": nombre,
                "Correo_Personal": correo_personal,
                "Telefono_Personal": telefono,
                "Direccion": direccion,
                "SEDE": sede,
                "Email_DP": email_dp,
                "PS": "",
                "BANNER": "",
                "TI": "",
                "ST": "",
                "OBSERVACIONES": f"[AUTO] Agregado {datetime.now().strftime('%Y-%m-%d')}",
            }
        )
        ui.log("Ficha completa", level="success")
    return nuevas


def _paso(ui: InteractionPort, n: int, texto: str) -> None:
    ui.log(f"[{n}/8] {texto}", level="info")


def _fallo(ui: InteractionPort, stats: dict, mensaje: str, detalles: list[str] | None = None):
    ui.log(mensaje, level="error")
    for d in detalles or []:
        ui.log(f"Detalles: {d}", level="info")
    stats["errores"].extend(detalles or [mensaje])
    return None, stats


def generar_solicitud(
    ruta_maestro: str,
    ruta_bd_docentes: str,
    ui: InteractionPort,
    *,
    ruta_salida: Optional[str] = None,
    mes: str = "Abril",
    año: int = 2026,
    csv_nuevos_docentes: Optional[str] = None,
    interactivo: bool = False,
) -> tuple[Optional[pd.DataFrame], dict]:
    """Combina el maestro + BD-DOCENTES, escribe Solicitud.xlsx y BD-DOCENTES.xlsx y sincroniza la base.

    Devuelve (DataFrame de la Solicitud o None si no se generó, estadísticas con ``errores``).
    """
    stats = {
        "filas_abril": 0,
        "filas_bd": 0,
        "filas_resultado": 0,
        "docentes_encontrados": 0,
        "docentes_no_encontrados": 0,
        "nuevos_en_bd": 0,
        "provisionados_arrastrados": 0,
        "filas_sin_correo": 0,
        "fichas_incompletas": 0,
        "email_dp_desde_catalogo": 0,
        "db_sync_ok": False,
        "db_boletas_insertadas": 0,
        "db_boletas_actualizadas": 0,
        "errores": [],
    }
    ui.header("PASO 0: Generador de Solicitud", "Combina el archivo maestro de boletas + BD-DOCENTES → Solicitud.xlsx")

    _paso(ui, 1, "Cargando archivos")
    try:
        df_abril = cargar_archivo(ruta_maestro, "archivo maestro", ui)
        df_bd = cargar_archivo(ruta_bd_docentes, "BD-DOCENTES.xlsx", ui)
    except Exception as e:
        stats["errores"].append(str(e))
        ui.log(f"Error fatal: {e}", level="error")
        return None, stats
    stats["filas_abril"] = len(df_abril)
    stats["filas_bd"] = len(df_bd)

    _paso(ui, 2, "Validando columnas")
    if not validar_columnas(df_abril, COLUMNAS_MAESTRO, "archivo maestro", ui):
        stats["errores"].append("Columnas faltantes en el archivo maestro")
        return None, stats
    if not validar_columnas(df_bd, COLUMNAS_BD, "BD-DOCENTES.xlsx", ui):
        stats["errores"].append("Columnas faltantes en BD-DOCENTES.xlsx")
        return None, stats
    ui.log("Todas las columnas validadas", level="success")

    _paso(ui, 3, "Limpiando EMPLIDs y RUTs")
    df_abril["EMPLID"] = df_abril["EMPLID"].apply(limpiar_emplid)
    ui.log("EMPLIDs normalizados", level="success")
    df_bd["RUT"] = df_bd["RUT"].apply(normalizar_rut)
    ui.log("RUTs normalizados", level="success")
    filas_antes = len(df_bd)
    df_bd = df_bd.drop_duplicates(subset=["RUT"], keep="first")
    eliminados = filas_antes - len(df_bd)
    if eliminados > 0:
        ui.log(f"{eliminados} duplicados eliminados", level="warning")
    else:
        ui.log("No se encontraron duplicados en BD-DOCENTES", level="success")

    _paso(ui, 4, "Completando datos de instituciones")
    df_abril = completar_datos_institucion(df_abril, mes, ui)
    errores_mapping = validar_mapping_institucion(df_abril)
    if errores_mapping:
        return _fallo(ui, stats, "Hay filas sin mapping de institución completo.", errores_mapping)

    _paso(ui, 5, "Realizando merge (EMPLID = RUT)")
    df_resultado = df_abril.merge(
        df_bd[["RUT", "Correo_Personal", "Email_DP", "SEDE"]],
        left_on="EMPLID",
        right_on="RUT",
        how="left",
        indicator="merge_status",
    )
    if len(df_resultado) != len(df_abril):
        ui.log("ERROR CRÍTICO: Número de filas no coincide después del merge", level="error")
        ui.log(f"Detalles: Maestro: {len(df_abril)} filas", level="info")
        ui.log(f"Detalles: Resultado: {len(df_resultado)} filas", level="info")
        stats["errores"].append(
            f"Número de filas incorrecto después del merge: maestro={len(df_abril)}, Resultado={len(df_resultado)}"
        )
        return None, stats

    no_encontrados = df_resultado[df_resultado["merge_status"] == "left_only"].copy()
    incompletos = df_resultado[maestro_contacto.mask_ficha_incompleta(df_resultado)].copy()
    docentes_unicos = df_resultado["EMPLID"].nunique()
    docentes_encontrados = df_resultado[df_resultado["merge_status"] == "both"]["EMPLID"].nunique()
    stats["docentes_encontrados"] = docentes_encontrados
    stats["docentes_no_encontrados"] = docentes_unicos - docentes_encontrados
    stats["fichas_incompletas"] = int(incompletos["EMPLID"].nunique()) if len(incompletos) else 0

    faltantes = pd.concat([no_encontrados, incompletos], ignore_index=False)
    ruts_faltantes = list(faltantes["EMPLID"].dropna().unique()) if len(faltantes) else []
    if ruts_faltantes:
        ui.log(
            f"{len(no_encontrados)} fila(s) sin BD y {stats['fichas_incompletas']} "
            "con ficha incompleta (sin correo o sede)",
            level="warning",
        )
        if csv_nuevos_docentes:
            ui.log(f"Cargando altas desde CSV: {csv_nuevos_docentes}", level="info")
            nuevas_filas, err_csv = cargar_nuevos_docentes_desde_csv(csv_nuevos_docentes, faltantes)
            if err_csv:
                return _fallo(ui, stats, err_csv)
        elif not interactivo:
            return _fallo(
                ui,
                stats,
                bh_errors.format_bh(
                    "FICHA_INCOMPLETA_BATCH",
                    "Hay docentes sin correo o sede: complete BD-DOCENTES (Correo_Personal, SEDE) "
                    "o use --csv-nuevos-docentes. No se genera Solicitud a medias.",
                ),
            )
        else:
            nuevas_filas = _pedir_fichas(ui, faltantes, ruts_faltantes)

        if nuevas_filas:
            by_rut = {str(r["RUT"]): r for r in nuevas_filas}
            if "RUT" in df_bd.columns:
                for idx, brow in df_bd.iterrows():
                    rut = str(brow.get("RUT") or "").strip()
                    if rut in by_rut:
                        neu = by_rut.pop(rut)
                        for col in ("Correo_Personal", "SEDE", "Email_DP", "Telefono_Personal", "Direccion"):
                            if col in df_bd.columns:
                                df_bd.at[idx, col] = neu.get(col, "")
            if by_rut:
                df_bd = pd.concat([df_bd, pd.DataFrame(list(by_rut.values()))], ignore_index=True)
            stats["nuevos_en_bd"] = len(nuevas_filas)

        mapping_docentes = df_bd.set_index("RUT")[["Correo_Personal", "Email_DP", "SEDE"]].to_dict("index")
        for idx, row in df_resultado.iterrows():
            rut_docente = row["EMPLID"]
            if rut_docente in mapping_docentes:
                df_resultado.at[idx, "Correo_Personal"] = mapping_docentes[rut_docente]["Correo_Personal"]
                df_resultado.at[idx, "Email_DP"] = mapping_docentes[rut_docente]["Email_DP"]
                df_resultado.at[idx, "SEDE"] = mapping_docentes[rut_docente]["SEDE"]
                df_resultado.at[idx, "RUT"] = rut_docente
                df_resultado.at[idx, "merge_status"] = "both"
        ui.log("BD-DOCENTES actualizada con fichas completas", level="success")
    else:
        ui.log("Todos los docentes tienen correo y sede en BD", level="success")

    _paso(ui, 6, "Validando preservación de los datos del maestro")
    errores_preservacion = validar_preservacion_datos_maestro(df_abril, df_resultado, COLUMNAS_MAESTRO)
    if errores_preservacion:
        return _fallo(ui, stats, "Se encontraron diferencias entre el maestro y el resultado.", errores_preservacion)

    _paso(ui, 7, "Preparando columnas finales")
    df_resultado["Correo Enviado"] = ""
    df_resultado["Estado_Recepcion"] = ""
    df_resultado["RUT_SIN_DV"] = df_resultado["EMPLID"].apply(lambda x: x.split("-")[0] if "-" in str(x) else str(x))
    df_resultado = df_resultado.rename(columns={"Correo_Personal": "Email_Docente"})
    df_resultado, provisionados_arrastrados = aplicar_arrastre_provisionados(df_resultado, mes=mes, año=año)
    stats["provisionados_arrastrados"] = provisionados_arrastrados

    # El maestro a veces trae MONTH numérico (7); la Solicitud siempre usa nombre en mayúsculas.
    if "MONTH" in df_resultado.columns:
        df_resultado["MONTH"] = str(mes).strip().upper()
    if "YEAR" in df_resultado.columns:
        df_resultado["YEAR"] = int(año)

    columnas_finales = list(COLUMNAS_SOLICITUD)
    columnas_faltantes = [col for col in columnas_finales if col not in df_resultado.columns]
    if columnas_faltantes:
        ui.log("Columnas no encontradas en resultado:", level="warning")
        for col in columnas_faltantes:
            ui.log(f"Columnas faltantes: {col}", level="info")
        columnas_finales = [col for col in columnas_finales if col in df_resultado.columns]
        ui.log(f"Usando {len(columnas_finales)} columnas disponibles", level="info")
    df_resultado = df_resultado[columnas_finales]
    stats["filas_resultado"] = len(df_resultado)

    df_resultado, n_dp = director_catalog.apply_email_dp_from_sede(df_resultado)
    stats["email_dp_desde_catalogo"] = n_dp
    if n_dp:
        ui.log(f"Email_DP resuelto desde catálogo de sedes: {n_dp} fila(s)", level="info")

    if "Email_Docente" in df_resultado.columns:
        df_resultado["Email_Docente"] = df_resultado["Email_Docente"].map(utils.email_from_cell)
        sin_correo = [
            (str(row.get("EMPLID") or ""), str(row.get("NAME") or ""))
            for _, row in df_resultado.iterrows()
            if not utils.validar_email(row.get("Email_Docente"))
        ]
        stats["filas_sin_correo"] = len(sin_correo)
        if sin_correo:
            ui.log(
                f"{len(sin_correo)} fila(s) sin correo válido. No se guarda Solicitud a medias. "
                "Completa correo y sede en BD-DOCENTES.",
                level="error",
            )
            ui.table("SIN CORREO VÁLIDO", sin_correo)
            stats["errores"].append(f"{len(sin_correo)} fila(s) sin correo válido")
            return None, stats
    ui.log(f"{len(columnas_finales)} columnas preparadas", level="success")

    _paso(ui, 8, "Guardando archivos")
    try:
        if ruta_salida is None:
            ruta_salida = os.path.join(os.path.dirname(ruta_maestro), "Solicitud.xlsx")
        utils.atomic_excel_write(ruta_salida, lambda tmp: df_resultado.to_excel(tmp, index=False, engine="openpyxl"))
        ui.log(f"Solicitud.xlsx guardado en {ruta_salida}", level="success")
        utils.atomic_excel_write(ruta_bd_docentes, lambda tmp: df_bd.to_excel(tmp, index=False, engine="openpyxl"))
        ui.log(f"BD-DOCENTES.xlsx guardado en {ruta_bd_docentes}", level="success")

        ui.log("Sincronizando Solicitud.xlsx → PostgreSQL...", level="info")
        db_sync = sync_solicitud_a_db(ruta_salida, mes=mes, año=año)
        stats["db_sync_ok"] = bool(db_sync.get("ok"))
        stats["db_boletas_insertadas"] = int(db_sync.get("boletas_insertadas") or 0)
        stats["db_boletas_actualizadas"] = int(db_sync.get("boletas_actualizadas") or 0)
        if db_sync.get("ok"):
            ui.log(
                "BD sincronizada: "
                f"+{stats['db_boletas_insertadas']} insertadas, "
                f"{stats['db_boletas_actualizadas']} actualizadas"
                + (f", {db_sync.get('errores')} errores de fila" if db_sync.get("errores") else ""),
                level="success",
            )
        else:
            msg = f"No se pudo sincronizar Solicitud a BD: {db_sync.get('error')}"
            stats["errores"].append(msg)
            ui.log(msg, level="warning")
    except Exception as e:
        stats["errores"].append(f"Error al guardar: {e}")
        ui.log(f"Error al guardar: {e}", level="error")
        return df_resultado, stats

    ui.header("GENERACIÓN COMPLETADA", "Solicitud.xlsx y BD-DOCENTES.xlsx han sido actualizados")
    ui.table(
        "ESTADÍSTICAS",
        [
            ("Filas en maestro", str(stats["filas_abril"])),
            ("Docentes en BD", str(stats["filas_bd"])),
            ("Docentes encontrados", str(stats["docentes_encontrados"])),
            ("Docentes NO encontrados", str(stats["docentes_no_encontrados"])),
            ("Nuevos agregados a BD", str(stats["nuevos_en_bd"])),
            ("Provisionados arrastrados", str(stats["provisionados_arrastrados"])),
            ("Filas sin correo válido", str(stats.get("filas_sin_correo", 0))),
            ("Filas en Solicitud.xlsx", str(stats["filas_resultado"])),
            ("Sync BD OK", "sí" if stats.get("db_sync_ok") else "no"),
            ("Boletas BD insertadas", str(stats.get("db_boletas_insertadas", 0))),
            ("Boletas BD actualizadas", str(stats.get("db_boletas_actualizadas", 0))),
        ],
    )
    ui.log(f"ARCHIVOS GENERADOS: {ruta_salida}", level="info")
    ui.log(f"ARCHIVOS GENERADOS: {ruta_bd_docentes}", level="info")
    return df_resultado, stats
