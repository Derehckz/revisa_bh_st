#!/bin/bash
cd "$(dirname "$0")"
exec bash scripts/start-bh.sh --restart "$@"
