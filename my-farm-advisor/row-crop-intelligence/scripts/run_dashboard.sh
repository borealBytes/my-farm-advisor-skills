#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
APP_PATH="${SKILL_DIR}/src/row_crop_dashboard.py"

if [[ -z "${DATA_PIPELINE_DATA_ROOT:-}" || "${DATA_PIPELINE_DATA_ROOT}" != /* ]]; then
  printf '%s\n' 'Set DATA_PIPELINE_DATA_ROOT to an absolute external runtime path.' >&2
  printf '%s\n' 'Example: export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"' >&2
  exit 2
fi

VENV_DIR="${DATA_PIPELINE_VENV_DIR:-${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv}"
STREAMLIT="${VENV_DIR}/bin/streamlit"
if [[ ! -x "${STREAMLIT}" ]]; then
  printf 'Streamlit executable not found: %s\n' "${STREAMLIT}" >&2
  printf 'Install dependencies with: %s/bin/pip install -r %s/requirements.txt\n' "${VENV_DIR}" "${SKILL_DIR}" >&2
  exit 2
fi

HOST="${STREAMLIT_SERVER_ADDRESS:-0.0.0.0}"
PORT="${STREAMLIT_SERVER_PORT:-8502}"
exec "${STREAMLIT}" run "${APP_PATH}" \
  --server.headless true \
  --server.address "${HOST}" \
  --server.port "${PORT}" \
  -- "$@"
