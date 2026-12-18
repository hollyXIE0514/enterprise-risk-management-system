#!/usr/bin/env bash
# 一键启动：默认宁波海辰虚构场景；--demo 切回六条关系演示数据。
set -euo pipefail
cd "$(dirname "$0")"

# 如果存在 .env，先加载；.env 里可以改 HAA_MODE、端口、数据库
if [ -f .env ]; then
  set -a
  . ./.env
  set +a
fi

PY="${PYTHON:-python3}"
HOST="${HAA_HOST:-127.0.0.1}"
PORT="${HAA_PORT:-8787}"
export HAA_MODE="${HAA_MODE:-standalone}"

RESET=0
FULL=1
SCENARIO=1
LAB=0
for arg in "$@"; do
  case "$arg" in
    --reset) RESET=1 ;;
    --basic) FULL=0; SCENARIO=0 ;;
    --demo) FULL=1; SCENARIO=0 ;;
    --scenario) SCENARIO=1 ;;
    --lab) LAB=1; SCENARIO=0 ;;
    *) echo "未知参数：$arg（支持 --reset / --demo / --basic / --scenario / --lab）" >&2; exit 1 ;;
  esac
done

ARGS=(--host "$HOST" --port "$PORT")

if [ -n "${HAA_DATABASE_URL:-}" ]; then
  echo "数据库：PostgreSQL"
  if [ "$RESET" = "1" ]; then ARGS+=(--reset); fi
  if [ "$LAB" = "1" ]; then ARGS+=(--lab); elif [ "$SCENARIO" = "1" ]; then ARGS+=(--scenario); else
    [ "$FULL" = "1" ] && ARGS+=(--full-seed)
  fi
  echo "运行模式：$HAA_MODE"
  echo "访问地址：http://$HOST:$PORT/"
  exec "$PY" -m server.app "${ARGS[@]}"
fi

DB="${HAA_DB:-server/haa.db}"
mkdir -p "$(dirname "$DB")"
if [ "$RESET" = "1" ]; then
  rm -f "$DB"
fi

if [ ! -f "$DB" ]; then
  echo "首次启动：初始化 SQLite 数据库"
  ARGS+=(--db "$DB" --reset)
  if [ "$LAB" = "1" ]; then ARGS+=(--lab); elif [ "$SCENARIO" = "1" ]; then ARGS+=(--scenario); else
    [ "$FULL" = "1" ] && ARGS+=(--full-seed)
  fi
else
  ARGS+=(--db "$DB")
fi

echo "运行模式：$HAA_MODE"
echo "访问地址：http://$HOST:$PORT/"
exec "$PY" -m server.app "${ARGS[@]}"
