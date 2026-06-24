#!/bin/sh
set -e
cd "$(dirname "$0")/.."

PORT="${APP_PORT:-8000}"
if [ -f .env ]; then
  val=$(grep -E '^APP_PORT=' .env 2>/dev/null | cut -d= -f2 | tr -d ' "\r' || true)
  [ -n "$val" ] && PORT="$val"
fi

# 避免本地 uvicorn 占用端口，导致请求进旧进程（登录 405）
if command -v lsof >/dev/null 2>&1; then
  for pid in $(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null || true); do
  cmd=$(ps -p "$pid" -o comm= 2>/dev/null || echo unknown)
  case "$cmd" in
    *docker*|*com.docker*|*vpnkit*|*limactl*)
      continue
      ;;
    *)
      echo "⚠  端口 ${PORT} 已被占用: PID ${pid} (${cmd})"
      echo "   这会导致登录接口返回 Method Not Allowed（请求未进入 Docker）"
      echo "   请先执行: kill ${pid}"
      echo "   或换端口: APP_PORT=8001 pnpm start"
      exit 1
      ;;
  esac
  done
fi

docker compose up -d --build

echo ""
echo "=========================================="
echo "  智能标书平台 已后台启动"
echo "=========================================="
echo "  登录页:   http://localhost:${PORT}/login"
echo "  前端:     http://localhost:${PORT}"
echo "  后端 API: http://localhost:${PORT}/api"
echo "  API 文档: http://localhost:${PORT}/docs"
echo "  健康检查: http://localhost:${PORT}/health"
echo "=========================================="
echo ""
echo "  默认管理员: admin / admin123"
echo ""
echo "  查看日志: pnpm logs"
echo "  停止服务: pnpm stop"
echo ""
