"""Parser del listado de bandeja en macOS (sin Outlook real)."""
from datetime import datetime

import outlook_mac
from outlook_mac import messages_from_payload, split_addresses


def test_split_addresses_coma_y_punto_coma():
    assert split_addresses(" a@b.cl ; c@d.cl,e@f.cl ") == ["a@b.cl", "c@d.cl", "e@f.cl"]
    assert split_addresses("") == []


def test_messages_from_payload_arma_adjuntos():
    rows = [
        {
            "id": 42,
            "received": "2026-07-27 14:45:00",
            "subject": "Boleta",
            "sender": "docente@correo.cl",
            "senderName": "Docente",
            "attachments": ["bhe_1-2.pdf", "", "bhe_1-2.xml"],
        },
        {"id": "nope"},
    ]
    msgs = messages_from_payload(rows)
    assert len(msgs) == 1
    msg = msgs[0]
    assert msg.EntryID == "42"
    assert msg.Class == 43
    assert msg.ReceivedTime == datetime(2026, 7, 27, 14, 45, 0)
    assert msg.SenderEmailAddress == "docente@correo.cl"
    assert [a.FileName for a in msg.Attachments] == ["bhe_1-2.pdf", "bhe_1-2.xml"]
    assert msg.Attachments[0]._index == 1
    # El hueco vacío conserva la posición real del adjunto en Outlook (1-based).
    assert msg.Attachments[1]._index == 3


def test_save_attachment_descarga_el_correo_parcial(monkeypatch, tmp_path):
    calls = []

    monkeypatch.setattr(outlook_mac, "ensure_message_downloaded", lambda mid: calls.append(("download", mid)))
    monkeypatch.setattr(outlook_mac, "_run_osascript", lambda *a, **k: calls.append(("save", k.get("env", {}).get("BH_MSG_ID"))))

    dest = tmp_path / "bhe_1-2.pdf"
    outlook_mac.save_attachment(29307, 1, str(dest))
    assert calls == [("download", 29307), ("save", "29307")]


def test_messages_from_payload_acepta_fecha_jxa():
    rows = [
        {
            "id": "65",
            "received": "Wed Dec 16 2026 10:13:21 GMT-0300 (hora de verano de Chile)",
            "subject": "Boleta",
            "sender": "docente@correo.cl",
            "senderName": "Docente",
            "attachments": ["bhe_1-2.pdf"],
        }
    ]
    msgs = messages_from_payload(rows)
    assert len(msgs) == 1
    assert msgs[0].ReceivedTime == datetime(2026, 12, 16, 10, 13, 21)
