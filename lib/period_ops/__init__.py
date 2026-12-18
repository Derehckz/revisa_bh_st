"""Contexto operativo del período para la UI de Operación (prerequisitos, KPIs, avance, artefactos)."""
from __future__ import annotations

from period_ops.artifacts import artifacts_for_job, discover_period_artifacts, resolve_job_artifact_path
from period_ops.avance import excel_avance
from period_ops.checklist import (
    estimated_outputs_for_stage,
    prerequisite_checklist,
    prerequisites_summary,
    warnings_for_stage,
)
from period_ops.pasos_boletas import inbox_gaps_scan, plazo_recordatorio_cumplido
from period_ops.recommender import recommend_next_action
from period_ops.status import period_overview, ui_status_detail_for_stage, ui_status_for_stage
from period_ops.summary import period_summary

__all__ = [
    "artifacts_for_job",
    "discover_period_artifacts",
    "estimated_outputs_for_stage",
    "excel_avance",
    "inbox_gaps_scan",
    "period_overview",
    "period_summary",
    "plazo_recordatorio_cumplido",
    "prerequisite_checklist",
    "prerequisites_summary",
    "recommend_next_action",
    "resolve_job_artifact_path",
    "ui_status_detail_for_stage",
    "ui_status_for_stage",
    "warnings_for_stage",
]
