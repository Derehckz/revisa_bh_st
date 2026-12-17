#!/bin/bash
# Arranque en macOS: PostgreSQL local (si está instalado en ~/.local) + API + UI.
# Uso: bash scripts/start-bh.sh [--restart] [--no-browser] [--rebuild] [--port 8000]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"

PORT=8000
RESTART=0
NO_BROWSER=0
REBUILD=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --restart) RESTART=1 ;;
    --no-browser) NO_BROWSER=1 ;;
    --rebuild) REBUILD=1 ;;
    --port)
      PORT="${2:-}"
      shift
      ;;
    *)
      echo "Opción desconocida: $1" >&2
      exit 1
      ;;
  esac
  shift
done

export PATH="$HOME/.local/bin:$HOME/.local/boletas/node/bin:$HOME/.local/boletas/pgsql/bin:$PATH"

PG_BIN="$HOME/.local/boletas/pgsql/bin"
PG_DATA="$HOME/.local/share/boletas-honorarios/pgdata"
PG_LOG="$HOME/.local/share/boletas-honorarios/postgres.log"
# Solo el servidor embebido necesita sus librerías. Si se exportan al proceso
# de Python, psycopg carga un libpq viejo y no puede conectar.
pg_with_libs() {
  if [[ -d "$HOME/.local/boletas/pgsql/lib" ]]; then
    DYLD_LIBRARY_PATH="$HOME/.local/boletas/pgsql/lib${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}" "$@"
  else
    "$@"
  fi
}

mkdir -p "$ROOT/logs"

echo ""
echo "=== Boletas Honorarios ==="
echo "Carpeta: $ROOT"

if [[ ! -f "$ROOT/.env" ]]; then
  echo "AVISO: no hay .env. Copia .env.example y define BH_API_KEY."
fi

if [[ "$RESTART" -eq 1 ]]; then
  # Da tiempo a que la API termine de responder antes de cortar el puerto.
  sleep 1
  bash "$SCRIPT_DIR/stop-bh.sh" || true
fi

ensure_postgres() {
  if [[ ! -x "$PG_BIN/pg_ctl" || ! -d "$PG_DATA" ]]; then
    return 0
  fi
  if pg_with_libs "$PG_BIN/pg_ctl" -D "$PG_DATA" status >/dev/null 2>&1; then
    echo "PostgreSQL ya está en marcha."
    return 0
  fi
  echo "Iniciando PostgreSQL…"
  pg_with_libs "$PG_BIN/pg_ctl" -D "$PG_DATA" -l "$PG_LOG" start
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    if pg_with_libs "$PG_BIN/pg_ctl" -D "$PG_DATA" status >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.5
  done
  echo "AVISO: PostgreSQL no respondió. Revisa $PG_LOG" >&2
}

ensure_postgres

DIST_INDEX="$ROOT/frontend/dist/index.html"
need_build=0
if [[ "$REBUILD" -eq 1 || ! -f "$DIST_INDEX" ]]; then
  need_build=1
elif [[ -d "$ROOT/frontend/src" ]]; then
  if find "$ROOT/frontend/src" "$ROOT/frontend/index.html" "$ROOT/frontend/package.json" \
      -newer "$DIST_INDEX" -print -quit 2>/dev/null | grep -q .; then
    need_build=1
    echo "La interfaz tiene cambios nuevos: se reconstruye frontend/dist."
  fi
fi

if [[ "$need_build" -eq 1 ]]; then
  if ! command -v npm >/dev/null 2>&1; then
    echo "ERROR: no está npm. Instala Node.js 18+ y reintenta." >&2
    exit 1
  fi
  pushd "$ROOT/frontend" >/dev/null
  if [[ ! -d node_modules ]]; then
    echo "npm install…"
    npm install
  fi
  echo "Construyendo interfaz (npm run build)…"
  npm run build
  popd >/dev/null
fi

if [[ -x "$ROOT/.venv/bin/python" ]]; then
  PYTHON="$ROOT/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="$(command -v python3)"
else
  echo "ERROR: no se encontró Python. Crea .venv con Python 3.12." >&2
  exit 1
fi
echo "Python: $PYTHON"

export PYTHONPATH="$ROOT:$ROOT/lib"

port_busy() {
  lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1
}

if port_busy; then
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
    echo "Ya hay un servidor listo en :$PORT"
    if [[ "$NO_BROWSER" -eq 0 ]]; then
      open "http://127.0.0.1:$PORT/"
    fi
    echo "URL: http://127.0.0.1:$PORT/"
    exit 0
  fi
  echo "Puerto :$PORT ocupado pero /health no responde. Usa scripts/stop-bh.sh" >&2
  exit 1
fi

echo "Iniciando API + UI en http://127.0.0.1:$PORT …"
: > "$ROOT/logs/uvicorn.log"
: > "$ROOT/logs/uvicorn.err"
# Nueva sesión: el servidor sigue vivo cuando se cierra la terminal.
"$PYTHON" - "$PYTHON" "$ROOT" "$PORT" <<'PY'
import os
import subprocess
import sys

python, root, port = sys.argv[1:]
env = os.environ.copy()
env["PYTHONPATH"] = root + os.pathsep + os.path.join(root, "lib")
log = open(os.path.join(root, "logs", "uvicorn.log"), "a")
err = open(os.path.join(root, "logs", "uvicorn.err"), "a")
proc = subprocess.Popen(
    [python, "-m", "uvicorn", "api.app:app", "--host", "127.0.0.1", "--port", port],
    cwd=root,
    env=env,
    stdout=log,
    stderr=err,
    start_new_session=True,
)
with open(os.path.join(root, "logs", "uvicorn.pid"), "w", encoding="utf-8") as fh:
    fh.write(str(proc.pid))
PY

ready=0
for _ in $(seq 1 90); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 0.5
done

if [[ "$ready" -ne 1 ]]; then
  echo "ERROR: el servidor no respondió a tiempo." >&2
  echo "--- logs/uvicorn.err ---" >&2
  tail -n 80 "$ROOT/logs/uvicorn.err" >&2 || true
  exit 1
fi

echo "OK - servidor listo."
echo "URL: http://127.0.0.1:$PORT/"
echo "Primera vez: Ajustes -> pega BH_API_KEY del .env"
echo "Detener: bash scripts/stop-bh.sh"
if [[ "$NO_BROWSER" -eq 0 ]]; then
  open "http://127.0.0.1:$PORT/"
fi
