from __future__ import annotations

import app_capabilities


def test_capabilities_version_positive():
    assert app_capabilities.CAPABILITIES_VERSION >= 1
    assert app_capabilities.CAPABILITIES.get("glosa_estricta") is True
    assert app_capabilities.CAPABILITIES.get("period_verify_web") is True
    assert app_capabilities.CAPABILITIES.get("db_migrate_web") is True
