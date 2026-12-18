"""Cola de correos (outbox): estado, listado, despacho por COM y reapertura de fallidos."""
from __future__ import annotations


def outbox_stats() -> dict:
    import email_outbox

    return {"by_status": email_outbox.stats_by_status()}


def outbox_list_rows(*, status: str | None = None, limit: int = 50) -> list[dict]:
    import email_outbox

    return email_outbox.list_rows(status=status or None, limit=limit)


def outbox_dispatch_com(*, limit: int = 30, dry_run: bool = False) -> dict:
    import outbox_com_dispatch

    ok, fail, skip = outbox_com_dispatch.dispatch_pending_com(limit=limit, dry_run=dry_run)
    return {"ok": ok, "failed": fail, "dry_skipped": skip}


def outbox_reopen_failed(*, limit: int = 200) -> dict:
    import email_outbox

    n = email_outbox.reopen_failed_as_pending(limit=limit)
    return {"reopened": n}
