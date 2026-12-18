# QA — Épica E8 — Servicio etapa 6 (Informe final de boletas)

## Alcance del cambio
- `lib/stages/stage6/service.py` (`Stage6Service.run(ctx, ui)`)
- Filtro y formato en `lib/stages/stage6/core.py`; `Stage6Context` (`from_args` / `from_api_params`)
- `etapas/6.-Informe_final_boletas.py` es un wrapper CLI sobre el servicio
- `publicar` (solo web): aviso `report.ready`, rastro en `logs_informe`, reinicio de Contabilidad y snapshot

## CLI
- [ ] `python "etapas/6.-Informe_final_boletas.py" --help` sigue OK
- [ ] `python "etapas/6.-Informe_final_boletas.py" --year 2026 --month Julio` genera el informe igual que antes

## API
- [ ] `POST /interactive/sessions` con `stage_num=6` inicia sesión y emite eventos igual que antes
- [ ] `GET /operations/stages/6/options?year=2026&month=Julio` sin cambios

## Frontend
- [ ] Paso 6 (Informe final) inicia, muestra progreso y termina igual que antes de la migración

## Excel
- [ ] Informe/planilla resultante sin cambios respecto a la ejecución previa a la migración

## Regresión
- [ ] `pytest tests/test_stages_migradas.py tests/test_session_log.py -q`
- [ ] `pytest tests/test_stage6_informe_filter.py -q`

## Casos borde
- [ ] Ejecutar sin período resuelto (año/mes) → mismo comportamiento de selección interactiva/errores que antes

## Automatizado
- [ ] `pytest tests/test_stages_migradas.py tests/test_session_log.py -q`

## Veredicto
PASS — implementar tras tests verdes
