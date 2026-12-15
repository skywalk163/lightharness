# -*- coding: utf-8 -*-
"""T-0881：模型面对齐 dsh-v0.3.0-rc.2 的 DeepSeek-V4.1-Flash-1214 能力声明。

被判对象（全部在卡面 paths 内）：
  src/客户端.light            官方窗口 1048576 / deepseek-flash 改名 V4.1 / toolUpdate addition-only
  src/模型信息.light          连接缺省 1000000+256000 / toolUpdate 透传
  src/模型列表缓存.light      清单未变不打日志（上游 3e2bf4b845）
  examples/test_入口默认模型.light、test_设置模型页.light、test_行为对照_LLM.light、
  examples/test_R85_A_模型信息.light        旧名/旧窗口的连带断言

反跑口径（人工真跑过，见 .hive/summary.md）：
  · 把 客户端.light 的 1048576 改回 1000000 → test_目录条目 红；
  · 删掉 模型信息.light 的 toolUpdate 透传 → test_模型信息 红；
  · 去掉 模型列表缓存.light 的「变了」门禁 → test_清单日志 红。
"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 300

DRIVER_CATALOG = '''从 客户端 导入 取模型目录, 按ID取模型
段落 主程():
  设 目录 为 取模型目录()
  设 闪 为 按ID取模型("deepseek-flash")
  设 专 为 按ID取模型("deepseek-v4-pro")
  设 旧 为 按ID取模型("deepseek-v4-flash")
  打印("目录长度=" + 转字符串(列表长度(目录)))
  打印("闪名=" + 闪["name"])
  打印("闪窗=" + 转字符串(闪["contextWindow"]))
  打印("闪工具=" + 闪["toolUpdate"])
  打印("闪模态=" + 序列化JSON(闪["inputModalities"]))
  打印("专窗=" + 转字符串(专["contextWindow"]))
  打印("旧窗=" + 转字符串(旧["contextWindow"]))
主程()'''

DRIVER_MODELINFO = '''从 模型信息 导入 解析模型信息
从 内置核心字典 导入 字典包含键
段落 主程():
  设 连一 为 {"models": [{"id": "deepseek-flash", "name": "DeepSeek-V4.1-Flash", "contextWindow": 1048576, "toolUpdate": "addition-only"}], "defaultContextWindow": 1000000, "maxTokens": 256000, "defaults": {"thinking": "enabled", "reasoningEffort": "high"}}
  设 信一 为 解析模型信息(连一, "deepseek-official", "deepseek-flash")
  打印("一工具=" + 信一["toolUpdate"])
  打印("一窗=" + 转字符串(信一["context"]["contextWindow"]))
  打印("一输=" + 转字符串(信一["defaultMaxTokens"]))
  设 连二 为 {"models": [{"id": "m", "name": "M"}], "defaultContextWindow": 1000000, "maxTokens": 256000, "defaults": {"thinking": "enabled"}}
  设 信二 为 解析模型信息(连二, "p", "m")
  打印("二有工具=" + (如果 字典包含键(信二, "toolUpdate") == 真 则 "Y" 否则 "N"))
  设 连三 为 {"models": [{"id": "m"}], "defaults": {"thinking": "enabled"}}
  设 信三 为 解析模型信息(连三, "p", "m")
  打印("三输=" + 转字符串(信三["defaultMaxTokens"]))
  打印("三窗=" + 转字符串(信三["context"]["contextWindow"]))
主程()'''

DRIVER_SETTINGS = '''从 设置模型页 导入 模型选项区
从 客户端 导入 按ID取模型
段落 主程():
  设 区 为 模型选项区(按ID取模型("deepseek-flash"))
  打印("区窗=" + 转字符串(区["上下文窗口"]))
  打印("区输=" + 转字符串(区["最大输出"]))
主程()'''

DRIVER_CACHE = '''从 模型列表缓存 导入 建模型列表缓存, 启动
段落 主程():
  设 计数 为 {"n": 0}
  设 下个 为 {"条目": [{"id": "a"}], "跳过": 0}
  段落 记信息(文本):
    设 计数["n"] 为 计数["n"] + 1
  段落 记告警(文本):
    打印("WARN=" + 文本)
  段落 加载桩(地址, 凭据):
    返回 下个
  段落 现在桩():
    返回 1000
  设 设置 为 {"url": "https://api.example/models", "maxAgeMs": 600000}
  设 缓存 为 建模型列表缓存()
  启动(缓存, 设置, "凭据甲", 加载桩, 现在桩, 记信息, 记告警)
  打印("首次=" + 转字符串(计数["n"]))
  启动(缓存, 设置, "凭据甲", 加载桩, 现在桩, 记信息, 记告警)
  打印("重复=" + 转字符串(计数["n"]))
  设 下个 为 {"条目": [{"id": "a"}, {"id": "b"}], "跳过": 0}
  启动(缓存, 设置, "凭据甲", 加载桩, 现在桩, 记信息, 记告警)
  打印("变化=" + 转字符串(计数["n"]))
主程()'''


def _run_driver(tmp_path, name, body):
    driver = tmp_path / (name + '.light')
    driver.write_text(body, encoding='utf-8')
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    proc = subprocess.run(
        [sys.executable, RUNNER, str(driver)],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=TIMEOUT_SEC, env=env,
    )
    kv = {}
    for line in proc.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return proc, kv


def _kv(tmp_path, name, body):
    proc, kv = _run_driver(tmp_path, name, body)
    assert proc.returncode == 0, '驱动 %s rc=%s\nSTDOUT:\n%s\nSTDERR:\n%s' % (
        name, proc.returncode, proc.stdout[-3000:], proc.stderr[-3000:])
    return kv


@pytest.fixture(scope='module')
def 目录现场(tmp_path_factory):
    return _kv(tmp_path_factory.mktemp('t0881a'), 'catalog', DRIVER_CATALOG)


@pytest.fixture(scope='module')
def 信息现场(tmp_path_factory):
    return _kv(tmp_path_factory.mktemp('t0881b'), 'modelinfo', DRIVER_MODELINFO)


@pytest.fixture(scope='module')
def 设置现场(tmp_path_factory):
    return _kv(tmp_path_factory.mktemp('t0881c'), 'settings', DRIVER_SETTINGS)


@pytest.fixture(scope='module')
def 缓存现场(tmp_path_factory):
    return _kv(tmp_path_factory.mktemp('t0881d'), 'cache', DRIVER_CACHE)


def test_目录条目对齐_models_ts(目录现场):
    """models.ts：flash 名 V4.1 / 1048576 / addition-only；pro 也 1048576；条目数不变 4。"""
    assert 目录现场['目录长度'] == '4', '上游无 v4-flash / vision-exp，本仓兼容保留，总数不能变'
    assert 目录现场['闪名'] == 'DeepSeek-V4.1-Flash', 'name 必须是 DeepSeek-V4.1-Flash（点号不能丢）'
    assert 目录现场['闪窗'] == '1048576', '官方 OFFICIAL_CONTEXT_WINDOW=1_048_576'
    assert 目录现场['闪工具'] == 'addition-only', 'deepseek-flash 必须声明 toolUpdate'
    assert json.loads(目录现场['闪模态']) == ['text', 'image']
    assert 目录现场['专窗'] == '1000000', 'v4-pro 不在本卡范围，保持 1_000_000（T-0812 断言依赖）'
    assert 目录现场['旧窗'] == '1000000', '兼容条目仍用连接缺省 1_000_000，别顺手改成官方值'


def test_模型信息_toolUpdate_透传(信息现场):
    """上游 model-info.ts:82：声明了才透传，未声明不写键。"""
    assert 信息现场['一工具'] == 'addition-only'
    assert 信息现场['一窗'] == '1048576'
    assert 信息现场['一输'] == '256000'
    assert 信息现场['二有工具'] == 'N', '条目没声明 toolUpdate 时不能凭空造键'


def test_连接缺省_不落空(信息现场):
    """连接不带 maxTokens/defaultContextWindow 时兜 256000 / 1000000（config.ts 缺省）。"""
    assert 信息现场['三输'] == '256000', 'DEFAULT_MAX_TOKENS 缺省没兜住'
    assert 信息现场['三窗'] == '1000000', 'DEFAULT_CONTEXT_WINDOW 缺省没兜住'


def test_设置模型页_最大输出不再空白(设置现场):
    """用户可见面：设置-模型 展开「模型选项」时最大输出必须是 256000。"""
    assert 设置现场['区窗'] == '1048576'
    assert 设置现场['区输'] == '256000'


def test_清单日志只在变化时打(缓存现场):
    """上游 3e2bf4b845：首份算变化，重复不打，内容变了再打。"""
    assert 缓存现场['首次'] == '1'
    assert 缓存现场['重复'] == '1', '同一份清单重复加载不该再打日志'
    assert 缓存现场['变化'] == '2', '清单内容变了必须打'


EXAMPLES = [
    'examples/test_入口默认模型.light',
    'examples/test_设置模型页.light',
    'examples/test_行为对照_LLM.light',
    'examples/test_R85_A_模型信息.light',
]


@pytest.mark.parametrize('rel', EXAMPLES)
def test_连带示例仍绿(rel):
    """这些示例里有旧名/旧窗口断言，本卡已同步；它们红说明口径没对齐。"""
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    proc = subprocess.run(
        [sys.executable, RUNNER, rel],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=TIMEOUT_SEC, env=env,
    )
    assert proc.returncode == 0, '%s rc=%s\nSTDOUT:\n%s\nSTDERR:\n%s' % (
        rel, proc.returncode, proc.stdout[-3000:], proc.stderr[-3000:])
    # 各示例收尾文案不统一（有的打印「通过」，R85 那支打印 PASS），只认 rc 与二者之一
    assert ('通过' in proc.stdout) or ('PASS' in proc.stdout), '%s 没有通过行' % rel