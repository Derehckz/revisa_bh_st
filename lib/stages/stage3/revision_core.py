"""Núcleo etapa 3 — validación recepción PDF/XML vs Solicitud."""
from __future__ import annotations

import math
import os
import re
import pandas as pd
import xml.etree.ElementTree as ET
import logging
from datetime import datetime

import config
import utils
from domain import glosa as domain_glosa
from domain import rut as domain_rut
from domain.cells import texto_celda
from interaction.port import InteractionPort

RAIZ = config.RAIZ
PREFIJO = config.PREFIJO


def generar_reporte_texto(df):

    total = len(df)
    recibidos = df['Estado_Recepcion'].fillna('').astype(str).str.strip().str.upper().isin(['RECIBIDO', 'RECIBIDO CON ERROR']).sum()
    porcentaje = (recibidos / total * 100) if total > 0 else 0

    resumen = df.groupby(['Estado_Recepcion', 'Observaciones']).size().reset_index(name='Cantidad')

    def fit_text(texto, ancho):
        texto = str(texto)
        if len(texto) > ancho:
            return texto[:ancho-3] + "..."
        return texto.ljust(ancho)

    lineas = []
    lineas.append("╔" + "═"*100 + "╗")
    lineas.append("║" + fit_text("Reporte Detallado de Validación de Recepción", 100).center(100) + "║")
    lineas.append("║" + fit_text(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), 100).center(100) + "║")
    lineas.append("╚" + "═"*100 + "╝")

    lineas.append(f"Total registros analizados: {total}")
    lineas.append(f"Total recibidos (OK + con error): {recibidos} ({porcentaje:.2f}%)")
    lineas.append("─"*104)

    # Resumen agrupado
    lineas.append(f"{fit_text('Estado',20)} │ {fit_text('Observación',50)} │ {'Cantidad':>8}")
    lineas.append("─"*104)
    for _, fila in resumen.iterrows():
        estado = fila['Estado_Recepcion']
        obs = fila['Observaciones']
        cant = fila['Cantidad']
        lineas.append(f"{fit_text(estado,20)} │ {fit_text(obs,50)} │ {str(cant).rjust(8)}")
    lineas.append("─"*104)

    # Separar OK y errores
    df_ok = df[df['Estado_Recepcion'].fillna('').astype(str).str.strip().str.upper() == 'RECIBIDO']
    df_err = df[df['Estado_Recepcion'].fillna('').astype(str).str.strip().str.upper() != 'RECIBIDO']


    # Definición columnas comunes para ambos listados
    headers = [
        ('RUT', 15),
        ('Nombre Docente', 25),
        ('Nombre / Razón', 30),
        ('Estado', 15),
        ('Observaciones', 50),
    ]

    def header_line():
        return " │ ".join(fit_text(name, width) for name, width in headers)

    def separator_line():
        return "─" * (sum(width for _, width in headers) + 3 * (len(headers) -1))

    # Listado OK
    lineas.append("\nRegistros OK (RECIBIDO):")
    lineas.append(header_line())
    lineas.append(separator_line())
    for _, fila in df_ok.iterrows():
        rut = fila.get('RUT_SIN_DV', '')
        nombre_docente = fila.get('NAME', '')
        nombre_razon = fila.get('RUT RAZON', '')
        estado = fila.get('Estado_Recepcion', 'RECIBIDO')
        obs = fila.get('Observaciones', 'OK')
        lineas.append(
            " │ ".join([
                fit_text(rut, 15),
                fit_text(nombre_docente, 25),
                fit_text(nombre_razon, 30),
                fit_text(estado, 15),
                fit_text(obs, 50)
            ])
        )

    # Listado Pendientes / Errores
    lineas.append("\nRegistros Pendientes / Con Error:")
    lineas.append(header_line())
    lineas.append(separator_line())
    for _, fila in df_err.iterrows():
        rut = fila.get('RUT_SIN_DV', '')
        nombre_docente = fila.get('NAME', '')
        nombre_razon = fila.get('RUT RAZON', '')
        estado = fila.get('Estado_Recepcion', '')
        obs = fila.get('Observaciones', '')
        descartes = fila.get('Observacion_Descartes', '')
        if descartes:
            obs = f"{obs} | Descartes: {descartes}"
        lineas.append(
            " │ ".join([
                fit_text(rut, 15),
                fit_text(nombre_docente, 25),
                fit_text(nombre_razon, 30),
                fit_text(estado, 15),
                fit_text(obs, 50)
            ])
        )

    return "\n".join(lineas)


