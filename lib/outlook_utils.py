"""Conexión a Outlook: COM en Windows, automatización en macOS."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from datetime import datetime
from collections.abc import Callable

import utils

utils.asegurar_utf8_salida()

CancelCheck = Callable[[], bool]


def _ensure_com_initialized() -> None:
    """Obligatorio en hilos (ThreadPool de sesiones interactivas).

    Sin esto, Dispatch('Outlook.Application') falla con:
    (-2147221008, 'No se ha llamado a CoInitialize.', ...)
    """
    try:
        import pythoncom

        pythoncom.CoInitialize()
    except Exception as e:
        # Ya inicializado en este hilo u otro error no bloqueante.
        logging.debug("CoInitialize: %s", e)


def _outlook_is_mac() -> bool:
    return sys.platform == "darwin"


def _outlook_process_running() -> bool:
    if _outlook_is_mac():
        import outlook_mac

        return outlook_mac.process_running()
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq OUTLOOK.EXE", "/NH"],
            text=True,
            errors="ignore",
            creationflags=flags,
        )
        return "OUTLOOK.EXE" in out.upper()
    except Exception:
        return False


def _outlook_present(path: str) -> bool:
    return os.path.isfile(path) or os.path.isdir(path)


def _outlook_exe_candidates() -> list[str]:
    if _outlook_is_mac():
        return ["/Applications/Microsoft Outlook.app"]
    roots = [
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("LOCALAPPDATA", ""),
    ]
    rels = [
        r"Microsoft Office\root\Office16\OUTLOOK.EXE",
        r"Microsoft Office\Office16\OUTLOOK.EXE",
        r"Microsoft Office\root\Office15\OUTLOOK.EXE",
        r"Microsoft Office\Office15\OUTLOOK.EXE",
        r"Microsoft\WindowsApps\Microsoft.OutlookForWindows_8wekyb3d8bbwe\outlook.exe",
    ]
    paths: list[str] = []
    for root in roots:
        if not root:
            continue
        for rel in rels:
            paths.append(os.path.join(root, rel))
    return paths


def asegurar_outlook_abierto(*, log: Callable[[str], None] | None = None) -> None:
    """Si Outlook no está en ejecución, lo inicia."""
    _log = log or (lambda m: logging.info(m))
    if _outlook_process_running():
        return

    if _outlook_is_mac():
        import outlook_mac

        if not outlook_mac.app_installed():
            raise RuntimeError(
                "No se encontró Microsoft Outlook. Instálalo y vuelve a intentar."
            )
        _log("Outlook estaba cerrado; abriéndolo…")
        try:
            outlook_mac.launch()
        except OSError as exc:
            raise RuntimeError(
                "No se pudo abrir Outlook automáticamente. Ábrelo manualmente e inténtalo de nuevo."
            ) from exc
        return

    _log("Outlook estaba cerrado; abriéndolo…")
    launched = False
    for path in _outlook_exe_candidates():
        if os.path.isfile(path):
            try:
                subprocess.Popen([path], close_fds=False)
                launched = True
                break
            except OSError as e:
                logging.warning("No se pudo lanzar %s: %s", path, e)

    if not launched:
        try:
            # Fallback: protocolo / PATH
            os.startfile("outlook")  # type: ignore[attr-defined]
            launched = True
        except OSError as e:
            logging.warning("os.startfile(outlook) falló: %s", e)
            try:
                subprocess.Popen(
                    ["cmd", "/c", "start", "", "outlook.exe"],
                    shell=False,
                    close_fds=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                launched = True
            except OSError as e2:
                raise RuntimeError(
                    "No se pudo abrir Outlook automáticamente. Ábrelo manualmente e inténtalo de nuevo."
                ) from e2

    if launched:
        _log("Esperando a que Outlook termine de iniciar…")


def check_outlook_health(*, probe_com: bool = True) -> dict:
    """
    Preflight de Outlook para etapas 1/2/5/7.

    No lanza Outlook; solo reporta estado. `ready` es True si el proceso corre
    (y, si probe_com, si COM responde).
    """
    process_running = _outlook_process_running()
    exe_found = any(_outlook_present(p) for p in _outlook_exe_candidates())
    com_ok: bool | None = None
    com_error: str | None = None
    accounts: int | None = None
    inbox_count: int | None = None

    if probe_com and process_running:
        if _outlook_is_mac():
            import outlook_mac

            info = outlook_mac.probe()
            com_ok = bool(info.get("ok"))
            com_error = None if com_ok else str(info.get("error") or "")
            accounts = int(info.get("accounts") or 0)
            inbox_count = int(info.get("inbox") or 0)
        else:
            try:
                import win32com.client

                _ensure_com_initialized()
                app = win32com.client.Dispatch("Outlook.Application")
                _ = app.GetNamespace("MAPI")
                com_ok = True
            except Exception as e:
                com_ok = False
                com_error = str(e)

    if process_running and com_ok is not False:
        if (
            _outlook_is_mac()
            and probe_com
            and com_ok
            and (accounts or 0) == 0
            and (inbox_count or 0) == 0
        ):
            import outlook_mac

            ready = False
            message = outlook_mac.account_required_message()
        else:
            ready = True
            message = "Outlook está listo."
    elif process_running and com_ok is False:
        ready = False
        if _outlook_is_mac():
            message = (
                "Outlook está abierto pero no responde. "
                "Ciérralo y vuelve a abrirlo, o reinicia Outlook."
            )
        else:
            message = (
                "Outlook está abierto pero no responde (COM). "
                "Ciérralo y vuelve a abrirlo, o reinicia Outlook."
            )
    elif exe_found:
        ready = False
        message = (
            "Outlook está cerrado. Ábrelo o inicia el paso: el sistema intentará abrirlo solo."
        )
    else:
        ready = False
        message = (
            "No se encontró Outlook en este equipo. Instala Outlook de escritorio "
            "o ábrelo manualmente antes de enviar/bajar correos."
        )

    return {
        "ready": ready,
        "process_running": process_running,
        "exe_found": exe_found,
        "com_ok": com_ok,
        "com_error": com_error,
        "can_auto_launch": exe_found and not process_running,
        "ok": ready,
        "message": message,
        "required_for_stages": [1, 2, 5, 7],
    }


def conectar_outlook_app(
    *,
    ensure_running: bool = True,
    wait_s: float = 60,
    cancel_check: CancelCheck | None = None,
    progress_log: Callable[[str], None] | None = None,
):
    """
    Conecta a Outlook y devuelve la aplicación.
    Si ensure_running=True y Outlook está cerrado, lo abre y reintenta.
    """
    _log = progress_log or (lambda m: logging.info(m))
    _log("Conectando a Outlook…")

    if ensure_running:
        asegurar_outlook_abierto(log=_log)

    deadline = time.time() + max(5.0, wait_s)
    last_err: Exception | None = None
    attempt = 0

    while time.time() < deadline:
        if cancel_check and cancel_check():
            from interaction.exceptions import SessionCancelled

            raise SessionCancelled()
        attempt += 1
        try:
            if _outlook_is_mac():
                import outlook_mac

                return outlook_mac.connect(progress_log=_log)
            import win32com.client

            _ensure_com_initialized()
            outlook_app = win32com.client.Dispatch("Outlook.Application")
            # Fuerza carga de perfil MAPI
            _ = outlook_app.GetNamespace("MAPI")
            usuario = outlook_app.Session.CurrentUser.Name
            _log(f"Conectado a Outlook: {usuario}")
            logging.info("Conectado a la cuenta: %s", usuario)
            return outlook_app
        except Exception as e:
            last_err = e
            err_txt = str(e)
            logging.warning("Intento Outlook %s falló: %s", attempt, e)
            if attempt == 1 or attempt % 3 == 0:
                if "CoInitialize" in err_txt:
                    _log(
                        f"Outlook COM aún no listo en este hilo (intento {attempt}). Reintentando…"
                    )
                else:
                    _log(f"Outlook aún no responde (intento {attempt}). Esperando…")
            # Si el proceso no apareció, reintentar apertura
            if ensure_running and not _outlook_process_running():
                try:
                    asegurar_outlook_abierto(log=_log)
                except Exception as launch_err:
                    last_err = launch_err
            time.sleep(2.0)

    msg = (
        "No fue posible conectar a Outlook. Ábrelo en este equipo, inicia sesión si pide "
        f"credenciales, y vuelve a intentar. Detalle: {last_err}"
    )
    logging.error(msg)
    raise RuntimeError(msg) from last_err


def conectar_outlook_ns(
    *,
    ensure_running: bool = True,
    wait_s: float = 60,
    cancel_check: CancelCheck | None = None,
    progress_log: Callable[[str], None] | None = None,
):
    """Conecta a Outlook y devuelve el namespace MAPI."""
    outlook_app = conectar_outlook_app(
        ensure_running=ensure_running,
        wait_s=wait_s,
        cancel_check=cancel_check,
        progress_log=progress_log,
    )
    return outlook_app.GetNamespace("MAPI")


def _as_naive_local(dt: datetime) -> datetime:
    """Normaliza datetimes COM/aware para comparar ReceivedTime de forma estable."""
    if dt.tzinfo is not None:
        return dt.replace(tzinfo=None)
    return dt


def _msg_entry_id(msg) -> str:
    try:
        eid = getattr(msg, "EntryID", None)
        if eid:
            return str(eid)
    except Exception:
        pass
    return f"obj:{id(msg)}"


def _filtrar_correos_barrido(folder, fecha_inicio: datetime, fecha_fin: datetime) -> list:
    """Barrido ordenado por ReceivedTime (independiente de locale / Restrict Jet).

    Orden descendente: al pasar fecha_inicio se corta. Así no se omiten correos
    como con Restrict + formato mm/dd (falla en Outlook es-CL y rangos amplios).
    """
    inicio = _as_naive_local(fecha_inicio)
    fin = _as_naive_local(fecha_fin)
    items = folder.Items
    items.Sort("[ReceivedTime]", True)
    mensajes: list = []
    revisados = 0
    for msg in items:
        revisados += 1
        if getattr(msg, "Class", None) != 43:
            continue
        try:
            rt = _as_naive_local(msg.ReceivedTime)
        except Exception:
            continue
        if rt > fin:
            continue
        if rt < inicio:
            break
        mensajes.append(msg)
    logging.info(
        "Barrido por fecha: %s correos en rango (items revisados hasta corte: %s)",
        len(mensajes),
        revisados,
    )
    return mensajes


def _msg_in_date_range(msg, fecha_inicio: datetime, fecha_fin: datetime) -> bool:
    """True si ReceivedTime cae en [inicio, fin] (comparación naive local)."""
    try:
        rt = _as_naive_local(msg.ReceivedTime)
    except Exception:
        return False
    inicio = _as_naive_local(fecha_inicio)
    fin = _as_naive_local(fecha_fin)
    return inicio <= rt <= fin


def _filtrar_correos_restrict(folder, fecha_inicio: datetime, fecha_fin: datetime) -> list:
    """Restrict Jet (mejor esfuerzo) + recorte Python por ReceivedTime.

    En Outlook es-CL el filtro mm/dd AM/PM suele interpretarse mal y devolver
    miles de correos fuera de rango. Nunca confiar en Restrict sin validar fecha.
    """
    filtro = (
        f"[ReceivedTime] >= '{fecha_inicio.strftime('%m/%d/%Y %I:%M %p')}' AND "
        f"[ReceivedTime] <= '{fecha_fin.strftime('%m/%d/%Y %I:%M %p')}'"
    )
    logging.info("Restrict (complemento): %s", filtro)
    items = folder.Items
    items.Sort("[ReceivedTime]", True)
    filtrados = items.Restrict(filtro)
    crudos = [msg for msg in filtrados if getattr(msg, "Class", None) == 43]
    en_rango = [msg for msg in crudos if _msg_in_date_range(msg, fecha_inicio, fecha_fin)]
    descartados = len(crudos) - len(en_rango)
    if descartados:
        logging.warning(
            "Restrict Jet devolvió %s correo(s) fuera de rango (locale); "
            "quedan %s tras validar ReceivedTime.",
            descartados,
            len(en_rango),
        )
    return en_rango


def filtrar_correos_por_fecha(folder, fecha_inicio: datetime, fecha_fin: datetime):
    """Filtra correos en la carpeta dada por rango de fechas.

    Usa barrido ordenado como fuente principal (fiable) y une con Restrict
    (ya recortado por ReceivedTime real) por si el Sort/corte del barrido
    omitiera algún ítem. Evita recordatorios a docentes cuyas boletas ya
    llegaron pero la etapa 2 no las bajó.
    """
    logging.info(
        "Filtrando correos: %s → %s",
        _as_naive_local(fecha_inicio).strftime("%d/%m/%Y %H:%M"),
        _as_naive_local(fecha_fin).strftime("%d/%m/%Y %H:%M"),
    )
    try:
        por_barrido = _filtrar_correos_barrido(folder, fecha_inicio, fecha_fin)
    except Exception as e:
        logging.error("Error en barrido por fecha: %s", e)
        utils.print_error(f"Error al filtrar correos (barrido): {e}")
        # Un fallo de lectura no es una bandeja vacía: si se traga, el paso 2
        # termina OK con 0 correos y no baja ninguna boleta.
        raise

    # En macOS Restrict no filtra: vuelve a leer la misma bandeja. Si el
    # barrido ya funcionó, esa segunda lectura solo duplica el trabajo.
    if folder.__class__.__name__ == "MacInbox":
        logging.info("Correos encontrados en rango: %s", len(por_barrido))
        return por_barrido

    por_restrict: list = []
    try:
        por_restrict = _filtrar_correos_restrict(folder, fecha_inicio, fecha_fin)
        logging.info("Restrict (complemento, post-filtro): %s correos", len(por_restrict))
    except Exception as e:
        logging.warning("Restrict omitido (no crítico): %s", e)

    unidos: dict[str, object] = {}
    for msg in por_barrido:
        unidos[_msg_entry_id(msg)] = msg
    extra_restrict = 0
    for msg in por_restrict:
        eid = _msg_entry_id(msg)
        if eid not in unidos:
            unidos[eid] = msg
            extra_restrict += 1

    mensajes = list(unidos.values())
    if extra_restrict:
        logging.info(
            "Restrict aportó %s correo(s) adicionales al barrido; unión=%s "
            "(barrido=%s, restrict=%s)",
            extra_restrict,
            len(mensajes),
            len(por_barrido),
            len(por_restrict),
        )
    elif len(por_restrict) and len(por_restrict) < len(por_barrido):
        logging.info(
            "Restrict incompleto (%s) vs barrido (%s); se usa la unión (%s).",
            len(por_restrict),
            len(por_barrido),
            len(mensajes),
        )

    logging.info("Correos encontrados en rango: %s", len(mensajes))
    # No usar print_success aquí: bajo uvicorn/hilos en Windows Rich puede
    # lanzar OSError [Errno 22] y tumbar la etapa aunque Outlook ya respondió.
    return mensajes
