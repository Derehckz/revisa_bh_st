"""Política de períodos cerrados para API."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import period_ops
import period_policy
import pytest
import stage_commands


def test_is_closed_status():
    assert period_policy.is_closed_status("cerrado")
    assert period_policy.is_closed_status("Cerrado")
    assert not period_policy.is_closed_status("abierto")
    assert not period_policy.is_closed_status(None)


@patch("period_policy.SessionLocal")
def test_assert_period_open_raises_when_closed(mock_session_local):
    session = MagicMock()
    mock_session_local.return_value.__enter__.return_value = session
    session.execute.return_value.scalar_one_or_none.return_value = "cerrado"

    with pytest.raises(ValueError, match="cerrado"):
        period_policy.assert_period_open_for_api(2026, "Abril")


@patch("period_policy.SessionLocal")
def test_validate_stage_params_blocks_closed_period(mock_session_local):
    session = MagicMock()
    mock_session_local.return_value.__enter__.return_value = session
    session.execute.return_value.scalar_one_or_none.return_value = "cerrado"

    with pytest.raises(ValueError, match="cerrado"):
        stage_commands.validate_stage_params(2, {"year": 2026, "month": "Abril", "fecha_inicio": "01/04/2026", "fecha_fin": "30/04/2026"})


def test_recommend_closed_period():
    stages = [
        {
            "stage_num": 2,
            "ui_status": "READY",
            "enabled_for_api": True,
            "description": "Paso 2",
        }
    ]
    rec = period_ops.recommend_next_action(
        stages,
        kpis={"solicitud_exists": True},
        period_status="cerrado",
    )
    assert rec["kind"] == "review"
    assert rec["stage_num"] is None
