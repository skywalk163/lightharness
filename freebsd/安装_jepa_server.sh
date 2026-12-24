#!/bin/sh
# 安装并启用 jepa_server rc.d 守护（root 运行，幂等）
#
# 做四件事：
#   1. 停掉现有 nohup/旧实例的 jepa-server（只停进程，不删 /home/workbuddy/jepa.cpp 源码/模型）
#   2. 安装 rc 脚本到 /usr/local/etc/rc.d/jepa_server（chmod 555，与 dsh_web 约定一致）
#   3. 写 /etc/rc.conf.d/jepa_server（jepa_server_enable="YES" 等，幂等覆盖）
#   4. service jepa_server start → 校验 /health 200 且 embed_dim=384 → status 正常
#
# 用法（在 lightharness 仓 freebsd 目录或任意位置）：
#   sudo sh freebsd/安装_jepa_server.sh
# 可用环境变量覆盖：
#   JEPA_SERVER_USER=workbuddy JEPA_SERVER_DIR=/home/workbuddy/jepa.cpp
#   JEPA_SERVER_BIN=$DIR/build/jepa-server JEPA_SERVER_PORT=8080
#   JEPA_SERVER_HEALTH_WAIT=60
#   JEPA_SERVER_MODEL=models/gguf/lejepa-vits16-pretrain-in1k-f16.gguf
#   JEPA_SERVER_WORKERS=2 JEPA_SERVER_THREADS=6

set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
RC_SRC="${SCRIPT_DIR}/jepa_server.rcd"
RC_DST="/usr/local/etc/rc.d/jepa_server"
RC_VAR="/etc/rc.conf.d/jepa_server"
SERVICE_NAME="jepa_server"

JEPA_SERVER_USER="${JEPA_SERVER_USER:-workbuddy}"
JEPA_SERVER_DIR="${JEPA_SERVER_DIR:-/home/workbuddy/jepa.cpp}"
JEPA_SERVER_BIN="${JEPA_SERVER_BIN:-${JEPA_SERVER_DIR}/build/jepa-server}"
JEPA_SERVER_PORT="${JEPA_SERVER_PORT:-8080}"
JEPA_SERVER_HEALTH_WAIT="${JEPA_SERVER_HEALTH_WAIT:-60}"
JEPA_SERVER_MODEL="${JEPA_SERVER_MODEL:-models/gguf/lejepa-vits16-pretrain-in1k-f16.gguf}"
JEPA_SERVER_WORKERS="${JEPA_SERVER_WORKERS:-2}"
JEPA_SERVER_THREADS="${JEPA_SERVER_THREADS:-6}"

log() { echo "[安装_jepa_server] $*"; }
die() { echo "[安装_jepa_server] 错误: $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "需要 root 运行（例：sudo sh $0）"
[ -f "$RC_SRC" ] || die "找不到 rc 脚本源：$RC_SRC"
[ -d "$JEPA_SERVER_DIR" ] || die "找不到 jepa.cpp 目录：$JEPA_SERVER_DIR"
[ -x "$JEPA_SERVER_BIN" ] || die "找不到可执行文件：$JEPA_SERVER_BIN（先编译 jepa.cpp）"
id "$JEPA_SERVER_USER" >/dev/null 2>&1 || die "用户不存在：$JEPA_SERVER_USER"

# ---- 1. 停掉现有 nohup/旧 rc 实例（幂等；不删源码/模型） ----
if [ -f "$RC_DST" ]; then
    log "停止已有 rc 实例（若在运行）…"
    service "$SERVICE_NAME" stop >/dev/null 2>&1 || true
elif service "$SERVICE_NAME" onestatus >/dev/null 2>&1; then
    service "$SERVICE_NAME" stop >/dev/null 2>&1 || true
fi
if pgrep -f "[j]epa-server.*--port ${JEPA_SERVER_PORT}" >/dev/null 2>&1; then
    log "停止现有 nohup/残留 jepa-server（--port ${JEPA_SERVER_PORT}）…"
    pkill -f "[j]epa-server.*--port ${JEPA_SERVER_PORT}" 2>/dev/null || true
    _i=0
    while [ "$_i" -lt 15 ]; do
        if ! pgrep -f "[j]epa-server.*--port ${JEPA_SERVER_PORT}" >/dev/null 2>&1; then
            break
        fi
        sleep 1
        _i=$((_i + 1))
    done
    if pgrep -f "[j]epa-server.*--port ${JEPA_SERVER_PORT}" >/dev/null 2>&1; then
        log "进程未退出，发送 SIGKILL…"
        pkill -9 -f "[j]epa-server.*--port ${JEPA_SERVER_PORT}" 2>/dev/null || true
        sleep 1
    fi
fi
rm -f "${JEPA_SERVER_DIR}/jepa_server.pid"

# ---- 2. 安装 rc 脚本（chmod 555） ----
mkdir -p /usr/local/etc/rc.d
install -m 555 -o root -g wheel "$RC_SRC" "$RC_DST"
log "已安装 $RC_DST（chmod 555）"

# ---- 3. 写 /etc/rc.conf.d/jepa_server（幂等覆盖） ----
mkdir -p /etc/rc.conf.d
cat > "$RC_VAR" <<EOF
# 由 lightharness/freebsd/安装_jepa_server.sh 写入（幂等）
jepa_server_enable="YES"
jepa_server_user="${JEPA_SERVER_USER}"
jepa_server_dir="${JEPA_SERVER_DIR}"
jepa_server_bin="${JEPA_SERVER_BIN}"
jepa_server_port="${JEPA_SERVER_PORT}"
jepa_server_model="${JEPA_SERVER_MODEL}"
jepa_server_workers="${JEPA_SERVER_WORKERS}"
jepa_server_threads="${JEPA_SERVER_THREADS}"
jepa_server_health_wait="${JEPA_SERVER_HEALTH_WAIT}"
EOF
chmod 644 "$RC_VAR"
log "已写入 $RC_VAR（jepa_server_enable=YES）"

# ---- 4. 启动并校验 ----
log "启动服务…"
service "$SERVICE_NAME" start || die "service $SERVICE_NAME start 失败（查看 ${JEPA_SERVER_DIR}/jepa-server.log）"
service "$SERVICE_NAME" status

_health=""
_i=0
while [ "$_i" -le "$JEPA_SERVER_HEALTH_WAIT" ]; do
    _health=$(fetch -q -T 3 -o - "http://127.0.0.1:${JEPA_SERVER_PORT}/health" 2>/dev/null || true)
    if [ -n "$_health" ]; then
        break
    fi
    sleep 1
    _i=$((_i + 1))
done
[ -n "$_health" ] || die "启动后 /health 无响应"
echo "$_health" | grep -q '"status":"ok"' || die "/health 未返回 status=ok：$_health"
echo "$_health" | grep -q '"embed_dim":384' || die "/health 未返回 embed_dim=384：$_health"
_model=$(echo "$_health" | sed -n 's/.*"model":"\([^"]*\)".*/\1/p' | head -1)
_dim=$(echo "$_health" | sed -n 's/.*"embed_dim":\([0-9]*\).*/\1/p' | head -1)
log "健康检查通过：model=${_model} embed_dim=${_dim}"
log "安装完成（重复执行幂等；重启自动拉起由 rc.conf + rc.d 保证）"