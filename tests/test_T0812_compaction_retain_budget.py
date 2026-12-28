# -*- coding: utf-8 -*-
"""T-0812 判据：压缩保留比例 0.16→0.20，且分母是模型的真实窗口。

覆盖：
  1) 压缩配置解析：默认保留 0.20；HARNESS_COMPACTION_RETAIN_RATIO 覆盖生效；
     非法值（0 / 1.5 / abc）回退 0.20。
  2) 压缩管理器(窗口=1M)：保留预算 200000、阈值 750000。
  3) 压判断触发：749999 不触发 / 750000 触发，目标 200000。
  4) 小窗口等价：窗口 40000 → 预算 8000、阈值 30000（比例语义不变）。
  5) 接线：造压缩配置 用 取显示窗口(模型) + 保留比例；压缩管理器 有「保留预算异常」自检；
     压缩配套/压缩策略 缺省 0.20，源码里不再有 0.16 的保留口径。
  6) 模型目录：内置目录里 1M 窗口模型（deepseek-v4-pro）解析出 1000000（证明真实窗口可拿）。
反跑：把 HARNESS_COMPACTION_RETAIN_RATIO 设回 0.16，预算必须掉到 160000（证明旧口径就是病根）。
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 120

# 会改变默认口径的环境变量：跑驱动前统一清掉，避免宿主环境污染判定
_POLLUTING_ENV = (
    'HARNESS_MODEL_CONTEXT_WINDOW',
    'HARNESS_COMPACTION_THRESHOLD_RATIO',
    'HARNESS_COMPACTION_KEEP_COUNT',
    'HARNESS_COMPACTION_RETAIN_RATIO',
    'HARNESS_COMPACTION_THRESHOLD',
    'HARNESS_COMPACTION_KEEP_ROUNDS',
)

_DRIVER = r'''
从 压缩E5 导入 压缩配置解析
从 压缩 导入 压缩管理器
从 压缩策略 导入 压判断触发
从 客户端 导入 按ID取模型

段落 主:
  设 配 为 压缩配置解析()
  打印("配置窗口=" + 转字符串(配["上下文窗口"]))
  打印("配置阈值比例=" + 转字符串(配["阈值比例"]))
  打印("配置保留比例=" + 转字符串(配["保留比例"]))

  设 管 为 新建 压缩管理器(空, ["上下文窗口": 1000000, "阈值比例": 0.75])
  打印("管理器保留比例=" + 转字符串(管.保留比例))
  打印("预算=" + 转字符串(管.保留token预算()))
  打印("阈值token=" + 转字符串(管.阈值token()))

  设 大配置 为 ["上下文窗口": 1000000, "阈值比例": 0.75, "保留比例": 配["保留比例"]]
  设 未到 为 压判断触发(["入口": "阈值", "估算token": 749999], 大配置)
  设 刚到 为 压判断触发(["入口": "阈值", "估算token": 750000], 大配置)
  打印("未到触发=" + 转字符串(未到["触发"]))
  打印("刚到触发=" + 转字符串(刚到["触发"]))
  打印("刚到目标=" + 转字符串(刚到["目标token"]))

  设 小管 为 新建 压缩管理器(空, ["上下文窗口": 40000, "阈值比例": 0.75])
  打印("小预算=" + 转字符串(小管.保留token预算()))
  打印("小阈值=" + 转字符串(小管.阈值token()))

  设 条目 为 按ID取模型("deepseek-v4-pro")
  如果 是字典(条目) == 真:
    打印("目录窗口=" + 转字符串(字典获取(条目, "contextWindow", 0)))
  否则:
    打印("目录窗口=0")

主()
'''


def _run(tmp_path, extra_env=None):
    f = tmp_path / 'driver.light'
    f.write_text(_DRIVER, encoding='utf-8')
    env = {k: v for k, v in os.environ.items() if k not in _POLLUTING_ENV}
    env['PYTHONIOENCODING'] = 'utf-8'
    env.setdefault('HARNESS_SANDBOX_MODE', 'danger-full-access')
    if extra_env:
        env.update(extra_env)
    p = subprocess.run(
        [sys.executable, RUNNER, str(f)],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=TIMEOUT_SEC, cwd=str(tmp_path), env=env,
    )
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return p.returncode, p.stdout + p.stderr, kv


def _ok(tmp_path, extra_env=None):
    rc, out, kv = _run(tmp_path, extra_env)
    assert rc == 0, ('驱动失败 rc=%s\n%s' % (rc, out[-2000:]))
    return kv


def test_默认保留比例是020且真实窗口预算(tmp_path):
    kv = _ok(tmp_path)
    assert kv['配置保留比例'] == '0.2', kv
    assert kv['配置阈值比例'] == '0.9', kv
    assert kv['管理器保留比例'] == '0.2', kv
    assert kv['预算'] == '200000', kv
    assert float(kv['阈值token']) == 750000, kv
    assert kv['未到触发'] == 'False', kv
    assert kv['刚到触发'] == 'True', kv
    assert float(kv['刚到目标']) == 200000, kv
    assert kv['小预算'] == '8000', kv
    assert float(kv['小阈值']) == 7232, kv  # T-1366: W=40000 比例0.75 → min(30000, 40000-32768)=7232
    assert kv['目录窗口'] == '1000000', ('内置目录应能解析出 1M 窗口', kv)


def test_env覆盖保留比例(tmp_path):
    kv = _ok(tmp_path, {'HARNESS_COMPACTION_RETAIN_RATIO': '0.25'})
    assert kv['配置保留比例'] == '0.25', kv
    assert kv['预算'] == '250000', kv


def test_非法保留比例回退020(tmp_path):
    for bad in ('0', '1.5', 'abc', '-0.1'):
        kv = _ok(tmp_path, {'HARNESS_COMPACTION_RETAIN_RATIO': bad})
        assert kv['配置保留比例'] == '0.2', ('非法值 %r 未回退 0.2' % bad, kv)


def test_接线_真实窗口与自检():
    web = open(os.path.join(ROOT, 'src', 'web服务器.light'), 'r', encoding='utf-8').read()
    comp = open(os.path.join(ROOT, 'src', '压缩.light'), 'r', encoding='utf-8').read()
    pei = open(os.path.join(ROOT, 'src', '压缩配套.light'), 'r', encoding='utf-8').read()
    ce = open(os.path.join(ROOT, 'src', '压缩E5.light'), 'r', encoding='utf-8').read()
    pol = open(os.path.join(ROOT, 'src', '压缩策略.light'), 'r', encoding='utf-8').read()

    # 造压缩配置：真实窗口 + 保留比例（不再是 env 窗口硬编码）
    seg = web[web.index('段落 造压缩配置'):]
    seg = seg[:seg.index('段落 生成压缩事件')]
    assert '取显示窗口(模型)' in seg, '造压缩配置 必须用当前模型的真实窗口'
    assert '保留比例' in seg, '造压缩配置 必须带保留比例'
    assert '"上下文窗口": 己.上下文窗口' not in seg, '造压缩配置 不许再直接回环境窗口'
    assert '压缩配置解析()' in seg, '保留比例必须走单一解析入口'

    # 压缩管理器：0.20 默认 + 压缩后自检
    assert '属性 保留比例 等于 0.2' in comp, '压缩管理器 默认保留比例应为 0.20'
    assert '保留预算异常' in comp, '缺压缩后「保留不足」自检'

    # 配套/策略缺省口径
    assert '设 默认保留比例 为 0.2' in pei, '压缩配套 默认保留比例应为 0.20'
    assert '窗口 * 字典获取(配置, "保留比例", 0.2)' in pol, '压判断触发 缺省必须读保留比例 0.20'
    assert '窗口 * 0.16' not in pol and '窗口 × 0.16' not in pol, '压判断触发 不许再写死 0.16'

    # 解析入口：新键 + 回退
    assert 'HARNESS_COMPACTION_RETAIN_RATIO' in ce, '解析入口缺 HARNESS_COMPACTION_RETAIN_RATIO'
    assert '"保留比例": 保留比例' in ce, '解析结果必须带保留比例'


# ---------------------------------------------------------------------
# 反跑：保留比例压回 0.16，预算必须掉到 160000（证明 0.16 是本次要治的病）
# ---------------------------------------------------------------------
def test_反跑_保留比例016得到160k(tmp_path):
    kv = _ok(tmp_path, {'HARNESS_COMPACTION_RETAIN_RATIO': '0.16'})
    assert kv['配置保留比例'] == '0.16', kv
    assert kv['预算'] == '160000', ('0.16 应只保留 160k', kv)
    assert float(kv['刚到目标']) == 160000, kv
