#!/bin/sh
set -e

mkdir -p /app/data /app/data/uploads

if [ ! -f /app/data/.initialized ]; then
  echo ">> 首次启动，初始化知识库示例数据…"
  python scripts/p0_setup.py
  touch /app/data/.initialized
  echo ">> 初始化完成"
fi

exec "$@"
