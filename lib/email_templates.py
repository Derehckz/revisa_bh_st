import config


def _safe_str(value):
    if value is None:
        return ""
    try:
        if isinstance(value, float) and value != value:
            return ""
    except Exception:
        pass
    return str(value)


def _format_monto(valor, simbolo="$"):
    if valor is None:
        return "N/A"
    try:
        # Soporta montos con miles/decimales en formato local.
        if isinstance(valor, str):
            monto = valor.strip().replace("$", "").replace(" ", "")
            if "," in monto and "." in monto:
                # Determina separador decimal por la última aparición.
                if monto.rfind(",") > monto.rfind("."):
                    # 1.234,56 -> 1234.56
                    monto = monto.replace(".", "").replace(",", ".")
                else:
                    # 1,234.56 -> 1234.56
                    monto = monto.replace(",", "")
            elif "," in monto:
                parts = monto.split(",")
                # 206,000 -> miles; 206,5 -> decimal
                if len(parts) > 1 and all(p.isdigit() for p in parts) and all(len(p) == 3 for p in parts[1:]):
                    monto = "".join(parts)
                else:
                    monto = monto.replace(",", ".")
            elif "." in monto:
                parts = monto.split(".")
                # 206.000 -> miles
                if len(parts) > 1 and all(p.isdigit() for p in parts) and all(len(p) == 3 for p in parts[1:]):
                    monto = "".join(parts)
            valor = monto
        return f"{simbolo}{float(valor):,.0f}".replace(",", ".")
    except (TypeError, ValueError):
        return str(valor)


def _xml_destinos_html() -> str:
    email_2 = config.EMAIL_XML_2.strip()
    if email_2:
        return f"<strong>{config.EMAIL_XML_1}</strong><br><strong>{email_2}</strong>"
    return f"<strong>{config.EMAIL_XML_1}</strong>"


def generar_asunto_solicitud(tipo: str, mes: str, año: int, rut_docente: str, nombre_completo: str) -> str:
    tipo_texto = "Solicitud Boleta Honorarios" if tipo == "original" else "Recordatorio: Solicitud Boleta Honorarios"
    return f"{tipo_texto} {mes} {año} - {rut_docente}-{nombre_completo}"


def plazo_por_tipo(
    tipo: str,
    *,
    fecha_limite_recepcion: str | None = None,
    horario_recepcion: str | None = None,
    fecha_limite_recordatorio: str | None = None,
    horario_recordatorio: str | None = None,
) -> tuple[str, str]:
    """Plazos explícitos (preferidos) o fallback a config global."""
    def _plazo(value: str) -> str:
        return " ".join(str(value or "").split())

    if tipo == "original":
        return (
            _plazo(fecha_limite_recepcion or config.ULT_FECHA_RECEPCION),
            _plazo(horario_recepcion or config.HORARIO_RECEPCION),
        )
    return (
        _plazo(fecha_limite_recordatorio or config.ULT_FECHA_RECORDATORIO),
        _plazo(horario_recordatorio or config.HORARIO_RECORDATORIO),
    )


