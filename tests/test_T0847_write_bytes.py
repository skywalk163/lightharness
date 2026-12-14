# -*- coding: utf-8 -*-
"""T-0847：写文件工具的「字节」参数（writeBytes：base64 / 十六进制 解码落盘）。

对标 dsh v0.3.0-rc.1 的 writeBytes。破解码走 .light 纯逻辑 `解码字节`，
落盘按 latin-1 文本原样写（一码一位，字节保真），依赖桩用临时目录。
"""
import base64
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 240

DRIVER = '''从 工具_写文件 导入 写文件处理, 写文件模式, 解码字节, 写文件依赖槽
设 根 为 环境变量("T0847_ROOT", "")
段落 写桩(路径, 内容, 编码):
  写入文件(路径, 内容, 编码)
段落 主程():
  写文件依赖槽["依赖"] 为 ["写入文件": 写桩]
  打印("解码_中文=" + 序列化JSON(解码字节("base64:{b64_cn}")))
  打印("解码_表情=" + 序列化JSON(解码字节("base64:{b64_emoji}")))
  打印("解码_ASCII=" + 序列化JSON(解码字节("base64:{b64_ascii}")))
  打印("解码_HEX=" + 序列化JSON(解码字节("十六进制:00FF10")))
  打印("解码_坏=" + 序列化JSON(解码字节("base64:ab!c")))
  打印("解码_长度=" + 序列化JSON(解码字节("base64:abcde")))
  打印("解码_奇HEX=" + 序列化JSON(解码字节("十六进制:ABC")))
  打印("解码_无前缀=" + 序列化JSON(解码字节("aGVsbG8=")))
  设 路径A 为 根 + "/字节.bin"
  设 结果A 为 写文件处理(["路径": 路径A, "字节": "base64:{b64_bin}"])
  打印("写_结果=" + 序列化JSON(结果A))
  打印("写_大小=" + 序列化JSON(文件大小(路径A)))
  设 路径B 为 根 + "/无前缀.txt"
  设 结果B 为 写文件处理(["路径": 路径B, "字节": "aGVsbG8="])
  打印("无前缀_结果=" + 序列化JSON(结果B))
  设 路径C 为 根 + "/互斥.txt"
  设 结果C 为 写文件处理(["路径": 路径C, "内容": "x", "字节": "十六进制:00"])
  打印("互斥_结果=" + 序列化JSON(结果C))
  设 路径D 为 根 + "/文本.txt"
  设 结果D 为 写文件处理(["路径": 路径D, "内容": "你好"])
  打印("文本_结果=" + 序列化JSON(结果D))
  打印("schema_有字节=" + 序列化JSON(字典包含键(写文件模式()["properties"], "字节")))
主程()'''


def _b64(raw):
    return base64.b64encode(raw).decode('ascii')


def _run(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    binary = bytes([0x00, 0xFF, 0x10, 0x41, 0x80, 0x7F])
    driver_text = DRIVER.format(
        b64_cn=_b64('中文你好'.encode('utf-8')),
        b64_emoji=_b64('🙂🎉'.encode('utf-8')),
        b64_ascii=_b64(b'hello world'),
        b64_bin=_b64(binary),
    )
    driver = tmp_path / 't0847_driver.light'
    driver.write_text(driver_text, encoding='utf-8')
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['T0847_ROOT'] = str(root).replace('\\', '/')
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
    return proc, kv, root, binary


@pytest.fixture(scope='module')
def 现场(tmp_path_factory):
    return _run(tmp_path_factory.mktemp('t0847'))


def _kb(现场, 键):
    proc, kv = 现场[0], 现场[1]
    assert proc.returncode == 0, '驱动 rc=%s\n%s\n%s' % (
        proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    assert 键 in kv, '驱动没有打印 %s，实际键：%s' % (键, sorted(kv))
    return json.loads(kv[键])


def test_base64_解码与期望逐字节一致(现场):
    for 键, 原文 in (('解码_中文', '中文你好'), ('解码_表情', '🙂🎉'),
                     ('解码_ASCII', 'hello world')):
        got = _kb(现场, 键)
        assert got['ok'] is True
        assert got['字节'] == list(原文.encode('utf-8')), 键


def test_十六进制解码(现场):
    got = _kb(现场, '解码_HEX')
    assert got == {'ok': True, '字节': [0, 255, 16]}


def test_非法base64带位置(现场):
    got = _kb(现场, '解码_坏')
    assert got['ok'] is False
    assert '第 2 位' in got['理由']
    got2 = _kb(现场, '解码_长度')
    assert got2['ok'] is False
    assert '4 的倍数' in got2['理由']


def test_奇数长度十六进制被拒(现场):
    got = _kb(现场, '解码_奇HEX')
    assert got['ok'] is False
    assert '奇数' in got['理由']


def test_无前缀即报错(现场):
    got = _kb(现场, '无前缀_结果')
    assert got['isError'] is True
    assert '缺少前缀' in got['content']


def test_字节写盘保真(现场):
    proc, kv, root, binary = 现场
    got = _kb(现场, '写_结果')
    assert 'isError' not in got or got.get('isError') is False
    assert got['写入字节数'] == len(binary)
    assert got['模式'] == '字节'
    on_disk = (root / '字节.bin').read_bytes()
    assert on_disk == binary
    assert not (root / '无前缀.txt').exists()


def test_内容与字节互斥(现场):
    got = _kb(现场, '互斥_结果')
    assert got['isError'] is True
    assert '只能给一个' in got['content']


def test_schema含字节且文本分支不回归(现场):
    assert _kb(现场, 'schema_有字节') is True
    got = _kb(现场, '文本_结果')
    assert got['写入字节数'] == len('你好'.encode('utf-8'))
    proc, kv, root, _ = 现场
    assert (root / '文本.txt').read_text(encoding='utf-8') == '你好'
