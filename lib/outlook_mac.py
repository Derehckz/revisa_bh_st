"""Outlook en macOS.

El COM de Windows (pywin32) no existe aquí. Esta capa habla con Microsoft Outlook
mediante JavaScript for Automation (leer bandeja) y AppleScript (enviar y guardar
adjuntos), y expone los mismos objetos que usa el pipeline.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import time
from datetime import datetime
from types import SimpleNamespace

_APP_PATH = "/Applications/Microsoft Outlook.app"
_OL_MAIL = 43

_LIST_INBOX_JS = r"""
function pad(n) { return String(n).padStart(2, "0"); }
function localIso(d) {
  var dt = (d instanceof Date) ? d : new Date(d);
  if (!dt || isNaN(dt.getTime())) return "";
  return dt.getFullYear() + "-" + pad(dt.getMonth() + 1) + "-" + pad(dt.getDate())
    + " " + pad(dt.getHours()) + ":" + pad(dt.getMinutes()) + ":" + pad(dt.getSeconds());
}
function readProp(obj, name) {
  if (!obj) return "";
  try {
    var v = obj[name];
    // En Outlook de Mac la propiedad es una función. v.call(obj) falla con
    // "No se pueden convertir tipos"; hay que invocarla como método.
    if (typeof v === "function") v = obj[name]();
    if (v == null) return "";
    return v;
  } catch (e) {
    return "";
  }
}
var app = Application("Microsoft Outlook");
var msgs = app.inbox.messages;
var n = msgs.length;
var ids = msgs.id();
var dates = msgs.timeReceived();
var subjects = msgs.subject();
var senders = msgs.sender();
// Los nombres en bloque evitan abrir cada adjunto: con miles de correos
// esa lectura por ítem supera el tiempo máximo y el paso 2 queda vacío.
var attLists = msgs.attachments.name();
var out = [];
for (var i = 0; i < n; i++) {
  try {
    var addr = "";
    var sname = "";
    try {
      var sender = senders[i];
      if (sender) {
        addr = String(readProp(sender, "address") || "");
        sname = String(readProp(sender, "name") || "");
      }
    } catch (e1) {}
    var atts = [];
    try {
      var raw = attLists[i];
      if (raw == null) raw = [];
      if (typeof raw === "string") raw = [raw];
      var an = raw.length || 0;
      for (var j = 0; j < an; j++) {
        atts.push(raw[j] == null ? "" : String(raw[j]));
      }
    } catch (e3) {}
    out.push({
      id: ids[i],
      received: localIso(dates[i]),
      subject: String(subjects[i] || ""),
      sender: addr,
      senderName: sname,
      attachments: atts
    });
  } catch (e4) {}
}
JSON.stringify(out);
"""

_PROBE_JS = r"""
var app = Application("Microsoft Outlook");
var exchange = 0, imap = 0, pop = 0, inbox = 0, user = "";
try { exchange = app.exchangeAccounts.length; } catch (e) {}
try { imap = app.imapAccounts.length; } catch (e) {}
try { pop = app.popAccounts.length; } catch (e) {}
try { inbox = app.inbox.messages.length; } catch (e) {}
try { user = String(app.defaultAccount.fullName() || ""); } catch (e) { user = ""; }
JSON.stringify({exchange: exchange, imap: imap, pop: pop, inbox: inbox, user: user});
"""

_SEND_APPLESCRIPT = r'''
use framework "Foundation"
use scripting additions
on envValue(keyName)
  set v to current application's NSProcessInfo's processInfo()'s environment()'s objectForKey:keyName
  if v is missing value then return ""
  return v as text
end envValue
on slurp(posixPath)
  if posixPath is "" then return ""
  return do shell script "cat " & quoted form of posixPath
end slurp
set subjectText to my slurp(my envValue("BH_SUBJECT_FILE"))
set htmlText to my slurp(my envValue("BH_HTML_FILE"))
set toText to my slurp(my envValue("BH_TO_FILE"))
set ccText to my slurp(my envValue("BH_CC_FILE"))
set attPath to my envValue("BH_ATTACH_PATH")
tell application "Microsoft Outlook"
  set msg to make new outgoing message with properties {subject:subjectText, content:htmlText}
  repeat with lineRef in paragraphs of toText
    set addr to lineRef as text
    if addr is not "" then
      make new to recipient at end of to recipients of msg with properties {email address:{address:addr, name:addr}}
    end if
  end repeat
  repeat with lineRef in paragraphs of ccText
    set addr to lineRef as text
    if addr is not "" then
      make new cc recipient at end of cc recipients of msg with properties {email address:{address:addr, name:addr}}
    end if
  end repeat
  if attPath is not "" then
    make new attachment at msg with properties {file:(POSIX file attPath)}
  end if
  send msg
end tell
'''

_SAVE_APPLESCRIPT = r'''
use framework "Foundation"
use scripting additions
on envValue(keyName)
  set v to current application's NSProcessInfo's processInfo()'s environment()'s objectForKey:keyName
  if v is missing value then return ""
  return v as text
end envValue
set destPath to my envValue("BH_ATT_PATH")
set msgId to my envValue("BH_MSG_ID") as integer
set attIndex to my envValue("BH_ATT_INDEX") as integer
tell application "Microsoft Outlook"
  save attachment attIndex of message id msgId of inbox in (POSIX file destPath)
end tell
'''


def app_installed() -> bool:
    return os.path.isdir(_APP_PATH)


def process_running() -> bool:
    try:
        result = subprocess.run(
            ["pgrep", "-x", "Microsoft Outlook"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def launch() -> None:
    subprocess.Popen(["open", "-a", "Microsoft Outlook"], start_new_session=True)


def _run_osascript(args: list[str], *, env: dict | None = None, timeout: float = 180) -> str:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    result = subprocess.run(
        ["osascript", *args],
        capture_output=True,
        text=True,
        env=merged,
        timeout=timeout,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "osascript falló").strip()
        raise RuntimeError(detail)
    return (result.stdout or "").strip()


def _run_jxa(source: str, *, timeout: float = 180) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
        fh.write(source)
        path = fh.name
    try:
        return _run_osascript(["-l", "JavaScript", path], timeout=timeout)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def probe() -> dict:
    """Comprueba que Outlook responde y si hay una cuenta visible para el buzón."""
    try:
        raw = _run_jxa(_PROBE_JS, timeout=30)
        data = json.loads(raw)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "accounts": 0, "inbox": 0, "user": ""}
    accounts = int(data.get("exchange") or 0) + int(data.get("imap") or 0) + int(data.get("pop") or 0)
    return {
        "ok": True,
        "error": None,
        "accounts": accounts,
        "inbox": int(data.get("inbox") or 0),
        "user": str(data.get("user") or "").strip(),
    }


def account_required_message() -> str:
    return (
        "Outlook está abierto, pero no hay una cuenta de correo configurada. "
        "Inicia sesión en Microsoft Outlook con el buzón de boletas y vuelve a intentar."
    )


def _parse_received(value: str) -> datetime:
    value = (value or "").strip()
    if not value:
        return datetime.min
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value[:19], fmt)
        except ValueError:
            continue
    # JXA a veces entrega "Wed Dec 16 2026 10:13:21 GMT-0300 (...)".
    try:
        return datetime.strptime(value[:24], "%a %b %d %Y %H:%M:%S")
    except ValueError:
        return datetime.min


def messages_from_payload(payload: list) -> list:
    messages = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        try:
            mid = int(row.get("id"))
        except (TypeError, ValueError):
            continue
        names = [str(n) for n in (row.get("attachments") or [])]
        messages.append(
            MacMessage(
                message_id=mid,
                received=_parse_received(str(row.get("received") or "")),
                subject=str(row.get("subject") or ""),
                sender=str(row.get("sender") or ""),
                sender_name=str(row.get("senderName") or ""),
                attachment_names=names,
            )
        )
    return messages


def fetch_inbox_messages() -> list:
    logging.info("Leyendo bandeja de Outlook (macOS)…")
    raw = _run_jxa(_LIST_INBOX_JS, timeout=300)
    try:
        payload = json.loads(raw) if raw else []
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Outlook devolvió un listado ilegible: {exc}") from exc
    if not isinstance(payload, list):
        raise RuntimeError("Outlook devolvió un listado inesperado.")
    messages = messages_from_payload(payload)
    logging.info("Bandeja Outlook: %s correos.", len(messages))
    return messages


def _message_partially_downloaded(message_id: int) -> bool:
    raw = _run_jxa(
        "var m = Application('Microsoft Outlook').inbox.messages.byId(%d);\n"
        "JSON.stringify({partial: m.isPartiallyDownloaded()});" % int(message_id),
        timeout=30,
    )
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return True
    return bool(payload.get("partial"))


def ensure_message_downloaded(message_id: int, *, timeout: float = 45) -> None:
    """Outlook no guarda adjuntos de un correo que sigue parcialmente descargado."""
    mid = int(message_id)
    if not _message_partially_downloaded(mid):
        return
    logging.info("Outlook tiene el correo %s a medio descargar; abriéndolo para completar la descarga.", mid)
    _run_osascript(
        ["-e", 'tell application "Microsoft Outlook" to open message id %d of inbox' % mid],
        timeout=30,
    )
    deadline = time.time() + max(5.0, timeout)
    while time.time() < deadline:
        if not _message_partially_downloaded(mid):
            _close_message_window(mid)
            return
        time.sleep(0.4)
    _close_message_window(mid)
    raise RuntimeError(
        f"Outlook no terminó de descargar el correo {mid}. Ábrelo en Outlook y vuelve a ejecutar el paso 2."
    )


def _close_message_window(message_id: int) -> None:
    script = '''
tell application "Microsoft Outlook"
  set subj to subject of message id %d of inbox
  set wins to windows
  repeat with w in wins
    try
      if (name of w as text) contains subj then close w
    end try
  end repeat
end tell
''' % int(message_id)
    try:
        _run_osascript(["-e", script], timeout=20)
    except Exception as exc:
        logging.warning("No se pudo cerrar la ventana del correo %s: %s", message_id, exc)


def save_attachment(message_id: int, index: int, dest: str) -> None:
    mid = int(message_id)
    att_index = int(index)
    if att_index < 1:
        raise ValueError("Índice de adjunto inválido.")
    parent = os.path.dirname(os.path.abspath(dest))
    os.makedirs(parent, exist_ok=True)
    ensure_message_downloaded(mid)
    _run_osascript(
        ["-e", _SAVE_APPLESCRIPT],
        env={
            "BH_ATT_PATH": os.path.abspath(dest),
            "BH_MSG_ID": str(mid),
            "BH_ATT_INDEX": str(att_index),
        },
        timeout=120,
    )


def split_addresses(raw: str) -> list[str]:
    found: list[str] = []
    for chunk in (raw or "").replace(";", ",").split(","):
        addr = chunk.strip()
        if addr:
            found.append(addr)
    return found


def send_message(*, to: str, cc: str, subject: str, html_body: str, attachment_path: str | None) -> None:
    info = probe()
    if not info.get("ok"):
        raise RuntimeError(info.get("error") or "Outlook no responde.")
    if int(info.get("accounts") or 0) == 0 and int(info.get("inbox") or 0) == 0:
        raise RuntimeError(account_required_message())
    if attachment_path and not os.path.isfile(attachment_path):
        raise FileNotFoundError(attachment_path)

    tmp = tempfile.mkdtemp(prefix="bh-mail-")
    try:
        subject_file = os.path.join(tmp, "subject.txt")
        html_file = os.path.join(tmp, "body.html")
        to_file = os.path.join(tmp, "to.txt")
        cc_file = os.path.join(tmp, "cc.txt")
        for path, text in (
            (subject_file, subject or ""),
            (html_file, html_body or ""),
            (to_file, "\n".join(split_addresses(to))),
            (cc_file, "\n".join(split_addresses(cc))),
        ):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        env = {
            "BH_SUBJECT_FILE": subject_file,
            "BH_HTML_FILE": html_file,
            "BH_TO_FILE": to_file,
            "BH_CC_FILE": cc_file,
            "BH_ATTACH_PATH": os.path.abspath(attachment_path) if attachment_path else "",
        }
        _run_osascript(["-e", _SEND_APPLESCRIPT], env=env, timeout=120)
    finally:
        for name in os.listdir(tmp):
            try:
                os.remove(os.path.join(tmp, name))
            except OSError:
                pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass


class MacAttachment:
    def __init__(self, message_id: int, index: int, name: str):
        self._message_id = message_id
        self._index = index
        self.FileName = name

    def SaveAsFile(self, path: str) -> None:
        save_attachment(self._message_id, self._index, path)


class MacMessage:
    Class = _OL_MAIL

    def __init__(
        self,
        *,
        message_id: int,
        received: datetime,
        subject: str,
        sender: str,
        sender_name: str,
        attachment_names: list[str],
    ):
        self.EntryID = str(message_id)
        self.ReceivedTime = received
        self.Subject = subject
        self.SenderEmailAddress = sender
        self.SenderName = sender_name
        self.Sender = SimpleNamespace(
            GetExchangeUser=lambda: None,
            Address=sender,
            Name=sender_name,
        )
        self.Attachments = [
            MacAttachment(message_id, i + 1, name)
            for i, name in enumerate(attachment_names)
            if name
        ]


class MacItems(list):
    def Sort(self, _field: str, descending: bool = False) -> None:
        self.sort(key=lambda msg: getattr(msg, "ReceivedTime", datetime.min), reverse=bool(descending))

    def Restrict(self, _filtro: str):
        # El recorte por fecha lo hace Python sobre ReceivedTime.
        clone = MacItems(self)
        return clone


class MacInbox:
    def __init__(self):
        self._cache: list | None = None

    @property
    def Items(self) -> MacItems:
        if self._cache is None:
            self._cache = fetch_inbox_messages()
        return MacItems(self._cache)


class MacNamespace:
    def GetDefaultFolder(self, folder_id: int):
        if int(folder_id) != 6:
            raise RuntimeError("En macOS solo está disponible la bandeja de entrada.")
        return MacInbox()


class MacOutgoing:
    def __init__(self):
        self.To = ""
        self.CC = ""
        self.Subject = ""
        self.HTMLBody = ""
        self.Attachments = _OutgoingAttachments()

    def Send(self) -> None:
        attachment = self.Attachments.path
        send_message(
            to=self.To,
            cc=self.CC,
            subject=self.Subject,
            html_body=self.HTMLBody,
            attachment_path=attachment,
        )


class _OutgoingAttachments:
    def __init__(self):
        self.path: str | None = None

    def Add(self, path: str) -> None:
        self.path = path


class MacOutlookApp:
    def __init__(self, user_name: str):
        self._user_name = user_name or "Outlook"
        self.Session = SimpleNamespace(CurrentUser=SimpleNamespace(Name=self._user_name))

    def GetNamespace(self, _name: str = "MAPI") -> MacNamespace:
        return MacNamespace()

    def CreateItem(self, kind: int) -> MacOutgoing:
        if int(kind) != 0:
            raise RuntimeError(f"Tipo de elemento Outlook no soportado: {kind}")
        return MacOutgoing()


def connect(*, progress_log=None) -> MacOutlookApp:
    log = progress_log or (lambda _m: None)
    info = probe()
    if not info.get("ok"):
        raise RuntimeError(info.get("error") or "Outlook no responde.")
    user = info.get("user") or "Outlook"
    if int(info.get("accounts") or 0) == 0 and int(info.get("inbox") or 0) == 0:
        raise RuntimeError(account_required_message())
    log(f"Conectado a Outlook: {user}")
    return MacOutlookApp(user)


_SENT_LOOKUP_APPLESCRIPT = r'''
use framework "Foundation"
use scripting additions
on envValue(keyName)
  set v to current application's NSProcessInfo's processInfo()'s environment()'s objectForKey:keyName
  if v is missing value then return ""
  return v as text
end envValue
set subjWanted to my envValue("BH_SENT_SUBJECT")
set toWanted to my envValue("BH_SENT_TO")
set needAtt to my envValue("BH_NEED_ATT")
tell application "Microsoft Outlook"
  set hits to messages of sent items whose subject is subjWanted
  set sawPending to false
  repeat with m in hits
    set bodyLen to 0
    try
      set bodyLen to length of (content of m as text)
    end try
    set rc to 0
    try
      set rc to count of to recipients of m
    end try
    if bodyLen is 0 or rc is 0 then
      set sawPending to true
    else
      set matched to false
      repeat with i from 1 to rc
        try
          set r to to recipient i of m
          set ea to email address of r
          set addr to address of ea
          if addr is toWanted then set matched to true
        end try
      end repeat
      if matched then
        if needAtt is "1" then
          set na to 0
          try
            set na to count of attachments of m
          end try
          if na < 1 then
            set sawPending to true
          else
            return "ready"
          end if
        else
          return "ready"
        end if
      end if
    end if
  end repeat
  if sawPending then return "pending"
end tell
return "missing"
'''

_BOUNCE_JS = r"""
function readProp(obj, name) {
  if (!obj) return "";
  try {
    var v = obj[name];
    if (typeof v === "function") v = obj[name]();
    if (v == null) return "";
    return v;
  } catch (e) { return ""; }
}
function collect(folder) {
  var out = [];
  var subjects = [];
  try { subjects = folder.messages.subject(); } catch (e) { return out; }
  var n = subjects.length;
  var start = n - 120;
  if (start < 0) start = 0;
  for (var i = n - 1; i >= start; i--) {
    var subj = String(subjects[i] || "");
    var low = subj.toLowerCase();
    if (low.indexOf("no se puede entregar") < 0 && low.indexOf("undeliverable") < 0 && low.indexOf("delivery status") < 0) continue;
    var body = "";
    try { body = String(folder.messages[i].plainTextContent() || ""); } catch (e2) { body = ""; }
    out.push({subject: subj, body: body});
  }
  return out;
}
var app = Application("Microsoft Outlook");
var rows = [];
try { rows = rows.concat(collect(app.junkMail)); } catch (e3) {}
try { rows = rows.concat(collect(app.inbox)); } catch (e4) {}
JSON.stringify(rows);
"""


def sent_message_status(subject: str, to: str, *, require_attachment: bool = False) -> str:
    """ready, pending o missing. pending significa que Enviados aún no hidrata el mensaje."""
    try:
        raw = _run_osascript(
            ["-e", _SENT_LOOKUP_APPLESCRIPT],
            env={
                "BH_SENT_SUBJECT": subject or "",
                "BH_SENT_TO": (to or "").strip(),
                "BH_NEED_ATT": "1" if require_attachment else "0",
            },
            timeout=45,
        )
    except Exception as exc:
        logging.warning("No se pudo revisar Elementos enviados: %s", exc)
        return "error"
    if raw in {"ready", "pending", "missing"}:
        return raw
    return "error"


def sent_has_message(subject: str, to: str) -> bool | None:
    """True si el correo ya está en Enviados. None si no se puede afirmar que no salió."""
    status = sent_message_status(subject, to, require_attachment=False)
    if status == "ready":
        return True
    # En Outlook de Mac la ausencia local no prueba que el correo no salió:
    # la carpeta puede seguir sincronizando. No devolver False, para no reintentar.
    return None


def wait_until_sent(
    subject: str,
    to: str,
    *,
    require_attachment: bool = False,
    timeout_s: float = 8.0,
) -> bool:
    """Espera a que Elementos enviados muestre el mensaje con cuerpo y destinatario."""
    import time

    deadline = time.time() + max(0.0, timeout_s)
    while True:
        if sent_message_status(subject, to, require_attachment=require_attachment) == "ready":
            return True
        if time.time() >= deadline:
            return False
        time.sleep(1.2)


def list_delivery_failures() -> list[dict[str, str]] | None:
    """Rebotes recientes en no deseado y bandeja. None si Outlook no se pudo leer."""
    try:
        raw = _run_jxa(_BOUNCE_JS, timeout=120)
        payload = json.loads(raw) if raw else []
    except Exception as exc:
        logging.warning("No se pudieron leer rebotes de Outlook: %s", exc)
        return None
    if not isinstance(payload, list):
        return None
    out: list[dict[str, str]] = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        out.append(
            {
                "subject": str(row.get("subject") or ""),
                "body": str(row.get("body") or ""),
            }
        )
    return out
