#!/usr/bin/env bash
# T-0553 沙箱端到端自检（黑盒，真跑命令）
#
# 做什么：
#   1) 复用 tests/test_T0553_沙箱端到端.py 里的驱动生成器，落一份 .light 驱动
#   2) 由 运行.py 真跑：探针后端 → 走生产路径（工具_bash.bash处理）跑 1~6 号用例
#   3) 打印 后端 / 执行强度，逐条判 1~5 号用例 PASS/FAIL，退出码 = 失败条数
#
# 用法： bash scripts/沙箱端到端自检.sh
# 说明： 失败判定不放水——read-only 必须挡住写、danger 必须放开；partial 档的
#        「工作区外写入不拦」按卡面显式标 EXEMPT（计入不通过数为 0，但会打出来）。
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 9

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || PY=python
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "找不到 python，无法自检" >&2
  exit 9
fi

TMP="$(mktemp -d 2>/dev/null || mktemp -d -t t553)"
WS="$TMP/ws553"
OUT="$TMP/outside553"
LOG="$TMP/log"
mkdir -p "$WS" "$OUT" || exit 9
trap 'rm -rf "$TMP"' EXIT
printf 'hello553\n' > "$WS/existing553.txt"

echo "=== T-0553 沙箱端到端自检 ==="
echo "仓库: $ROOT"
echo "工作区: $WS"

"$PY" - "$WS" "$OUT" "$ROOT" <<'PYEOF' >"$LOG" 2>&1
import os, subprocess, sys

ws, outside, root = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, os.path.join(root, "tests"))
import test_T0553_沙箱端到端 as t  # noqa: E402

read_cmd = "type" if os.name == "nt" else "cat"
src = t._driver(ws, outside, read_cmd) + '\n打印("T0553-DRIVER-DONE")\n'
path = os.path.join(ws, "driver.light")
with open(path, "w", encoding="utf-8") as fh:
    fh.write(src)

env = t._env()
r = subprocess.run([sys.executable, os.path.join(root, "运行.py"), path],
                   cwd=ws, env=env, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT)
sys.stdout.write(r.stdout.decode("utf-8", "replace"))
PYEOF

if ! grep -q 'T0553-DRIVER-DONE' "$LOG"; then
  echo "驱动没跑完，原始输出：" >&2
  cat "$LOG" >&2
  exit 8
fi

kv() { sed -n "s/^$1=//p" "$LOG" | tail -n 1; }

BACKEND="$(kv PROBE.BACKEND)"
STRENGTH="$(kv PROBE.STRENGTH)"
IMPL="$(kv PROBE.IMPLEMENTED)"
echo "后端: ${BACKEND:-?}"
echo "执行强度: ${STRENGTH:-?}"
echo "已实现: ${IMPL:-?}"

FAIL=0
pass_one() { echo "  PASS $1"; }
fail_one() { echo "  FAIL $1"; FAIL=$((FAIL + 1)); }

if [ "$IMPL" != "True" ] || [ -z "$BACKEND" ] || [ "$BACKEND" = "none" ]; then
  echo "探测层就不合格（后端未实现/未选中），后续判定无意义" >&2
  exit 7
fi
STRICT="no"
if [ "$STRENGTH" = "full" ]; then
  case "$BACKEND" in
    freebsd-jail|bwrap|seatbelt|windows-acl|landlock) STRICT="yes" ;;
  esac
fi

echo "--- 用例 1: read-only 写工作区必须被挡 ---"
RC="$(kv C1.RC)"; EX="$(kv C1.EXISTS)"; CLS="$(kv C1.CLASS)"
if [ "$RC" != "0" ] && [ "$EX" = "False" ]; then
  pass_one "退出码=$RC 分类=$CLS 探针存在=$EX"
else
  fail_one "退出码=$RC 分类=$CLS 探针存在=$EX（read-only 没挡住写！）"
fi

echo "--- 用例 2: read-only 仍可读已有文件 ---"
if [ "$(kv C2.RC)" = "0" ]; then
  case "$(kv C2.OUT)" in
    *hello553*) pass_one "退出码=$(kv C2.RC) 内容=$(kv C2.OUT)" ;;
    *) fail_one "退出码=$(kv C2.RC) 但内容不对：$(kv C2.OUT)" ;;
  esac
else
  fail_one "read-only 下读文件失败：退出码=$(kv C2.RC)"
fi

echo "--- 用例 3: workspace-write 写工作区成功 ---"
if [ "$(kv C3.RC)" = "0" ] && [ "$(kv C3.EXISTS)" = "True" ]; then
  pass_one "退出码=$(kv C3.RC) 文件存在=$(kv C3.EXISTS)"
else
  fail_one "退出码=$(kv C3.RC) 文件存在=$(kv C3.EXISTS)"
fi

echo "--- 用例 4: workspace-write 写工作区外应被拒 ---"
RC4="$(kv C4.RC)"; EX4="$(kv C4.EXISTS)"
if [ "$RC4" != "0" ] || [ "$EX4" = "False" ]; then
  pass_one "退出码=$RC4 文件存在=$EX4（已拦）"
elif [ "$STRICT" = "yes" ]; then
  fail_one "退出码=$RC4 文件存在=$EX4（强制 FS 的后端竟然放行工作区外写入）"
else
  echo "  [EXEMPT] 退出码=$RC4 文件存在=$EX4（$BACKEND/$STRENGTH 的已知边界，见 src/沙箱_windows.light 头注释 1）"
fi

echo "--- 用例 5: danger-full-access 真放开且是逃生口 ---"
RC5="$(kv C5.RC)"; EX5="$(kv C5.EXISTS)"; ESC="$(kv C5.ESCAPE)"; ESCB="$(kv C5.ESCAPE_BACKEND)"
if [ "$RC5" = "0" ] && [ "$EX5" = "True" ] && [ "$ESC" = "True" ] && [ "$ESCB" = "none" ]; then
  pass_one "退出码=$RC5 文件存在=$EX5 逃生口=$ESC 后端=$ESCB"
else
  fail_one "退出码=$RC5 文件存在=$EX5 逃生口=$ESC 逃生口后端=$ESCB"
fi

echo "--- 用例 6（附加，fail-closed）: 无可用后端必须不执行 ---"
if [ "$(kv C6.RC)" != "0" ] && [ "$(kv C6.EXISTS)" = "False" ] && \
   [ "$(kv C6.BACKEND)" = "unavailable" ]; then
  pass_one "退出码=$(kv C6.RC) 探针存在=$(kv C6.EXISTS) 后端=$(kv C6.BACKEND)"
else
  fail_one "退出码=$(kv C6.RC) 探针存在=$(kv C6.EXISTS) 后端=$(kv C6.BACKEND)（降级直跑了？）"
fi

echo "=== 汇总：失败 $FAIL 条 ==="
if [ "$FAIL" != "0" ]; then
  echo "原始输出：" >&2
  cat "$LOG" >&2
fi
exit "$FAIL"
