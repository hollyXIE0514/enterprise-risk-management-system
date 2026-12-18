#!/usr/bin/env bash
# 本机答辩演示启动：SQLite 单场景（宁波海辰，GL 4/4，关账 7/7）
set -u
cd "$(dirname "$0")"
PORT="${HAA_PORT:-8787}"
lsof -ti :"$PORT" 2>/dev/null | xargs kill -9 2>/dev/null || true
sleep 1
nohup env HAA_DB="$PWD/server/haa_defense.db" HAA_PORT="$PORT" HAA_MODE=connected \
  /tmp/pgvenv/bin/python -m server.app --host 0.0.0.0 --port "$PORT" --no-demo \
  > /tmp/haa-defense.log 2>&1 &
echo "started: http://127.0.0.1:$PORT/"
echo "log: /tmp/haa-defense.log"
