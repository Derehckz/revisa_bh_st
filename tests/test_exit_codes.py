"""Códigos de salida de las etapas."""
from __future__ import annotations

import pytest
from stages.exit_codes import EXIT_CANCELLED, EXIT_ERROR, EXIT_OK, exit_code


@pytest.mark.parametrize(
    ("result", "code"),
    [
        ({"ok": True}, EXIT_OK),
        ({"ok": False}, EXIT_ERROR),
        ({"ok": False, "cancelled": True}, EXIT_CANCELLED),
        (None, EXIT_ERROR),
        (False, EXIT_ERROR),
        (True, EXIT_OK),
        (0, EXIT_OK),
        (2, EXIT_CANCELLED),
    ],
)
def test_exit_code(result, code):
    assert exit_code(result) == code
