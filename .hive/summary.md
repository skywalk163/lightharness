# T-1309 启动修复：同时存在 light / light-merge 时优先 light-merge（网页打不开）

## 结论
`python 运行.py examples/运行Web服务器.light` 显示「web 服务已启动」但网页打不开的直接原因：**`运行.py` 默认优先挑了本机旧的 `../light` 检出**（2026-11-11，落后 origin/main 254 提交），它的 `src/code_generator.py` 没有 `类型名` 内建映射（`'类型名': 'lambda x: type(x).__name__'`，T-0790 才补），于是 `stdlib/选择器.light` 的 `类型名(e)` 被生成成裸调用；服务启动后 accept 遇 EAGAIN 调 `是否愿等读` → `NameError: name '类型名' is not defined`，`处理循环` 任务异常退出，端口在听但没人处理请求。本机 `../light-merge`（2026-12-19）带 `类型名` 映射，用它启动 `/api/health` 200、首页 200。

## 改动文件（git diff --stat）
```
 CHANGELOG.md                                  | 7 +++++++
 scripts/互举反跑.py                            | 3 ++-
 tests/conftest.py                             | 4 +++-
 tests/test_T1186_DSH真实生态.py               | 5 +++--
 运行.py                                        | 5 ++++-
 tests/test_T1309_compiler_pick.py（新）       | 6 用例
```

## 实现要点
- `运行.py::_find_light_merge`：候选 `../light-merge` 提前到 `../light` 之前，注释说明旧 light 可能缺新内建（如 `类型名`）且启动更慢。
- 三处同口径同步（换一处要同步另一处）：`tests/conftest.py`、`scripts/互举反跑.py`、`tests/test_T1186_DSH真实生态.py`（`lightplugin` 兄弟目录与 `~/dswork` 两组候选都把 `light-merge` 放 `light` 前）。
- 未改 `/Users/skywalk/dswork/light` 与 `/Users/skywalk/dswork/light-merge` 两个编译器仓本身；显式 `LIGHT_MERGE` 仍最优先；只有 `light` 的布局行为不变。
- `tests/test_T1309_compiler_pick.py`：临时假布局（`tmp/lightharness` + `tmp/light/src` + `tmp/light-merge/src`）子进程真加载各入口的 `_find_light_merge`：
  1) 运行.py 默认选 light-merge；2) 显式 LIGHT_MERGE=light 仍优先；3) 只有 light 时回落 light；4) conftest 同口径；5) 互举反跑同口径；6) T1186 候选表顺序。

## 验证输出
1) `python -m pytest -q tests/test_T1309_compiler_pick.py`：
```
......                                                                   [100%]
6 passed in 4.75s
```

2) 修复前（默认旧 `../light`）实测：启动后输出 `NameError: name '类型名' is not defined`，`Task exception was never retrieved`，HTTP 无法访问。
3) 修复后（`LIGHT_MERGE=/Users/skywalk/dswork/light-merge` 验证）：冷启动 37.46s，热启动 6.57s；`/api/health` 200 `{"status": "ok", ...}`，`/` 200 HTML，输出无 Traceback。
4) 注：本机旧的 `./light` 工作区还落后 254 个提交（且有用户未提交 README.md），我未改动它；后续用户可自行 `git -C ../light pull`。