# Funciones originales de extracción y comparación

def extraer_datos_xml(ruta_xml):
    try:
        tree = ET.parse(ruta_xml)
        root = tree.getroot()

        rutEmisor_elem = utils.find_element_ignore_ns(root, 'rutEmisor')
        rutReceptor_elem = utils.find_element_ignore_ns(root, 'rutReceptor')
        dvReceptor_elem = utils.find_element_ignore_ns(root, 'dvReceptor')
        totalHonorarios_elem = utils.find_element_ignore_ns(root, 'totalHonorarios')
        descripcionLinea_elem = utils.find_element_ignore_ns(root, 'descripcionLinea')

        th_raw = totalHonorarios_elem.text.strip() if totalHonorarios_elem is not None and totalHonorarios_elem.text else ""
        try:
            total_h = float(th_raw) if th_raw not in ("", None) else None
        except (TypeError, ValueError):
            total_h = None
        return {
            'rutEmisor': rutEmisor_elem.text.strip() if rutEmisor_elem is not None else '',
            'rutReceptor': rutReceptor_elem.text.strip() if rutReceptor_elem is not None else '',
            'dvReceptor': dvReceptor_elem.text.strip() if dvReceptor_elem is not None else '',
            'totalHonorarios': total_h,
            'descripcionLinea': descripcionLinea_elem.text.strip() if descripcionLinea_elem is not None else '',
        }
    except (ET.ParseError, OSError, ValueError, TypeError) as e:
        return {'error': f'Error leyendo XML: {e}'}


def normalizar_rut_con_dv(rut):
    # Delegar a utils para normalización consistente
    return utils.normalizar_rut_con_dv(rut)


def separar_rut_dv(rut_completo):
    return domain_rut.separar(rut_completo)


def monto_excel_fila(valor) -> float | None:
    """CUS_TOT_HON como número; None si está vacío, es NaN o no es numérico."""
    try:
        monto = float(valor)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(monto) else monto


def montos_coinciden(monto_excel: float | None, monto_xml: float | None, margen: float = 1) -> bool:
    """Sin monto en la fila o en el XML nunca hay coincidencia."""
    if monto_excel is None or monto_xml is None:
        return False
    return abs(monto_excel - monto_xml) <= margen


def _rut_variantes_prefijo_archivo(rut_cualquier_formato: str) -> list[str]:
    """Cuerpos posibles para el prefijo bhe_<RUT>-NNN en disco (ver `domain.rut`)."""
    return domain_rut.variantes_prefijo_archivo(rut_cualquier_formato)


def comparar_datos(excel_fila, datos_xml):
    obs = []
    rut_sin_dv = normalizar_rut_con_dv(excel_fila.get('RUT_SIN_DV'))
    if normalizar_rut_con_dv(datos_xml.get('rutEmisor')) != rut_sin_dv:
        obs.append(f"rutEmisor XML ({datos_xml.get('rutEmisor')}) distinto a RUT_SIN_DV Excel ({excel_fila.get('RUT_SIN_DV')})")

    rut_razon = normalizar_rut_con_dv(excel_fila.get('RUT RAZON'))
    rut_receptor = normalizar_rut_con_dv(datos_xml.get('rutReceptor','') + datos_xml.get('dvReceptor',''))
    if separar_rut_dv(rut_receptor)[0] != separar_rut_dv(rut_razon)[0]:
        obs.append(f"rutReceptor XML ({rut_receptor}) distinto a RUT RAZON Excel ({excel_fila.get('RUT RAZON')})")

    monto_excel = monto_excel_fila(excel_fila.get('CUS_TOT_HON'))
    monto_xml = datos_xml.get('totalHonorarios')
    if not montos_coinciden(monto_excel, monto_xml):
        obs.append(f"totalHonorarios XML ({monto_xml}) distinto a CUS_TOT_HON Excel ({monto_excel})")

    glosa_xml = datos_xml.get("descripcionLinea", "")
    if glosa_xml and not glosas_coinciden(excel_fila.get("GLOSA", ""), glosa_xml):
        obs.append("glosa distinta entre solicitud y XML")

    return obs


