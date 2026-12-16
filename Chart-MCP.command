#!/bin/zsh
# Chart-MCP. Double-click to open. It runs in this window, and closing the window stops it.
cd "$(dirname "$0")" || exit 1
port=${CHART_MCP_PORT:-8865}
if curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$port/api/state"; then
  echo "Chart-MCP is already running. Opening it."
  open "http://localhost:$port"
  exit 0
fi
if [ ! -x .venv/bin/python ]; then
  command -v uv >/dev/null || { echo "Chart-MCP needs uv the first time. Get it at https://docs.astral.sh/uv/"; read -k1; exit 1; }
  echo "Setting up. This happens once."
  uv sync --no-dev || { echo "Setup didn't finish."; read -k1; exit 1; }
fi
printf '\e]0;Chart-MCP\a'
exec .venv/bin/python -u -m chart_mcp.server "$@"
