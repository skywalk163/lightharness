# ADR-3C2b lightharness TLS 门面（原生适配 + 健康字段 + 边界修订）

- 任务卡：T-1868（阶段 3 第二波，3C2b；依赖 T-1867 / 3C2a）
- 日期：2027-01-02
- 平台：macOS x86_64 开发机；Windows/Linux/FreeBSD 未实机运行（仅契约/静态检查）
- 改动范围（仅任务卡 paths）：
  - `stdlib/流式TLS.light`
  - `src/原生入口.light`
  - `src/web服务器.light`
  - `docs/native_runtime_boundaries.md`
  - `docs/独立化/ADR-3C2b-lightharness-TLS门面.md`（本文件）
  - `tests/test_light_indep_3c2b.py`

## 1. 目标与结论

把 lightharness 的 TLS 门面从“原生腿一律抛 TLS 不可用”升级为基于 3C2a（T-1867）生产 TLS
原语（POSIX mbedTLS / Windows Schannel）的薄适配层，同时保留 Python 腿的运行时注入 ssl
语义；同步把 health 的 `tls_backend` 枚举扩展为 `mbedtls|schannel|gateway|none` 并按平台/
后端推导实际值；修订 `docs/native_runtime_boundaries.md`，明确 D9（POSIX 直连 mbedTLS）
取代旧的 D2a/D2b 代理/网关策略。

**未改**：light-merge 编译器/runtime（3C2a 在 T-1867 分支，本卡只消费其原语/接口）、
agent-loop、工具注册、沙箱、其他标准库实现；未新增 Python 生态静态依赖（`流式TLS.light`
仍只有 `导入 socket`，无静态 ssl 加载）。

## 2. `stdlib/流式TLS.light` 原生适配

### 2.1 Python 腿（保持 T-1104 兼容）

- 仍通过 `getattr(socket, "__builtins__", 空)` 取 `__import__` 动态加载 ssl（不静态加载 ssl，
  避免原生腿/门禁出现 Python ssl 依赖）；
- 仍保留 `create_default_context` / `check_hostname 为 假` / `CERT_NONE` /
  `load_verify_locations` / `wrap_socket(s, server_hostname=目标)`；
- `是否支持TLS()` 在源码腿返回真（实测 `SUP=True`）；`原生TLS可用()` 在源码腿显式返回假，
  不触发原生原语未定义错误。

### 2.2 原生腿（3C2a 薄适配）

- `原生TLS可用()`：用 `tls_wrap(0, "light-tls-probe.invalid")` + `tls_set_verify` 做零网络
  能力探针（只分配/释放句柄，不做握手/不触碰 fd），stub 返回假，mbedTLS/Schannel 运行返回真。
- `升级TLS连接(s, 目标, 校验证书, 证书列表)`：
  - 原生运行时未启用 TLS → 显式抛 `TLS不可用错误`（保留可读原因，**不返回原 fd、不回退明文**）；
  - `s` 为已连接原生 fd 整数（空则抛 `TLS握手错误`）；
  - `tls_wrap(fd, 目标)`（SNI/主机名）；`tls_set_verify` 默认 1（开启证书校验）；
    校验证书=假 显式调用 `tls_set_verify(..., 0)`（由 runtime 打安全告警）；
  - 证书列表支持单个路径或路径列表，逐项调用 `tls_add_trusted_cert`（显式信任锚）；
  - 非阻塞握手状态机：`socket_set_nonblocking(fd,1)` + `tls_handshake` 循环，
    WANT_READ/WRITE（1/2）用 `tls_want_event` + `poller_create/register/wait` 等待；
    失败清理 `tls_free` 并抛 `TLS握手错误`（透传 mbedTLS/证书校验原因与 flags）；
  - 握手成功返回轻量列表记录 `[句柄, 描述符, 目标]`，由导出函数
    `原生TLS发送` / `原生TLS接收` / `原生TLS设阻塞` / `原生TLS关闭` / `原生TLS描述符`
    操作（`原生TLS发送` 用 `tls_send_n`，`原生TLS接收` 用 `tls_recv` + `tls_recv_status`，
    关闭时 `tls_free` + `socket_close(fd)`）；仍保留 `TLS握手错误`、`SSLWantReadError`、
    `SSLWantWriteError` 类型供上层/选择器识别。
- 原生 codegen/runtime 实测注意（已写入实现注释，后续卡避免踩坑）：
  1. 原生 REF 句柄不能与 `空` 做相等比较（实测 ptr 与 nil 比较恒真），改用
     `tls_set_verify` 返回值判别空句柄；
  2. TLS 句柄存入 dict / 类字段会丢 REF 语义（发送报 `-0x7100`/握手未完成），存入**列表**
     可保持 REF 类型（因此连接记录用列表）；
  3. native codegen 会把 `x.sendall / x.recv / x.close / x.setblocking / x.fileno` 这类
     方法名直接映射成 socket 原语（按 fd 整数取参），自定义 TLS 对象不能用这些方法名；
     原生调用方必须走 `原生TLS*` 导出函数。`stdlib/流式.light` 不在本卡 paths 内，其原生
     调用点迁移与 gate0（codecs 等）阻塞留待后续卡，本卡不重写它。

## 3. 健康字段 `tls_backend`

- `src/原生入口.light`：新增并导出 `TLS后端枚举 = ["mbedtls", "schannel", "gateway", "none"]`，
  `产物入口摘要()` 增加 `tls_backends` 键。
