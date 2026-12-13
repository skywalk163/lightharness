# -*- coding: utf-8 -*-
"""T-0839：编辑文件工具的「补丁」模式（apply_patch 语义接线）。

背景：dsh v0.3.0-rc.1 把文件编辑切到 apply_patch；lightharness 侧
`src/应用补丁.light` 的纯逻辑齐全，但没接到工具面。本卡把「补丁」参数
接进 编辑文件，判据全部走 .light 侧真实工具（子进程 `python 运行.py <driver>`），
依赖桩用临时目录，不碰仓库源文件。

覆盖：
  1. 单文件两处补丁块（改一行 + 追加一行）：内容逐字正确，isError=假；
  2. 上下文不匹配：isError=真，文案带块行号与阶段，文件不改动；
  3. 多文件补丁（两条 Update）：isError=真，提示拆成多次调用；
  4. Delete File / Add File：isError=真，指向 写文件/删除文件；
  5. 补丁路径与 路径 参数不一致：isError=真；
  6. 不给 补丁 时原替换分支不回归；
  7. 工具 schema 里出现「补丁」。

反跑：删掉「路径一致性校验」→ 用例 5 必红；放开「只接受 1 条」→ 用例 3 必红。
"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 180

DRIVER = '''从 文件系统 导入 读取文件, 写入文件
从 工具_编辑文件 导入 编辑文件处理, 编辑文件模式
设 根 为 环境变量("T0839_ROOT", "")
段落 读桩(路径):
  返回 读取文件(路径)
段落 写桩(路径, 内容):
  写入文件(路径, 内容)
段落 拼补丁(路径, 补丁体):
  设 表 为 ["*** Begin Patch", "*** Update File: " + 路径]
  遍历 行 之 补丁体:
    列表追加(表, 行)
  列表追加(表, "*** End Patch")
  返回 连接字符串(表, "\\n") + "\\n"
段落 主程():
  设 依赖 为 ["读取文件": 读桩, "写入文件": 写桩]
  设 路径 为 根 + "/多块.txt"
  写入文件(路径, "l1 alpha\\nl2 beta\\nl3 gamma\\nl4 delta\\n")
  设 成功 为 编辑文件处理(["路径": 路径, "补丁": 拼补丁(路径, ["@@ l1 alpha", "-l2 beta", "+l2 BETA", "@@ l3 gamma", "-l4 delta", "+l4 DELTA", "+l5 epsilon"])], 依赖)
  打印("成功=" + 序列化JSON(成功))
  打印("成功内容=" + 序列化JSON(读取文件(路径)))
  设 错路径 为 根 + "/错位.txt"
  写入文件(错路径, "l1 alpha\\nl2 zzz\\nl3 gamma\\nl4 delta\\n")
  设 错位 为 编辑文件处理(["路径": 错路径, "补丁": 拼补丁(错路径, ["@@ l1 alpha", "-l2 beta", "+l2 BETA"])], 依赖)
  打印("错位=" + 序列化JSON(错位))
  打印("错位内容=" + 序列化JSON(读取文件(错路径)))
  设 多路径 为 根 + "/多文件.txt"
  写入文件(多路径, "a\\nb\\n")
  设 多体 为 ["*** Begin Patch", "*** Update File: " + 多路径, " a", "-b", "+B", "*** Update File: " + 多路径, " a", "-b", "+BB", "*** End Patch"]
  设 多文件 为 编辑文件处理(["路径": 多路径, "补丁": 连接字符串(多体, "\\n") + "\\n"], 依赖)
  打印("多文件=" + 序列化JSON(多文件))
  打印("多文件内容=" + 序列化JSON(读取文件(多路径)))
  设 删路径 为 根 + "/删除.txt"
  写入文件(删路径, "x\\n")
  设 删除体 为 ["*** Begin Patch", "*** Delete File: " + 删路径, "*** End Patch"]
  设 删除 为 编辑文件处理(["路径": 删路径, "补丁": 连接字符串(删除体, "\\n") + "\\n"], 依赖)
  打印("删除=" + 序列化JSON(删除))
  设 增路径 为 根 + "/新增.txt"
  写入文件(增路径, "old\\n")
  设 新增体 为 ["*** Begin Patch", "*** Add File: " + 增路径, "+n1", "+n2", "*** End Patch"]
  设 新增 为 编辑文件处理(["路径": 增路径, "补丁": 连接字符串(新增体, "\\n") + "\\n"], 依赖)
  打印("新增=" + 序列化JSON(新增))
  打印("新增内容=" + 序列化JSON(读取文件(增路径)))
  设 甲 为 根 + "/甲.txt"
  设 乙 为 根 + "/乙.txt"
  写入文件(甲, "a\\nb\\n")
  写入文件(乙, "a\\nb\\n")
  设 错路径补丁 为 拼补丁(乙, [" a", "-b", "+B"])
  设 不一致 为 编辑文件处理(["路径": 甲, "补丁": 错路径补丁], 依赖)
  打印("不一致=" + 序列化JSON(不一致))
  打印("甲内容=" + 序列化JSON(读取文件(甲)))
  打印("乙内容=" + 序列化JSON(读取文件(乙)))
  设 替路径 为 根 + "/替换.txt"
  写入文件(替路径, "alpha\\nbeta\\ngamma\\n")
  设 替换 为 编辑文件处理(["路径": 替路径, "旧文本": "beta", "新文本": "BETA"], 依赖)
  打印("替换=" + 序列化JSON(替换))
  打印("替换内容=" + 序列化JSON(读取文件(替路径)))
  打印("模式=" + 序列化JSON(字典包含键(编辑文件模式()["properties"], "补丁")))
主程()'''


def _run(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    driver = tmp_path / 't0839_driver.light'
    driver.write_text(DRIVER, encoding='utf-8')
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['T0839_ROOT'] = str(root).replace('\\', '/')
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


@pytest.fixture(scope='module')
def 输出(tmp_path_factory):
    tmp = tmp_path_factory.mktemp('t0839')
    proc, kv = _run(tmp)
    assert proc.returncode == 0, (
        '补丁模式驱动应 rc=0，实际 %s\n--- stdout ---\n%s\n--- stderr ---\n%s'
        % (proc.returncode, proc.stdout[-3000:], proc.stderr[-3000:])
    )
    return kv


def _取(kv, 键):
    assert 键 in kv, '驱动没有打印 %s，实际键：%s' % (键, sorted(kv))
    return json.loads(kv[键])


def _文案(结果):
    return 结果['content']


def test_两块补丁内容逐字正确(输出):
    结果 = _取(输出, '成功')
    assert 结果['isError'] is False, 结果
    文案 = _文案(结果)
    assert '已应用补丁（2 块）' in 文案, ('应报出应用块数', 文案)
    assert '-l2 beta' in 文案 and '+l2 BETA' in 文案, ('应带统一差异便于自检', 文案)
    assert _取(输出, '成功内容') == 'l1 alpha\nl2 BETA\nl3 gamma\nl4 DELTA\nl5 epsilon\n', (
        '两块补丁后内容应逐字正确，实际 %r' % _取(输出, '成功内容'))


def test_上下文不匹配报错且文件不改动(输出):
    结果 = _取(输出, '错位')
    assert 结果['isError'] is True, 结果
    文案 = _文案(结果)
    assert '补丁应用失败' in 文案, ('应报补丁应用失败', 文案)
    assert '块' in 文案 and '阶段' in 文案 or '旧行' in 文案 or '没有匹配' in 文案 or '没匹配到' in 文案, (
        '失败文案应带块行号与阶段', 文案)
    assert _取(输出, '错位内容') == 'l1 alpha\nl2 zzz\nl3 gamma\nl4 delta\n', '失败时文件不得改动'


def test_多文件补丁被拒(输出):
    结果 = _取(输出, '多文件')
    assert 结果['isError'] is True, 结果
    文案 = _文案(结果)
    assert '只支持单文件' in 文案 and '拆成多次调用' in 文案, ('多文件应明确拒绝', 文案)
    assert _取(输出, '多文件内容') == 'a\nb\n', '被拒时文件不得改动'


@pytest.mark.parametrize('键,关键词', [('删除', 'Delete File'), ('新增', 'Add File')])
def test_删除与新增补丁被拒(输出, 键, 关键词):
    结果 = _取(输出, 键)
    assert 结果['isError'] is True, 结果
    文案 = _文案(结果)
    assert '只支持 Update File' in 文案, ('应指向 Update File 之外走写文件/删除文件', 文案)


def test_新增补丁不改动文件(输出):
    assert _取(输出, '新增内容') == 'old\n', 'Add File 被拒时不得改动文件'


def test_路径不一致被拒(输出):
    结果 = _取(输出, '不一致')
    assert 结果['isError'] is True, 结果
    文案 = _文案(结果)
    assert '补丁路径与 路径 参数不一致' in 文案, ('应拦住补丁改别的文件', 文案)
    assert _取(输出, '甲内容') == 'a\nb\n', '甲不得被改'
    assert _取(输出, '乙内容') == 'a\nb\n', '乙不得被改'


def test_不给补丁时替换分支不回归(输出):
    结果 = _取(输出, '替换')
    assert 结果['isError'] is False, 结果
    assert '替换次数: 1' in _文案(结果), _文案(结果)
    assert _取(输出, '替换内容') == 'alpha\nBETA\ngamma\n', '原替换分支应保持原行为'


def test_schema里出现补丁参数(输出):
    assert _取(输出, '模式') is True, '编辑文件模式 的属性表里必须有「补丁」'