def generar_cuerpo_solicitud(
    tipo: str,
    nombre_completo: str,
    rut_docente: str,
    rut_razon: str,
    razon_social: str,
    direccion_razon: str,
    glosa: str,
    monto: float | int | str,
    email_dp: str,
    mes: str,
    año: int,
    *,
    fecha_limite_recepcion: str | None = None,
    horario_recepcion: str | None = None,
    fecha_limite_recordatorio: str | None = None,
    horario_recordatorio: str | None = None,
) -> str:
    fecha_limite, horario_limite = plazo_por_tipo(
        tipo,
        fecha_limite_recepcion=fecha_limite_recepcion,
        horario_recepcion=horario_recepcion,
        fecha_limite_recordatorio=fecha_limite_recordatorio,
        horario_recordatorio=horario_recordatorio,
    )
    import plazo_correo

    plazo_texto = plazo_correo.plazo_escrito(fecha_limite, horario_limite) or (
        f"{fecha_limite} a las {horario_limite}"
    )
    titulo = "📄 Solicitud de Boleta de Honorarios"
    titulo_color = "#2E8B57"
    subtitulo = f"Proceso iniciado para {mes.capitalize()} {año}"
    estado_banner = "#e8f5e8"
    estado_banner_title = "📋 Instrucciones"
    motivo_texto = (
        f"Junto con saludar cordialmente, Le informamos que se ha iniciado el proceso de emisión de boletas de honorarios correspondientes al mes de <strong>{mes.capitalize()}</strong>. "
        f"Las boletas serán recepcionadas <strong>hasta el {plazo_texto}</strong> (plazo impostergable)."
    )
    if tipo != "original":
        titulo = "⏰ Recordatorio: Boleta de Honorarios"
        titulo_color = "#dc3545"
        subtitulo = f"Pendiente de envío para {mes.capitalize()} {año}"
        motivo_texto = (
            f"Hasta la fecha no hemos recibido la Boleta de Honorarios en formato XML y PDF correspondiente al mes de <strong>{mes.capitalize()}</strong>. "
            f"Le solicitamos enviar la documentación <strong>hasta el {plazo_texto}</strong> (plazo impostergable)."
        )

    lista_xml = _xml_destinos_html()
    monto_formateado = _format_monto(monto)
    email_dp = _safe_str(email_dp) or "(sin correo de director(a) registrado)"

    return f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; background-color: #f9f9f9; border-radius: 10px;">
        <div style="text-align: center; margin-bottom: 20px;">
            <h1 style="color: {titulo_color}; margin: 0;">{titulo}</h1>
            <p style="color: #666; font-size: 16px; margin: 5px 0;">{subtitulo}</p>
        </div>

        <div style="background-color: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
            <p style="font-size: 18px; color: #333; margin-bottom: 15px;">
                <b>Estimado(a) Sr(a). {nombre_completo}:</b>
            </p>

            <p style="font-size: 16px; line-height: 1.6; color: #555;">
                {motivo_texto}
            </p>

            <div style="background-color: {estado_banner}; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #2E8B57;">
                <h3 style="color: #2E8B57; margin: 0 0 10px 0;">{estado_banner_title}</h3>
                <ol style="margin: 0; padding-left: 20px;">
                    <li>Emitir la boleta desde el portal del SII al correo: <strong>{config.EMAIL_CONTABILIDAD}</strong></li>
                    <li>Enviar copia de la boleta generada (en formato XML y PDF) a:<br>{lista_xml}</li>
                    <li>Respetar exactamente el <strong>RUT</strong>, <strong>dirección</strong>, <strong>glosa</strong> y <strong>monto</strong> indicados más abajo.</li>
                    <li>No modificar el nombre de los archivos adjuntos. Ejemplo: <code>bhe_11111111-1.pdf</code> o <code>.xml</code></li>
                </ol>
            </div>

            <div style="background-color: #f8d7da; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #dc3545;">
                <h3 style="color: #721c24; margin: 0 0 10px 0;">⚠️ Importante</h3>
                <p style="margin: 0; color: #721c24;">
                    Si no se envía la copia XML de la boleta tanto a <strong>{config.EMAIL_CONTABILIDAD}</strong> como a <strong>{config.EMAIL_XML_1}</strong>, <strong>el documento no será considerado para pago</strong> en los plazos establecidos.
                </p>
            </div>

            <div style="background-color: #d1ecf1; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #17a2b8;">
                <h3 style="color: #0c5460; margin: 0 0 10px 0;">📄 Detalle del Docente</h3>
                <ul style="list-style: none; padding: 0; margin: 0;">
                    <li style="margin-bottom: 8px;"><strong>🆔 RUT:</strong> {rut_docente}</li>
                    <li style="margin-bottom: 8px;"><strong>👤 Nombre:</strong> {nombre_completo}</li>
                </ul>
            </div>

            <div style="background-color: #d1ecf1; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #17a2b8;">
                <h3 style="color: #0c5460; margin: 0 0 10px 0;">💼 Datos para la emisión de la boleta</h3>
                <ul style="list-style: none; padding: 0; margin: 0;">
                    <li style="margin-bottom: 8px;"><strong>🆔 RUT:</strong> {rut_razon}</li>
                    <li style="margin-bottom: 8px;"><strong>🏢 Razón Social:</strong> {razon_social}</li>
                    <li style="margin-bottom: 8px;"><strong>📍 Dirección:</strong> {direccion_razon}</li>
                    <li style="margin-bottom: 8px;"><strong>📝 Glosa:</strong> {glosa}</li>
                    <li style="margin-bottom: 8px;"><strong>💰 Monto:</strong> {monto_formateado}.-</li>
                </ul>
            </div>

            <p style="font-size: 16px; line-height: 1.6; color: #555;">
                La boleta debe ser emitida únicamente con los datos indicados. Cualquier diferencia podría generar el rechazo del documento.
            </p>

            <p style="font-size: 16px; line-height: 1.6; color: #555;">
                Ante dudas sobre el detalle de su pago, puede contactar a su director(a) de programa al correo: <strong>{email_dp}</strong>
            </p>

            <div style="text-align: center; margin-top: 30px;">
                <p style="font-size: 16px; color: #666; margin-bottom: 10px;">
                    💼 <strong>Equipo de Contabilidad</strong>
                </p>
                <p style="font-size: 14px; color: #999;">
                    Quedamos atentos a su envío 📤
                </p>
            </div>
        </div>

        <div style="text-align: center; font-size: 12px; color: #999; margin-top: 20px;">
            <p>Este es un mensaje automático generado por el sistema de solicitudes.</p>
            <p>Por favor, no responda directamente a este correo si no es necesario.</p>
        </div>
    </div>
    """


def generar_asunto_recepcion(numero_boleta: str, *, provisionado: bool = False) -> str:
    base = f"Confirmación de recepción de boleta n°{numero_boleta}"
    if provisionado:
        return f"✅ {base} (provisión — sujeta a Contabilidad)"
    return f"✅ {base} (revisión técnica)"


def generar_asunto_recepcion_problema(*, mes: str, año: str | int, numero_boleta: str | None = None) -> str:
    boleta = (str(numero_boleta or "").strip())
    if boleta and boleta.upper() not in {"N/A", "NAN", "NONE"}:
        return (
            f"⚠️ Observación: Boleta de Honorarios {mes} {año} — "
            f"requiere corrección (boleta n°{boleta})"
        )
    return f"⚠️ Observación: Boleta de Honorarios {mes} {año} — requiere corrección y reenvío"


def generar_cuerpo_recepcion(
    nombre: str,
    numero_boleta: str,
    rut: str,
    rut_emisor: str,
    monto: float | int | str,
    *,
    provisionado: bool = False,
) -> str:
    monto_texto = _format_monto(monto)
    if provisionado:
        titulo = "Boleta de provisión recibida (revisión técnica)"
        intro = (
            "Hemos recibido y validado técnicamente su <strong>Boleta de Honorarios (PROVISIONADO)</strong>: "
            "coincide con lo solicitado (monto, glosa y razón social). "
            "Queda <strong>sujeta a la validación de Contabilidad</strong> antes del cierre del período; "
            "si Contabilidad observa diferencias, le pediremos anular y reemitir."
        )
        bullets = """
                    <li>Esto confirma recepción técnica según la solicitud, no el cierre contable del mes.</li>
                    <li>Contabilidad revisará el informe final (normales y provisionados).</li>
                    <li>Si hay que rectificar, le enviaremos un correo de observación con el monto correcto.</li>
        """
    else:
        titulo = "Boleta recibida (revisión técnica)"
        intro = (
            "Hemos recibido y validado técnicamente su <strong>Boleta de Honorarios</strong>: "
            "coincide con lo solicitado (monto, glosa y razón social). "
            "El documento entra al proceso del período; Contabilidad valida el informe consolidado antes del cierre."
        )
        bullets = """
                    <li>Esto confirma que la boleta calza con la solicitud, no un pago ya autorizado.</li>
                    <li>El pago se informa después, según el calendario institucional (paso de pagos).</li>
                    <li>Si Contabilidad detecta un problema en el informe, podríamos pedirle una corrección.</li>
        """
    return f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; background-color: #f9f9f9; border-radius: 10px;">
        <div style="text-align: center; margin-bottom: 20px;">
            <h1 style="color: #2E8B57; margin: 0;">✅ {titulo}</h1>
            <p style="color: #666; font-size: 16px; margin: 5px 0;">Validación operativa frente a la solicitud del mes</p>
        </div>

        <div style="background-color: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
            <p style="font-size: 18px; color: #333; margin-bottom: 15px;">
                <b>Estimado(a) {nombre}:</b>
            </p>

            <p style="font-size: 16px; line-height: 1.6; color: #555;">
                {intro}
            </p>

            <div style="background-color: #e8f5e8; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #2E8B57;">
                <h3 style="color: #2E8B57; margin: 0 0 10px 0;">📋 Detalles de su Boleta</h3>
                <ul style="list-style: none; padding: 0; margin: 0;">
                    <li style="margin-bottom: 8px;"><strong>🆔 RUT Receptor:</strong> {rut}</li>
                    <li style="margin-bottom: 8px;"><strong>📄 Número de Boleta:</strong> {numero_boleta}</li>
                    <li style="margin-bottom: 8px;"><strong>👤 Nombre Receptor:</strong> {nombre}</li>
                    <li style="margin-bottom: 8px;"><strong>🏢 RUT Emisor:</strong> {rut_emisor}</li>
                    <li style="margin-bottom: 8px;"><strong>💰 Monto Total:</strong> {monto_texto}</li>
                </ul>
            </div>

            <div style="background-color: #fff3cd; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #ffc107;">
                <h3 style="color: #856404; margin: 0 0 10px 0;">ℹ️ Qué significa este correo</h3>
                <ul style="margin: 0; padding-left: 20px; color: #856404;">
                    {bullets}
                    <li>Ante dudas, puede responder este correo.</li>
                </ul>
            </div>

            <div style="text-align: center; margin-top: 30px;">
                <p style="font-size: 16px; color: #666; margin-bottom: 10px;">
                    <strong>Equipo de Convenio Los Lagos</strong>
                </p>
                <p style="font-size: 14px; color: #999;">
                    Gracias por su colaboración y puntualidad en el envío de documentos.
                </p>
            </div>
        </div>

        <div style="text-align: center; font-size: 12px; color: #999; margin-top: 20px;">
            <p>Este es un mensaje automático generado por el sistema de procesamiento de boletas.</p>
            <p>Por favor, no responda directamente a este correo si no es necesario.</p>
        </div>
    </div>
    """


