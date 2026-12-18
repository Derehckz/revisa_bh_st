# QA — Épica E7 — Servicio etapa 0 (Generar Solicitud)

## Alcance del cambio
- `lib/stages/stage0/service.py` (`Stage0Service.run(ctx, ui)`)
- Lógica en `lib/stages/stage0/core.py`; `Stage0Context` (`from_args` / `from_api_params`) en `lib/stages/context.py`
- `etapas/0.-generar_solicitud.py` es un wrapper CLI sobre el servicio
- La etapa ya no crea su propia corrida en la base: la registran el runner web y los jobs de operaciones
- Sin usuario (`--yes`) no se piden fichas ni se elige maestro entre varios: error claro

## CLI
- [ ] `python etapas/0.-generar_solicitud.py --help` sigue OK
- [ ] `python etapas/0.-generar_solicitud.py --mes Julio --año 2026` genera `Solicitud.xlsx` igual que antes

## API
- [ ] `POST /interactive/sessions` con `stage_num=0` inicia sesión y emite eventos igual que antes
- [ ] `GET /operations/stages/0/options?year=2026&month=Julio` sin cambios

## Frontend
- [ ] Paso 0 (Generar Solicitud) inicia, muestra progreso y termina igual que antes de la migración

## Excel
- [ ] `Solicitud.xlsx` y `BD-DOCENTES.xlsx` se generan/actualizan igual que antes

## Regresión
- [ ] `pytest tests/test_stages_migradas.py tests/test_session_log.py -q`
- [ ] `pytest tests/test_arrastre_provisionados.py tests/test_sync_solicitud_db.py -q`
- [ ] `pytest tests/test_cli_entrypoints.py -q` (si existe cobertura de etapa 0)

## Casos borde
- [ ] Docentes no encontrados en BD sin `--csv-nuevos-docentes` en modo no interactivo → error claro (sin cambio)

## Automatizado
- [ ] `pytest tests/test_stages_migradas.py tests/test_session_log.py -q`

## Veredicto
PASS — implementar tras tests verdes
