# QA — Épica E10 — Servicio etapa 10 (Revisa carpetas IP/CFT)

## Alcance del cambio
- `lib/stages/stage10/service.py` (`Stage10Service.run(ctx, ui)`)
- Lógica en `lib/stages/stage10/core.py`; `Stage10Context` (`from_args` / `from_api_params`)
- El servicio pasa un `progress_hook` a `ejecutar_trabajos` que emite `progress` y `folder.progress`
- `etapas/10.-revisa_carpetas_ip_cft.py` es un wrapper CLI sobre el servicio

## CLI
- [ ] `python "etapas/10.-revisa_carpetas_ip_cft.py" --help` sigue OK
- [ ] Ejecución real (`--dry-run`) revisa carpetas sin cambios de comportamiento

## API
- [ ] `POST /interactive/sessions` con `stage_num=10` inicia sesión y emite eventos igual que antes
- [ ] Eventos `folder.progress` siguen llegando con `current`/`total` correctos
- [ ] `GET /operations/stages/10/options` sin cambios

## Frontend
- [ ] Paso 10 inicia, muestra la barra de progreso ("Revisando carpetas") y termina igual que antes

## Excel
- [ ] N/A (etapa no toca Excel directamente)

## Regresión
- [ ] `pytest tests/test_stages_migradas.py tests/test_session_log.py -q`
- [ ] `pytest tests/test_stage10_progress.py -q`

## Casos borde
- [ ] `--force` reprocesa carpetas ya marcadas, igual que antes
- [ ] `--ocr` sigue deshabilitado/activado según flag, sin cambios

## Automatizado
- [ ] `pytest tests/test_stages_migradas.py tests/test_stage10_progress.py -q`

## Veredicto
PASS — implementar tras tests verdes
