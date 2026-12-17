# 批 A 剩余阻塞收口清单（建议另立卡）

- 日期：2026-12-17
- 来源：批 A 泳道 2（T-0984/0987/0990/0993/0996/0999/1002/1005/1008/1011）执行回报 + `docs/native_batchA_acceptance.md`
- 说明：本清单只登记**非本批子卡可解决**的门面/编译器/运行时缺口，不改业务语义、不造空壳；建议按下列卡片拆分另立 Hive 卡。

## 1. 缺门面：Python 生态导入无法在原生腿编译

| 建议卡 | 缺口 | 影响文件/行 | 证据 | 建议去向 |
|---|---|---|---|---|
| 门面-新01 | `threading` 无同名门面（`Lock`/`Thread`/`local` 及对象方法） | `src/mcp客户端.light:23/53/71`；`src/工具_路径安全.light:21/25`；`stdlib/代理运行时.light:43/341/730-736/754-756` | 原生编译 `NativeImportError: '...' 导入了 Python 生态/标准库模块 'threading'`；`stdlib/线程.light` 为 decl 0 空壳 | 补纯光明 `threading` 门面（Lock/Thread/local 最小面）或批准可验证光明替代；补后重跑 T-0984/0996/1005 |
| 门面-新02 | `subprocess` 无同名门面（`Popen`/`PIPE`/`STDOUT`/流读写） | `src/mcp客户端.light:22/65/71` | 原生编译 `NativeImportError: ... 'subprocess'` | 补纯光明子进程门面（与 `进程/外部命令` 统一规划）或立项降级策略 |
| 门面-新03 | `os.replace`、`os.getpid` 不在 os 门面（`os` 仅 getenv/setenv） | `src/会话存储.light:90/195` | 属性式残留 2 命中；原生腿无 replace/getpid 段落 | 扩 os 门面或批准经验证光明替代（`路径运算/操作系统` 已用于其余 os.path 调用） |

## 2. 传递依赖 decl 0 空壳（阻止逐文件原生编译）

| 建议卡 | 空壳模块 | 影响卡/文件 | 证据 | 建议 |
|---|---|---|---|---|
| 门面-新04 | `stdlib/随机.light` | T-0987 `src/会话存储.light` | `NativeImportError: 模块 '随机' ... 是 decl 0 空壳（实现在同名 .py）` | 以纯光明实现 `随机` 或明确允许的 `random` 门面补齐 |
| 门面-新05 | `stdlib/字符串处理.light` | T-0993 `src/工具.light` 等 | 同上（`字符串处理`） | 纯光明实现或重建门面；完成后再跑批 A 逐文件编译 |
| 门面-新06 | `stdlib/外部命令.light` | T-0999 `src/插件安装.light` 等 | 同上（`外部命令`） | 与 subprocess 门面合并规划（统一进程执行边界） |

## 3. 原生运行时/编译器缺陷（非门面）

| 建议卡 | 缺陷 | 最小复现/证据 | 影响 |
|---|---|---|---|
| 原生-新01 | `open(...).readline()` 原生运行返回 `空`，`当 行 != ""` 循环挂起 | T-1002 `stdlib/JSONL.light` 原生冒烟：写 `{"a": 1}` 成功，读文件挂起；`open` 测试 `LINE=空` | 原生腿 JSONL/文本读路径不可用；源码腿正常 |
| 原生-新02 | 类内校验比较结果异常：`模式校验器.校验(123, {"type":"string"})` 原生返回 通过=真 | T-1011 原生冒烟 `TYPE_BAD=真`、`OK/BAD/EMPTYMATCH` 全真；直接 `re_搜索("[0-9]+","abcdef")==空` 原生输出 真（re 门面本体正常） | 原生腿模式校验逻辑失真；需编译/运行时侧排查 |
| 编译-新01 | 旧 FreeBSD 校验环境 `最后索引` 未定义（T-0971 已在最新 light 修） | T-0990 原生编译 `NotImplementedError: 未定义的段落：最后索引`（`/home/workbuddy/light-merge` 旧副本） | 用最新 light 编译器复测包清单，确认已消账；未消则回编译器线 |

## 4. 建议收口顺序

1. 先立 **门面-新04/05/06**（传递空壳）→ 批 A 一批文件恢复原生可编译，复跑 `docs/native_batchA_acceptance.md` 逐文件表。
2. 再立 **门面-新01/02/03**（threading/subprocess/os 扩展）→ 解 T-0984/0987/0996/1005 的剩余属性式与原生阻塞。
3. 平行立 **原生-新01/02**（JSONL 读、模式校验器）→ 解两腿对拍阻塞。
4. 每张新卡沿用 T-0930 §4 回报模板，禁止在子卡内私自造门面/空壳；合并前回归 `tests/unit/test_light_re_alias_fallback.py` 与批 A 门禁。