def extraer_sufijo_archivo(nombre_archivo):
    # Extrae el sufijo numérico del archivo, ej: "bhe_6717063-118.pdf" / "bhe_6717063_118.xml"
    base = os.path.splitext(nombre_archivo)[0]
    m = re.search(r"[-_](\d+)$", base)
    if m:
        return m.group(1)
    return None


es_provisionado = domain_glosa.es_provisionado
normalizar_glosa = domain_glosa.normalizar
normalizar_glosa_compacta = domain_glosa.normalizar_compacta
clasificar_coincidencia_glosa = domain_glosa.clasificar_coincidencia
glosas_coinciden = domain_glosa.coinciden
_texto_celda = texto_celda


def glosa_xml_de_fila(fila, ruta_carpeta: str | None = None) -> str:
    """Obtiene la glosa del XML asignado (columna del paso 4 o lectura directa)."""
    glosa_xml = _texto_celda(fila.get("descripcionLinea_XML", ""))
    if glosa_xml:
        return glosa_xml
    archivo = _texto_celda(fila.get("archivo_xml", ""))
    if not archivo or not ruta_carpeta:
        return ""
    datos = extraer_datos_xml(os.path.join(ruta_carpeta, archivo))
    if "error" in datos:
        return ""
    return _texto_celda(datos.get("descripcionLinea", ""))


def glosa_recibida_es_valida(fila, ruta_carpeta: str | None = None) -> bool:
    glosa_xml = glosa_xml_de_fila(fila, ruta_carpeta)
    if not glosa_xml:
        return True
    return glosas_coinciden(fila.get("GLOSA", ""), glosa_xml)


def auditar_glosas_recibidas(df, ruta_carpeta: str, ui: InteractionPort) -> int:
    """Revalida filas RECIBIDO: glosa distinta → RECIBIDO CON ERROR."""
    corregidas = 0
    for idx, fila in df.iterrows():
        estado = str(fila.get("Estado_Recepcion", "") or "").strip().upper()
        if estado != "RECIBIDO":
            continue
        glosa_xml = glosa_xml_de_fila(fila, ruta_carpeta)
        if not glosa_xml:
            continue
        if glosas_coinciden(fila.get("GLOSA", ""), glosa_xml):
            continue
        glosa_pedida = str(fila.get("GLOSA", "") or "").strip()
        df.at[idx, "Estado_Recepcion"] = "RECIBIDO CON ERROR"
        df.at[idx, "Observaciones"] = (
            "Glosa de la boleta no coincide con la solicitada "
            f"(pedida: «{glosa_pedida}»; en boleta: «{glosa_xml}»)"
        )
        df.at[idx, "Observacion_Descartes"] = ""
        corregidas += 1
        logging.warning(
            f"Fila {idx + 1}: glosa distinta; RECIBIDO → RECIBIDO CON ERROR "
            f"(pedida={glosa_pedida!r}, xml={glosa_xml!r})"
        )
    if corregidas:
        ui.log(
            f"Auditoría de glosa: {corregidas} fila(s) pasaron a RECIBIDO CON ERROR "
            "(la boleta no trae la glosa exacta pedida).",
            level="warning",
        )
    return corregidas


def _registrar_descarte(descartes: list[str], archivo: str, motivo: str) -> None:
    descartes.append(f"{archivo}: {motivo}")


def _observacion_sin_match(descartes: list[str], fila) -> str:
    from stages.docente_mensajes import observacion_principal_docente

    return observacion_principal_docente(descartes, fila)


def _formatear_descartes_docente(descartes: list[str], fila) -> str:
    """Guarda en Excel un detalle legible (también sale en correo / Avance)."""
    from stages.docente_mensajes import detalle_descartes_docente

    return detalle_descartes_docente(descartes, fila).replace("\n", " ")


