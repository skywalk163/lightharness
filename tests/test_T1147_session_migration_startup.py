# -*- coding: utf-8 -*-
"""回归：lightharness 启动时旧会话迁移崩溃（路径被重复拼接）。

背景：`python 运行.py examples\\运行Web服务器.light` 在仓库根启动时报
  No such file or directory: '.\\data\\sessions\\.\\data\\sessions\\session_...jsonl'
根因有两处（均在 lightharness 侧）：
  1. stdlib/文件系统.py 顶层定义了两次 文件列表：后一处返回「完整路径」，
     覆盖前一处（与 文件系统.light 原生腿的「只返回条目名」语义不一致）；
     迁移代码 路径连接(旧目录, 名字) 再拼一次目录 → 相对路径被拼成重复目录。
  2. 光明 CLI 下 获取脚本路径() 返回 "light"（sys.argv[0]），Web 入口
     用 路径连接(脚本路径, "..") 推出的 项目根 依赖 cwd；换目录启动时
     找不到仓库根 data/sessions 与 webui。现由 运行.py 导出
     HARNESS_PROJECT_ROOT 绝对路径，入口优先读取它。
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / '运行.py'


def _base_env(extra):
    env = dict(os.environ)
    for key in ('HARNESS_HOME', 'HARNESS_ROOT', 'HARNESS_PROJECT_ROOT',
                'HARNESS_PORT', 'HARNESS_PORT_FILE', 'HARNESS_WEB_UI_DIR'):
        env.pop(key, None)
    env.update({
        'HARNESS_WEB_NO_OPEN': '1',
        'HARNESS_WEB_MOCK': '1',
        'HARNESS_WEB_LIFETIME': '2',
    })
    env.update(extra)
    return env


def test_文件列表_只返回条目名():
    """stdlib Python 腿的 文件列表 必须与原生腿一致（只返回条目名，不拼目录）。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location('_lh_fs_under_test', str(ROOT / 'stdlib' / '文件系统.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        Path(d, 'a.jsonl').write_text('{}', encoding='utf-8')
        assert sorted(mod.文件列表(d)) == ['a.jsonl']


def test_相对路径迁移_不重复拼接目录(tmp_path):
    """旧目录为相对路径（复现用户现场 .\\data\\sessions）时迁移不崩且内容无损。"""
    old_dir = tmp_path / 'data' / 'sessions'
    old_dir.mkdir(parents=True)
    (old_dir / 'session_rel.jsonl').write_text('{"type":"session"}\n', encoding='utf-8')
    (old_dir / '_index.json').write_text('{}', encoding='utf-8')

    probe = tmp_path / 'probe_migrate.light'
    probe.write_text(textwrap.dedent('''\
        从 会话持久化根 导入 迁移旧会话数据
        从 文件系统 导入 路径连接, 读取文件, 文件列表
        设 搬 为 迁移旧会话数据(".", "new_sessions")
        打印 "MOVED=" + 转字符串(搬)
        打印 "LIST=" + 转字符串(文件列表("new_sessions"))
        打印 "CONTENT=" + 读取文件(路径连接("new_sessions", "session_rel.jsonl"))
        '''), encoding='utf-8', newline='\n')

    env = _base_env({'HARNESS_PROJECT_ROOT': str(ROOT)})
    proc = subprocess.run(
        [sys.executable, str(RUNNER), str(probe)],
        cwd=str(tmp_path), env=env, capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=90,
    )
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode == 0, out
    assert 'MOVED=True' in out, out
    assert 'session_rel.jsonl' in out, out
    assert 'CONTENT={"type":"session"}' in out, out
    assert str(tmp_path) not in out.split('LIST=')[1].split('\n')[0], out
    assert (tmp_path / 'new_sessions' / 'session_rel.jsonl').is_file()


def test_任意cwd启动_迁移旧会话并定位webui(tmp_path):
    """从仓库外的 cwd 启动 Web 服务：按 HARNESS_PROJECT_ROOT 迁移旧会话且不崩。"""
    fake_root = tmp_path / 'fakeroot'
    (fake_root / 'webui').mkdir(parents=True)
    old_dir = fake_root / 'data' / 'sessions'
    old_dir.mkdir(parents=True)
    (old_dir / 'session_legacy.jsonl').write_text('{"type":"session"}\n', encoding='utf-8')
    (old_dir / '_index.json').write_text('{"sessions":[]}', encoding='utf-8')

    home = tmp_path / 'home'
    work = tmp_path / 'work'
    work.mkdir()

    env = _base_env({
        'HARNESS_HOME': str(home),
        'HARNESS_PROJECT_ROOT': str(fake_root),
        'HARNESS_WEB_TOKEN': 'tok-test',
    })
    proc = subprocess.run(
        [sys.executable, str(RUNNER), str(ROOT / 'examples' / '运行Web服务器.light')],
        cwd=str(work), env=env, capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=120,
    )
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode == 0, out
    assert 'web 服务已启动' in out, out
    assert '错误' not in out, out
    assert '未找到 webui 目录' not in out, out
    migrated = home / 'sessions'
    assert (migrated / 'session_legacy.jsonl').read_text(encoding='utf-8') == '{"type":"session"}\n'
    assert (migrated / '_index.json').is_file()