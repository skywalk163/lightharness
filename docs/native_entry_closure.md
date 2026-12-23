# 原生入口闭包编译基线（T-1244）

## 入口清单

| 入口 | 用途 | 说明 |
|---|---|---|
| `src/总入口.light` | CLI / headless | 支持 `HARNESS_CMD=help/version/dump-config/run`；外部发布命令行参数由 T-1247 收口 |
| `examples/运行Web服务器.light` | Web UI/API | 静态 `webui/`、会话持久化、mock/真实客户端 |

闭包规模随 light main 变化，由探针每次实测记录（不手工维护数字）。

## 探针

```bash
python tools/native_entry_compile_probe.py --json --out-dir /tmp/lh_probe
```

- 调用 `native_stubs.dual_track.compile_native_light`（LLVM typed 后端，`optimize_level=0`，不改业务源码）。
- 输出 JSON 字段：`generated_at/platform/system/machine/python/clang/clang_bin/light_merge/out_dir/entries/all_ok`；
  每个入口记录 `entry/artifact/ok/bytes/seconds/error`。
- 退出码：两个入口都 OK → 0，任一失败 → 非 0。
- worktree 布局下无兄弟 light 仓时，探针按 `LIGHT_MERGE` → 兄弟目录 → `/Users/skywalk/dswork/light` 等候选补找；
  仍找不到时 FAIL 并写明原因。

## 门禁

`tests/unit/test_native_entry_compile_probe.py`：

1. 两个入口真编译 OK、产物非空、JSON 字段齐全；
2. CLI 产物 `HARNESS_CMD=help` 烟测退出码 0 且打印「lightharness CLI 用法」；
3. 不存在入口的失败路径返回非 0 且 JSON 可解析。

## 当前前提

- light 编译器需含 T-1242（文本遮蔽/读取N字节/写入输出/IR 编号）与 T-1243（clang<15 自动 opaque-pointers）。
- macOS 自带 Apple clang 14 已由 T-1243 默认支持，无需手动设 `LIGHT_CLANG`。