def _ordenar_candidatos_xml_para_fila(
    xml_todos: list[str],
    variants_pref: list[str],
    monto_excel: float | None,
    rut_razon: str,
    ruta_carpeta: str,
) -> list[str]:
    """Prioriza boletas con monto y RUT razón compatibles con la fila actual."""
    rut_razon_cuerpo = separar_rut_dv(rut_razon)[0]
    candidatos: list[tuple[int, str]] = []

    for archivo_xml in xml_todos:
        low_xml = archivo_xml.lower()
        if not any(low_xml.startswith(f"{PREFIJO}{v}") for v in variants_pref):
            continue

        score = 0
        if extraer_sufijo_archivo(archivo_xml) is None:
            score -= 20
        else:
            datos_xml = extraer_datos_xml(os.path.join(ruta_carpeta, archivo_xml))
            if "error" not in datos_xml:
                monto_xml = datos_xml.get("totalHonorarios")
                if montos_coinciden(monto_excel, monto_xml):
                    score += 100
                rut_receptor_xml = normalizar_rut_con_dv(
                    datos_xml.get("rutReceptor", "") + datos_xml.get("dvReceptor", "")
                )
                if separar_rut_dv(rut_receptor_xml)[0] == rut_razon_cuerpo:
                    score += 50

        candidatos.append((score, archivo_xml))

    candidatos.sort(key=lambda item: (-item[0], item[1]))
    return [archivo for _, archivo in candidatos]

def _filas_resumen(df) -> list[tuple[str, str]]:
    resumen = df.groupby(["Estado_Recepcion", "Observaciones"]).size().reset_index(name="Cantidad")
    rows: list[tuple[str, str]] = []
    for _, fila in resumen.iterrows():
        rows.append(
            (
                str(fila["Estado_Recepcion"]),
                f"{fila['Observaciones']} ({fila['Cantidad']})",
            )
        )
    return rows


