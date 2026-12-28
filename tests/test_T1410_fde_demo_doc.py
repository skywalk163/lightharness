# -*- coding: utf-8 -*-
"""T-1410 验收：可演示 Demo 约定 + examples/fde_demo/ 离线标准件（静态断言）。

覆盖：
  * docs/可演示Demo约定.md 含关键约定（离线 / 模拟大模型 / manifest / 退出码 / 回环 / demo_ref / 边界）；
  * examples/fde_demo/demo.json 字段齐全且合法 JSON（name/description/cmd/smoke/timeout_s）；
  * examples/fde_demo/README.md、expected.txt、入口脚本存在；
  * demo.json 里的命令不含真实 key / 外网 URL；引用的本地文件都存在；
  * 入口脚本静态检查：只连回环、用模拟大模型、--port 0、无真实 key / 外网 URL、语法可编译。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "可演示Demo约定.md"
DEMO_DIR = ROOT / "examples" / "fde_demo"
MANIFEST = DEMO_DIR / "demo.json"
README = DEMO_DIR / "README.md"
EXPECTED = DEMO_DIR / "expected.txt"
ENTRY = DEMO_DIR / "run_demo.py"
LIGHT = DEMO_DIR / "business_view_demo.light"

EXTERNAL_URL_RE = re.compile(r"https?://(?!(?:127\.0\.0\.1|localhost|\[::1\])(?::|/|$))[\w.-]+")
REAL_KEY_RE = re.compile(r"sk-[A-Za-z0-9]{8,}|api[_-]?key\s*[:=]\s*['\"]?[A-Za-z0-9._-]{12,}", re.I)


def _cmd_tokens(cmd) -> list[str]:
    if isinstance(cmd, str):
        return cmd.split()
    assert isinstance(cmd, list)
    return [str(x) for x in cmd]


def test_doc_exists_with_key_conventions():
    assert DOC.is_file(), "缺 docs/可演示Demo约定.md"
    text = DOC.read_text(encoding="utf-8")
    for needle in ("离线", "模拟大模型", "manifest", "demo.json", "退出码", "固定输出标记",
                   "回环", "expected.txt", "demo_ref", "不等于生产部署", "不消耗真实 token",
                   "name", "description", "cmd", "smoke", "timeout_s", "端口"):
        assert needle in text, f"约定文档缺少关键约定：{needle}"
    assert "127.0.0.1" in text
    assert "demo_smoke.py" in text


def test_manifest_valid_and_fields():
    assert MANIFEST.is_file(), "缺 examples/fde_demo/demo.json"
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for key in ("name", "description", "cmd", "smoke", "timeout_s"):
        assert key in data, f"demo.json 缺字段：{key}"
    assert isinstance(data["name"], str) and data["name"].strip()
    assert isinstance(data["description"], str) and data["description"].strip()
    assert isinstance(data["timeout_s"], int) and not isinstance(data["timeout_s"], bool)
    assert 0 < data["timeout_s"] <= 40
    for key in ("cmd", "smoke"):
        val = data[key]
        assert isinstance(val, (str, list)) and val, f"{key} 必须是非空字符串或列表"
        tokens = _cmd_tokens(val)
        assert len(tokens) >= 2, f"{key} 至少应有解释器 + 脚本"
        assert all(isinstance(t, str) and t for t in tokens)


def test_manifest_commands_no_secrets_or_external_urls():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for key in ("cmd", "smoke"):
        joined = " ".join(_cmd_tokens(data[key]))
        assert not EXTERNAL_URL_RE.search(joined), f"{key} 含外网 URL：{joined}"
        assert not REAL_KEY_RE.search(joined), f"{key} 含疑似真实 key：{joined}"
        assert "DEEPSEEK_API_KEY=" not in joined.upper()
        assert "sk-" not in joined


def test_manifest_referenced_files_exist():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for key in ("cmd", "smoke"):
        for tok in _cmd_tokens(data[key]):
            if tok.endswith((".py", ".light", ".json")) or "/" in tok:
                cand = DEMO_DIR / tok
                assert cand.exists(), f"manifest {key} 引用的文件不存在（相对 demo 目录）：{tok}"
    assert ENTRY.is_file()
    assert LIGHT.is_file()


def test_readme_and_expected_marker():
    assert README.is_file(), "缺 examples/fde_demo/README.md"
    readme = README.read_text(encoding="utf-8")
    for needle in ("run_demo.py", "--smoke", "DEMO_OK fde_business_view_demo",
                   "模拟大模型", "不消耗真实 token", "限制"):
        assert needle in readme, f"README 缺少说明：{needle}"
    assert EXPECTED.is_file(), "缺 examples/fde_demo/expected.txt"
    marker = EXPECTED.read_text(encoding="utf-8").strip()
    assert marker == "DEMO_OK fde_business_view_demo"
    assert marker in readme
    assert marker in LIGHT.read_text(encoding="utf-8"), "固定标记必须由 .light 脚本输出"


def test_entry_script_static_checks():
    text = ENTRY.read_text(encoding="utf-8")
    compile(text, str(ENTRY), "exec")  # 语法可编译

    # 离线：启动模拟大模型 + 端口 0 + 只用回环
    assert "模拟大模型.py" in text
    assert '"--port", "0"' in text or "'--port', '0'" in text
    assert "127.0.0.1" in text and "localhost" in text
    assert "MOCK_LLM_LISTENING" in text
    assert "DEMO_OK fde_business_view_demo" in text
    # 不连外网、不含真实 key
    assert not EXTERNAL_URL_RE.search(text), "入口脚本含外网 URL"
    assert not REAL_KEY_RE.search(text), "入口脚本含疑似真实 key"
    assert "DEEPSEEK_API_KEY" in text  # 覆盖为占位 key
    assert "mock-key" in text
    # 清理子进程
    assert "terminate()" in text and "kill()" in text


def test_light_demo_prints_marker_only_on_success():
    text = LIGHT.read_text(encoding="utf-8")
    assert "DEMO_OK fde_business_view_demo" in text
    assert "DEMO_FAIL fde_business_view_demo" in text
    assert "HARNESS_ENDPOINT" in text
    # 不内置真实端点 / 密钥
    assert not EXTERNAL_URL_RE.search(text)
    assert not REAL_KEY_RE.search(text)