def generar_cuerpo_recepcion_problema(
    *,
    nombre: str,
    mes: str,
    año: str | int,
    problema: str,
    detalle_descartes: str = "",
    monto_esperado: float | int | str | None = None,
    rut_razon: str = "",
    numero_boleta: str = "",
    emplid: str = "",
    glosa: str = "",
    comparacion: list[dict] | None = None,
) -> str:
    """Aviso cuando llegó BH con error o no hizo match con la solicitud."""
    from html import escape as _esc

    comparacion_block = ""
    if comparacion:
        filas = []
        for item in comparacion:
            filas.append(
                f"""
                <div style="margin: 0 0 14px 0;">
                    <p style="margin: 0 0 6px 0; font-size: 15px; color: #0c5460;"><strong>{_esc(str(item.get("campo", "")))}</strong></p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
                        <tr>
                            <td style="padding: 6px 8px; width: 38%; background: #f8d7da; color: #721c24; vertical-align: top;"><strong>Lo que usted envió</strong></td>
                            <td style="padding: 6px 8px; background: #fdf0f1; color: #721c24;">{_esc(str(item.get("enviado", "")))}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 8px; background: #d4edda; color: #155724; vertical-align: top;"><strong>Lo que esperábamos</strong></td>
                            <td style="padding: 6px 8px; background: #eef8f0; color: #155724;">{_esc(str(item.get("esperado", "")))}</td>
                        </tr>
                    </table>
                    <p style="margin: 6px 0 0 0; font-size: 14px; line-height: 1.5; color: #0c5460;">💡 {_esc(str(item.get("explicacion", "")))}</p>
                </div>
                """
            )
        comparacion_block = f"""
            <div style="background-color: #d1ecf1; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #17a2b8;">
                <h3 style="color: #0c5460; margin: 0 0 12px 0;">🔍 Qué encontramos en su boleta</h3>
                {''.join(filas)}
            </div>
        """
    problema_txt = _safe_str(problema).strip() or "La boleta recibida no coincide con lo solicitado."
    descartes_txt = _safe_str(detalle_descartes).strip()
    monto_txt = _format_monto(monto_esperado) if monto_esperado not in (None, "") else "N/A"
    boleta_txt = _safe_str(numero_boleta).strip() or "N/A"
    rut_txt = _safe_str(rut_razon).strip() or "N/A"
    emplid_txt = _safe_str(emplid).strip() or "N/A"
    glosa_txt = _safe_str(glosa).strip() or "N/A"
    descartes_block = ""
    if descartes_txt:
        import re as _re

        puntos = [p.strip() for p in _re.split(r"\s*•\s*", descartes_txt) if p.strip()]
        if "•" in descartes_txt and puntos:
            cuerpo_descartes = (
                '<ul style="margin: 0; padding-left: 20px; color: #495057; font-size: 14px; line-height: 1.6;">'
                + "".join(f'<li style="margin-bottom: 6px;">{_esc(p)}</li>' for p in puntos)
                + "</ul>"
            )
        else:
            cuerpo_descartes = (
                '<p style="margin: 0; color: #495057; font-size: 14px; line-height: 1.5; '
                f'white-space: pre-wrap;">{_esc(descartes_txt)}</p>'
            )
        descartes_block = f"""
            <div style="background-color: #f8f9fa; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #6c757d;">
                <h3 style="color: #343a40; margin: 0 0 10px 0;">📎 Qué revisamos de lo enviado</h3>
                {cuerpo_descartes}
            </div>
        """
    return f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; background-color: #f9f9f9; border-radius: 10px;">
        <div style="text-align: center; margin-bottom: 20px;">
            <h1 style="color: #dc3545; margin: 0;">⚠️ Observación en su Boleta de Honorarios</h1>
            <p style="color: #666; font-size: 16px; margin: 5px 0;">
                Período {str(mes).capitalize()} {año} — se requiere corrección y reenvío
            </p>
        </div>

        <div style="background-color: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
            <p style="font-size: 18px; color: #333; margin-bottom: 15px;">
                <b>Estimado(a) {nombre}:</b>
            </p>

            <p style="font-size: 16px; line-height: 1.6; color: #555;">
                Revisamos la boleta asociada a la <strong>solicitud que le enviamos</strong> para
                <strong>{str(mes).capitalize()} {año}</strong>
                (monto <strong>{monto_txt}</strong>).
                <strong>No pudimos aceptarla</strong> porque no coincide con lo pedido.
                Le pedimos <strong>anular si corresponde, regenerar y reenviar</strong>
                el par PDF + XML (prefijo <strong>bhe_</strong>) con el monto, la glosa y la razón social correctos.
            </p>

            <div style="background-color: #f8d7da; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #dc3545;">
                <h3 style="color: #721c24; margin: 0 0 10px 0;">❗ Motivo</h3>
                <p style="margin: 0; color: #721c24; font-size: 15px; line-height: 1.5;">{problema_txt}</p>
            </div>
            {comparacion_block}
            <div style="background-color: #fff3cd; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #ffc107;">
                <h3 style="color: #856404; margin: 0 0 10px 0;">📋 Lo que pedimos en la solicitud</h3>
                <ul style="list-style: none; padding: 0; margin: 0; color: #856404;">
                    <li style="margin-bottom: 8px;"><strong>Monto:</strong> {monto_txt}</li>
                    <li style="margin-bottom: 8px;"><strong>Glosa:</strong> {glosa_txt}</li>
                    <li style="margin-bottom: 8px;"><strong>RUT razón (receptor):</strong> {rut_txt}</li>
                    <li style="margin-bottom: 8px;"><strong>ID / EMPLID:</strong> {emplid_txt}</li>
                    <li style="margin-bottom: 8px;"><strong>Nº boleta revisada (si aplica):</strong> {boleta_txt}</li>
                </ul>
            </div>
            {descartes_block}
            <div style="background-color: #e8f5e8; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #2E8B57;">
                <h3 style="color: #2E8B57; margin: 0 0 10px 0;">✅ Qué hacer ahora</h3>
                <ul style="margin: 0; padding-left: 20px; color: #2E8B57;">
                    <li>Corrija el motivo indicado (monto y/o glosa según el correo de solicitud).</li>
                    <li>Reenvíe PDF y XML juntos (mismo número de boleta), con nombre <strong>bhe_…</strong>.</li>
                    <li>Responda este correo si necesita ayuda o ya reenvió la documentación.</li>
                </ul>
            </div>

            <div style="text-align: center; margin-top: 30px;">
                <p style="font-size: 16px; color: #666; margin-bottom: 10px;">
                    💼 <strong>Equipo de Convenio Los Lagos</strong>
                </p>
            </div>
        </div>

        <div style="text-align: center; font-size: 12px; color: #999; margin-top: 20px;">
            <p>Este es un mensaje automático generado por el sistema de procesamiento de boletas.</p>
        </div>
    </div>
    """


def generar_asunto_pago(nombre: str, mes_año_pago: str) -> str:
    return f"💰 Información de Pago {mes_año_pago} - {nombre}"


def generar_cuerpo_pago(
    nombre: str,
    mes_año_pago: str,
    fecha_pago: str,
    banco: str,
    tipo_cuenta: str,
    nro_cuenta: str,
    monto: float | int | str,
) -> str:
    monto_texto = _format_monto(monto)
    return f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; background-color: #f9f9f9; border-radius: 10px;">
        <div style="text-align: center; margin-bottom: 20px;">
            <h1 style="color: #2E8B57; margin: 0;">💰 ¡Información de Pago Disponible!</h1>
            <p style="color: #666; font-size: 16px; margin: 5px 0;">Su depósito será realizado próximamente</p>
        </div>

        <div style="background-color: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
            <p style="font-size: 18px; color: #333; margin-bottom: 15px;">
                <b>Estimado(a) {nombre}:</b>
            </p>

            <p style="font-size: 16px; line-height: 1.6; color: #555;">
                Le informamos que su pago de honorarios correspondiente al período <strong>{mes_año_pago}</strong> se realizará el día <strong>{fecha_pago}</strong>.
            </p>

            <div style="background-color: #e8f5e8; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #2E8B57;">
                <h3 style="color: #2E8B57; margin: 0 0 10px 0;">📌 Detalle de depósito</h3>
                <ul style="list-style: none; padding: 0; margin: 0;">
                    <li style="margin-bottom: 8px;"><strong>🏦 Banco:</strong> {banco}</li>
                    <li style="margin-bottom: 8px;"><strong>💳 Tipo de cuenta:</strong> {tipo_cuenta}</li>
                    <li style="margin-bottom: 8px;"><strong>🔢 Número de cuenta:</strong> {nro_cuenta}</li>
                    <li style="margin-bottom: 8px;"><strong>💰 Monto a depositar:</strong> {monto_texto}</li>
                </ul>
            </div>

            <div style="background-color: #fff3cd; padding: 15px; border-radius: 6px; margin: 20px 0; border-left: 4px solid #ffc107;">
                <h3 style="color: #856404; margin: 0 0 10px 0;">⚠️ Información Importante</h3>
                <ul style="margin: 0; padding-left: 20px; color: #856404;">
                    <li>Por favor, verifique que los datos de su cuenta sean correctos.</li>
                    <li>Ante cualquier inconsistencia, informar por medio de este correo.</li>
                    <li>Por favor, se solicita no anular BH.</li>
                </ul>
            </div>

            <div style="text-align: center; margin-top: 30px;">
                <p style="font-size: 16px; color: #666; margin-bottom: 10px;">
                    💼 <strong>Equipo Convenio Los Lagos</strong>
                </p>
                <p style="font-size: 14px; color: #999;">
                    Gracias por su dedicación y profesionalismo 👏
                </p>
            </div>
        </div>

        <div style="text-align: center; font-size: 12px; color: #999; margin-top: 20px;">
            <p>Este es un mensaje automático generado por el sistema de pagos.</p>
            <p>Por favor, no responda directamente a este correo si no es necesario.</p>
        </div>
    </div>
    """
