# -*- coding: utf-8 -*-
"""T-0621：前端桩健康自检。

判据（对齐任务卡）：
  a. 桩内按依赖顺序 eval 四个 JS 文件（statusbar-format / messages / tool-card / app.js）
     零异常，且 `window.__lhTest` 测试钩子存在；
  b. 控制台无「未加载」类告警（statusbar-format.js 必须先于 app.js 加载，不再走降级分支）；
  c. 反跑：把桩里的 `window.addEventListener` 摘掉 → 自检必须立红，且失败信息里点名
     缺的 API 名（不允许只给一个无法定位的 rc=1）。

红线：零依赖、不吞 eval 异常、不改既有断言适配坏桩。
"""
import json

from tests.webui_harness import run_case


_HEALTH_CASES_JS = r'''
const CASES = {
  async health() {
    if (!T) throw new Error('app.js 未挂载 __lhTest 测试钩子');
    console.log('__LH_CONSOLE__ ' + JSON.stringify(global.__lhConsoleErrors || []));
  }
};
'''


def _run_health(tmp_path, omit_apis=()):
    return run_case(tmp_path, _HEALTH_CASES_JS, 'health',
                    tag='t0621self', omit_apis=omit_apis)


def _console_records(out):
    """从 node stdout 解析 `__LH_CONSOLE__` 行的捕获记录列表。"""
    for line in out.splitlines():
        if line.startswith('__LH_CONSOLE__ '):
            payload = line[len('__LH_CONSOLE__ '):].strip()
            try:
                return json.loads(payload)
            except Exception:
                return []
    return []


def test_四文件零异常且测试钩子存在(tmp_path):
    rc, out, err = _run_health(tmp_path)
    assert rc == 0, ('桩加载四文件失败', out[-800:], err[-800:])
    assert 'CASE_OK health' in out, out


def test_控制台无未加载类告警(tmp_path):
    rc, out, err = _run_health(tmp_path)
    assert rc == 0, (out[-800:], err[-800:])
    records = _console_records(out)
    bad = [r for r in records if '未加载' in str(r.get('msg', ''))]
    assert not bad, ('桩仍报「未加载」类告警: ' + json.dumps(bad, ensure_ascii=False))


def test_反跑_摘掉addEventListener_点名API变红(tmp_path):
    # 反跑：桩不再提供 window.addEventListener / removeEventListener。
    # app.js 顶层 initStatDialog() 内会调 window.addEventListener("resize", …)，
    # 必须抛原生 TypeError，且错误信息带 API 名，便于定位缺桩。
    rc, out, err = _run_health(
        tmp_path, omit_apis=('window.addEventListener', 'window.removeEventListener'))
    assert rc != 0, '反跑失败：摘掉 addEventListener 后自检仍通过（判据假绿）'
    blob = out + '\n' + err
    assert 'window.addEventListener' in blob, (
        '失败信息未点名缺失的 API（无法定位缺桩）: ' + blob[-800:])