- `src/web服务器.light`：新增并导出 `解析TLS后端(候选, 原生后端)`：
  - 显式 `HARNESS_TLS_BACKEND` 非空且属于枚举 → 原样采用（支持 `mbedtls`/`schannel`/
    `gateway`/`none`）；不在枚举内 → `none`（不回显任意环境值，避免注入/伪造）；
  - 未显式设置：`light-native` + `OS=Windows_NT` → `schannel`；`light-native` + POSIX →
    `mbedtls`；`python-source` → `none`。
- `产物能力清单()` 与 `/api/health` 统一走 `解析TLS后端`，health 字段名不变。

## 4. 边界文档修订（D9 取代 D2a/D2b）

`docs/native_runtime_boundaries.md` 第 1 节改为：POSIX（Linux/FreeBSD/macOS）出站 TLS 直连
随包静态 mbedTLS 3.6.7（3C2a），`tls_backend` 默认 `mbedtls`；Windows 默认 `schannel`；
`gateway` 仅显式覆盖时的可选路径；D2a/D2b 不再强制、作为历史/可选部署保留；缺库/握手失败
显式报错，禁止静默降级明文。第 6 节 health JSON 枚举同步扩展。

## 5. 验证结果（如实记录）

### 5.1 结构/健康/源码腿

- `流式TLS.light`：LF；仅 `导入 socket`；无静态 ssl 加载；旧导出名保留 + 新增原生适配导出；
  Python 腿真实 ssl 语义字符串齐全；原生腿调用 3C2a 原语且保留 stub 显式 `TLS不可用错误`
  （不静默降级）。
- 源码腿探针：`TLS后端枚举=["mbedtls","schannel","gateway","none"]`；
  `解析TLS后端` 覆盖显式合法/非法/源码默认/原生 POSIX/原生 Windows；`产物入口摘要` 含
  `tls_backends`；`产物能力清单` 在 `HARNESS_NATIVE_BACKEND=light-native` + `OS=""` 下
  返回 `mbedtls`。
- `流式TLS.light` 源码腿：`是否支持TLS()=True`、`取SSL模块()!=空`、`原生TLS可用()=False`。

### 5.2 原生运行态（本地自签 CA + Python TLS 服务端）

**验证环境说明**：当前 lightharness 默认 `LIGHT_MERGE`（`~/.hive/wt/doubao-mac/light-merge`
→ `/Users/skywalk/dswork/light-merge`，detached `T-1113`）尚未合入 T-1867 的 3C2a 接线，
因此在该默认树上运行本测试的原生 TLS 正反例会被显式标 **未验证（xfail）**，不冒充通过。
为完成真实原生验证，本卡额外把 `origin/task/T-1867` 树导出到临时目录
`/tmp/light_t1867`，运行其 `scripts/indep_build_tls_static.py build --force` 生成
`build/light_indep/tls/x86_64-apple-macosx`（mbedTLS 3.6.7 三库），并以
`LIGHT_MERGE=/tmp/light_t1867` + clang IR 兼容包装（clang15/Apple clang14 IR 加
`-mllvm -opaque-pointers`）执行本测试的真实原生 TLS 用例：

| 场景 | 原生结果（实测） |
| --- | --- |
| `是否支持TLS()`（mbedTLS runtime） | 真 |
| 自签 CA 显式信任锚 + `localhost` 正例 | 握手成功；`原生TLS发送("HELLO")` → 服务端收到 `b'HELLO'`；`原生TLS接收` 收到 `ECHO:HELLO` |
| 不提供 CA（verify=1） | 握手失败 `TLS握手错误`，`flags=0x00000008`、`The certificate is not correctly signed by the trusted CA`；未发明文，服务端握手失败/重置 |
| 主机名不匹配 `wrong.example`（verify=1） | 握手失败 `TLS握手错误`，`flags=0x00000004`、CN 不匹配；未发明文 |
| 校验证书=假 | 握手成功并完成回显；runtime stderr 输出 `【安全告警】TLS 证书校验已被显式关闭` |
| stub runtime（无 mbedTLS） | `是否支持TLS()=假`、`原生TLS可用()=假`；`升级TLS连接(空,...)` 抛 `TLS不可用错误`（文案含“原生腿”“TLS 握手”），不返回原 fd |

### 5.3 测试命令

```bash
# 当前默认环境（3C2a 尚未合入 light-merge main）：结构与健康/源码腿测试通过，
# 原生运行态用例明确 xfail（未验证，非通过）
python3 -m pytest -q tests/test_light_indep_3c2b.py

# 手动用 T-1867 分支树实测原生运行态（本卡已验证；合入后默认环境将自动全绿）
LIGHT_MERGE=/tmp/light_t1867 LIGHT_CLANG=/tmp/clang14_ir_wrapper.sh \
  python3 -m pytest -q tests/test_light_indep_3c2b.py
```

### 5.4 未验证/边界

- Windows Schannel 实机握手**未验证**（仅静态确认 3C2a 接口与健康枚举契约）；
  Linux/FreeBSD 实际平台同样未验，只在 macOS x86_64 验证 mbedTLS 路径。
- 旧 `tests/unit/test_native_streaming_ssl_cleanup.py` 断言的是 T-1104 旧语义
  （原生 `是否支持TLS` 恒假、`升级TLS连接` 直接抛 TLS 不可用）；本卡按任务卡 paths
  不修改该旧测试。在 stub runtime 下其旧断言仍成立，在 mbedTLS runtime 下“是否支持TLS
  为真”是新语义，旧测试预期需由后续卡同步更新。
- 缺库/缺 clang/缺 3C2a 时测试显式 xfail 并打印“未验证”原因，不写 passed/skip 冒充通过。
