# -*- coding: utf-8 -*-
"""T-0574：pytest 并行口径守卫——addopts 必须按「文件」整包分发。

现场：T-0572 提交后 hive verify 只红一条旧用例：
    tests/test_T0570_计量链路.py::test_流式第二轮缓存桶与非累计  assert 299 < 299
根因是 `pytest.ini` 的 `-n 4` 走默认 `--dist load`（逐条抢 worker），
同文件内「第一轮→第二轮累计」的进程内状态依赖被拆到两个 worker（各自新起服务），
累计必然归零。未改动该文件也能复现；补 `--dist loadscope` 即全绿。

本文件把这个口径钉住（静态读 pytest.ini，不起进程）：
  1. addopts 里有 `--dist`，且取值为 loadscope / loadfile / loadgroup（禁止裸 `load`）；
  2. 既有门禁没有被顺手改掉：`--timeout=60` 与 `-n 4` 仍在；
  3. 注释里保留选择理由（同文件可能共享进程内状态），避免后人再改回去。
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLOWED_DIST = ('loadscope', 'loadfile', 'loadgroup')


def _pytest_ini():
    with open(os.path.join(ROOT, 'pytest.ini'), encoding='utf-8') as fh:
        return fh.read()


def _addopts(text):
    """取 [pytest] 段里的 addopts 值（去注释、拼多行续行）。"""
    lines = []
    collecting = False
    for raw in text.splitlines():
        line = raw.strip()
        if not collecting:
            m = re.match(r'^addopts\s*=\s*(.*)$', line)
            if m:
                collecting = True
                lines.append(m.group(1).strip())
            continue
        # 续行：以空白缩进开头且不是新键
        if raw[:1] in (' ', '\t') and '=' not in line:
            lines.append(line)
        else:
            break
    assert lines, 'pytest.ini 里找不到 addopts（并行门禁被删了？）'
    return ' '.join(l for l in lines if l)


def _tokens(addopts):
    return addopts.replace('=', ' = ').split()


def test_addopts按文件整包分发():
    addopts = _addopts(_pytest_ini())
    toks = _tokens(addopts)
    assert '--dist' in toks, 'addopts 缺 --dist：默认 load 会把同文件用例拆到不同 worker（T-0570 假红根因）：%r' % addopts
    idx = toks.index('--dist')
    assert idx + 1 < len(toks), '--dist 后面没有取值：%r' % addopts
    value = toks[idx + 1]
    assert value in ALLOWED_DIST, \
        '--dist 必须是 loadscope/loadfile/loadgroup 之一（裸 load 会拆散同文件状态依赖），实际 %r' % value
    # 也不允许在别处再塞一个覆盖它
    assert toks.count('--dist') == 1, 'addopts 里出现多个 --dist：%r' % addopts


def test_既有门禁没被顺手改掉():
    addopts = _addopts(_pytest_ini())
    toks = _tokens(addopts)
    assert '--timeout = 60' in addopts.replace('  ', ' ') or '--timeout=60' in addopts, \
        '--timeout=60 被改了（hang 用例会重新拖死全量）：%r' % addopts
    # -n 固定 4：Windows 上 -n auto/8+ 会挂死
    assert '-n' in toks, 'addopts 丢了 -n：%r' % addopts
    nidx = toks.index('-n')
    assert nidx + 1 < len(toks) and toks[nidx + 1] == '4', \
        '-n 必须固定为 4（-n auto/8+ 在 Windows 挂死），实际：%r' % addopts


def test_注释保留分组理由():
    text = _pytest_ini()
    assert 'loadscope' in text and '同' in text, 'pytest.ini 里没有写明「同文件共用进程内状态」的理由'
    assert 'T-0570' in text or '计量链路' in text, '没有留下触发这次整改的现场（T-0570 假红）'