def procesar_filas(df, ruta_carpeta, ui: InteractionPort) -> tuple[pd.DataFrame, dict]:
    df = df.copy()

    columnas_str = ['Estado_Recepcion', 'Observaciones', 'Observacion_Descartes', 'archivo_xml']
    for col in columnas_str:
        if col not in df.columns:
            df[col] = ''
        df[col] = df[col].fillna('').astype(str)

    xml_usados = set()
    archivos = os.listdir(ruta_carpeta)
    patron_xml = re.compile(rf"^{PREFIJO}.*\.xml$", re.IGNORECASE)
    xml_todos = [f for f in archivos if patron_xml.match(f)]

    total = len(df)
    revis_ini = df['Estado_Recepcion'].fillna('').astype(str).str.strip().str.upper().isin(['RECIBIDO','RECIBIDO CON ERROR']).sum()

    df['__provisionado__'] = df['GLOSA'].astype(str).str.lower().str.contains("provisionado")
    df.sort_values(by=['RUT_SIN_DV', 'CUS_TOT_HON', '__provisionado__'], ascending=[True, True, False], inplace=True)

    pos = 0
    for idx, fila in df.iterrows():
        pos += 1
        ui.progress(pos, total, label="Validando filas")

        if pd.isna(fila.get('RUT_SIN_DV')) or pd.isna(fila.get('RUT RAZON')):
            df.at[idx,'Estado_Recepcion'] = 'NO RECIBIDO'
            df.at[idx,'Observaciones'] = 'RUT vacío'
            df.at[idx,'Observacion_Descartes'] = ''
            df.at[idx,'archivo_xml'] = ''
            logging.warning(f"Fila {idx+1}: RUT vacío. Estado: NO RECIBIDO.")
            continue

        rut_sin_dv = normalizar_rut_con_dv(fila['RUT_SIN_DV'])
        rut_razon = normalizar_rut_con_dv(fila['RUT RAZON'])
        monto_excel = monto_excel_fila(fila.get('CUS_TOT_HON'))
        variants_pref = _rut_variantes_prefijo_archivo(fila['RUT_SIN_DV'])
        if 'EMPLID' in df.columns and fila.get('EMPLID') is not None and not pd.isna(fila.get('EMPLID')):
            variants_pref = list(
                dict.fromkeys(variants_pref + _rut_variantes_prefijo_archivo(str(fila.get('EMPLID'))))
            )

        datos_validos = None
        archivo_xml_valido = None
        xml_existente_con_fallo_institucion = False
        descartes: list[str] = []
        candidatos_xml = _ordenar_candidatos_xml_para_fila(
            xml_todos,
            variants_pref,
            monto_excel,
            rut_razon,
            ruta_carpeta,
        )

        # Buscar XML válido primero
        for archivo_xml in candidatos_xml:
            if archivo_xml in xml_usados:
                _registrar_descarte(
                    descartes,
                    archivo_xml,
                    "corresponde a otra línea del mismo docente (ya asignada)",
                )
                continue

            sufijo_xml = extraer_sufijo_archivo(archivo_xml)
            if sufijo_xml is None:
                _registrar_descarte(
                    descartes,
                    archivo_xml,
                    "nombre de archivo sin sufijo numérico válido",
                )
                continue

            datos_xml = extraer_datos_xml(os.path.join(ruta_carpeta, archivo_xml))
            if 'error' in datos_xml:
                _registrar_descarte(descartes, archivo_xml, datos_xml["error"])
                continue

            monto_xml = datos_xml.get('totalHonorarios')
            if not montos_coinciden(monto_excel, monto_xml):
                _registrar_descarte(
                    descartes,
                    archivo_xml,
                    f"monto XML ({monto_xml}) distinto al monto de esta línea ({monto_excel})",
                )
                continue

            rut_emisor_xml = normalizar_rut_con_dv(datos_xml.get('rutEmisor'))
            rut_receptor_xml = normalizar_rut_con_dv(datos_xml.get('rutReceptor','') + datos_xml.get('dvReceptor',''))

            if rut_emisor_xml != rut_sin_dv:
                xml_existente_con_fallo_institucion = True
                _registrar_descarte(
                    descartes,
                    archivo_xml,
                    f"RUT emisor XML ({datos_xml.get('rutEmisor')}) distinto al docente ({fila.get('RUT_SIN_DV')})",
                )
                continue

            if separar_rut_dv(rut_receptor_xml)[0] != separar_rut_dv(rut_razon)[0]:
                _registrar_descarte(
                    descartes,
                    archivo_xml,
                    f"RUT receptor XML ({rut_receptor_xml}) distinto al RUT razón de esta línea ({fila.get('RUT RAZON')})",
                )
                continue

            nombre_pdf_esperado = archivo_xml[:-4] + '.pdf'
            if not os.path.isfile(os.path.join(ruta_carpeta, nombre_pdf_esperado)):
                _registrar_descarte(
                    descartes,
                    archivo_xml,
                    f"falta PDF pareado ({nombre_pdf_esperado})",
                )
                continue

            descripcion_xml = datos_xml.get("descripcionLinea", "")
            glosa_excel = str(fila.get("GLOSA", ""))

            if not glosas_coinciden(glosa_excel, descripcion_xml):
                glosa_boleta = _texto_celda(descripcion_xml).replace(";", ",")
                en_boleta = f" (boleta: «{glosa_boleta}»)" if glosa_boleta else ""
                if es_provisionado(glosa_excel) != es_provisionado(descripcion_xml):
                    motivo_glosa = f"glosa/provisión inconsistente entre solicitud y XML{en_boleta}"
                else:
                    motivo_glosa = f"glosa distinta entre solicitud y XML{en_boleta}"
                _registrar_descarte(descartes, archivo_xml, motivo_glosa)
                continue

            datos_validos = datos_xml
            archivo_xml_valido = archivo_xml
            break

        # Si no hay XML válido, revisar PDF sin XML asociado
        if datos_validos is None:
            estado = ""
            obs_text = ""

            if xml_existente_con_fallo_institucion:
                estado = "RECIBIDO CON ERROR"
                obs_text = "XML existe pero institución de emisión incorrecta o inconsistente"
                logging.error(f"Fila {idx+1}: {obs_text}.")
            else:
                pdf_sin_xml = False
                bases_con_xml = {os.path.splitext(xml_name)[0] for xml_name in archivos if xml_name.lower().endswith(".xml") and xml_name.lower().startswith(PREFIJO)}

                for f in archivos:
                    low_pdf = f.lower()
                    if not low_pdf.endswith('.pdf'):
                        continue
                    if not any(low_pdf.startswith(f"{PREFIJO}{v}") for v in variants_pref):
                        continue
                    base_pdf = os.path.splitext(f)[0]
                    if base_pdf in bases_con_xml:
                        continue

                    pdf_sin_xml = True
                    _registrar_descarte(
                        descartes,
                        f,
                        "PDF sin XML asociado en la carpeta del mes",
                    )
                    break

                if pdf_sin_xml:
                    estado = "RECIBIDO CON ERROR"
                    obs_text = "PDF existe para monto esperado, pero no tiene XML asociado"
                    logging.warning(f"Fila {idx+1}: {obs_text}.")
                else:
                    estado = "NO RECIBIDO"
                    obs_text = _observacion_sin_match(descartes, fila)
                    logging.error(f"Fila {idx+1}: {obs_text}.")

            df.at[idx,'Estado_Recepcion'] = estado
            df.at[idx,'Observaciones'] = obs_text
            # Detalle en lenguaje del docente (correo paso 5 + Avance)
            df.at[idx,'Observacion_Descartes'] = (
                _formatear_descartes_docente(descartes, fila) if descartes else ""
            )
            df.at[idx,'archivo_xml'] = ''
            continue

        # Si hay XML válido
        xml_usados.add(archivo_xml_valido)
        obs = comparar_datos(fila, datos_validos)
        if not obs:
            df.at[idx,'Estado_Recepcion'] = 'RECIBIDO'
            df.at[idx,'archivo_xml'] = archivo_xml_valido
            if es_provisionado(fila.get('GLOSA', '')):
                df.at[idx,'Observaciones'] = 'OK; OJO ES PROVISIONADO'
            else:
                df.at[idx,'Observaciones'] = 'OK'
            df.at[idx,'Observacion_Descartes'] = ''
            logging.info(f"Fila {idx+1}: Datos correctos. Estado: RECIBIDO.")
        else:
            df.at[idx,'Estado_Recepcion'] = 'RECIBIDO CON ERROR'
            df.at[idx,'archivo_xml'] = archivo_xml_valido
            df.at[idx,'Observaciones'] = '; '.join(obs)
            df.at[idx,'Observacion_Descartes'] = ''
            logging.warning(f"Fila {idx+1}: Observaciones: {'; '.join(obs)}")

    glosa_corregidas = auditar_glosas_recibidas(df, ruta_carpeta, ui)

    df.drop(columns='__provisionado__', inplace=True)
    revis_fin = int(
        df["Estado_Recepcion"]
        .str.strip()
        .str.upper()
        .isin(["RECIBIDO", "RECIBIDO CON ERROR"])
        .sum()
    )

    rows = _filas_resumen(df)
    rows.extend(
        [
            ("Revisados al inicio", str(revis_ini)),
            ("Revisados al final", str(revis_fin)),
            ("Total filas", str(total)),
        ]
    )
    ui.table("Resumen recepción", rows)
    logging.info(f"Resumen - inicio: {revis_ini}, final: {revis_fin}, total: {total}")
    ui.log("Validación de filas completada.", level="success")

    stats = {
        "revis_ini": int(revis_ini),
        "revis_fin": int(revis_fin),
        "total": int(total),
        "glosa_corregidas": int(glosa_corregidas),
    }
    ui.emit("analysis.complete", stats)
    return df, stats


def guardar_excel(df, ruta_excel, hoja, ui: InteractionPort) -> bool:
    try:
        hojas = pd.read_excel(ruta_excel, sheet_name=None, engine='openpyxl')
        hojas[hoja] = df

        def _writer(tmp_path):
            with pd.ExcelWriter(tmp_path, engine='openpyxl', mode='w') as writer:
                for nombre_hoja, df_hoja in hojas.items():
                    df_hoja.to_excel(writer, index=False, sheet_name=nombre_hoja)

        utils.atomic_excel_write(ruta_excel, _writer)
        ui.log(f"Excel guardado: {ruta_excel}", level="success")
        return True
    except (OSError, IOError) as e:
        ui.log(f"Error guardando Excel: {e}", level="error")
        return False
