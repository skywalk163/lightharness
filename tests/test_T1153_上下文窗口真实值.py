# -*- coding: utf-8 -*-
"""T-1153：上下文窗口真实值（自定义模型 / 模型选择器 / 选中即刻可见）。

现场：自定义 provider（如 shengsuan）下的 deepseek/deepseek-v4.1-flash（providers.json
往往保存为去掉 provider 前缀的 id）在 jet-hub 目录里是 1,000,000 窗口，但界面显示
32.8k；`/api/models` 把自定义模型窗口硬写 0；选了模型在没开聊前看不到窗口。

本文件判五件事：
  1) 取显示窗口：多段 id 经 provider 前缀稳定命中 jet-hub（1,000,000，来源非环境默认）；
     精确 id 优先；a/b 绝不误命中 x/b；未知模型仍走 32768 环境默认兜底；
     providers.json 的 contextWindow / limit.context 显式元数据可读。
  2) /api/models：自定义模型窗口非 0，带真实窗口与来源；内置模型 1,048,576 不回归。
  3) 前端：模型选择器条目/选中 chip/上下文弹层在未开聊前展示该模型窗口。
  4) 反跑：删掉自定义匹配分支或把 /api/models 自定义窗口改回 0，判据必红。
"""
import json
import os
import subprocess
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.timeout(900)

_片段 = r'''
从 web服务器 导入 Web服务端

段落 主程序:
  设 服务 为 新建 Web服务端()
  服务.根 为 "__ROOT__"
  # 1) 多段 id 经 shengsuan 前缀命中 jet-hub（providers.json 保存的是无前缀 id）
  设 信A 为 服务.取显示窗口("deepseek/deepseek-v4.1-flash")
  打印("A_WIN=" + 转字符串(信A["窗口"]))
  打印("A_SRC=" + 转字符串(信A["来源"]))
  # 2) 内置模型保持 1,048,576
  设 信B 为 服务.取显示窗口("deepseek-flash")
  打印("B_WIN=" + 转字符串(信B["窗口"]))
  打印("B_SRC=" + 转字符串(信B["来源"]))
  # 3) 精确 id 优先（不能被 x/exact-model 的 999999 抢走）
  设 信C 为 服务.取显示窗口("exact-model")
  打印("C_WIN=" + 转字符串(信C["窗口"]))
  # 4) providers.json 显式元数据（contextWindow / limit.context）
  设 信D 为 服务.取显示窗口("meta-model")
  打印("D_WIN=" + 转字符串(信D["窗口"]))
  打印("D_SRC=" + 转字符串(信D["来源"]))
  设 信E 为 服务.取显示窗口("limit-model")
  打印("E_WIN=" + 转字符串(信E["窗口"]))
  # 5) a/b 不得按末段 b 误命中 x/b
  设 信F 为 服务.取显示窗口("a/b")
  打印("F_WIN=" + 转字符串(信F["窗口"]))
  打印("F_SRC=" + 转字符串(信F["来源"]))
  # 6) 未知模型统一兜底，不得冒领 1M
  设 信G 为 服务.取显示窗口("unknown-xyz/model")
  打印("G_WIN=" + 转字符串(信G["窗口"]))
  打印("G_SRC=" + 转字符串(信G["来源"]))

  # 7) /api/models：自定义模型窗口非 0、带真实窗口与来源
  设 响应 为 服务.处理获取模型("")
  设 体 为 解析JSON(响应["体"])
  设 自定义窗 为 -1
  设 自定义源 为 ""
  设 内置窗 为 -1
  设 普通自定义窗 为 -1
  遍历 行 之 体["模型"]:
    设 标识 为 转字符串(行["id"])
    如果 标识 == "deepseek/deepseek-v4.1-flash":
      设 自定义窗 为 转整数(行["上下文窗口"])
      设 自定义源 为 转字符串(行["窗口来源"])
    如果 标识 == "deepseek-flash":
      设 内置窗 为 转整数(行["上下文窗口"])
    如果 标识 == "a/b":
      设 普通自定义窗 为 转整数(行["上下文窗口"])
  打印("API_CUSTOM_WIN=" + 转字符串(自定义窗))
  打印("API_CUSTOM_SRC=" + 转字符串(自定义源))
  打印("API_BUILTIN_WIN=" + 转字符串(内置窗))
  打印("API_FALLBACK_NONZERO=" + 转字符串(普通自定义窗 > 0))

  打印("--- T1153 OK ---")
'''


def _run_片段():
    tmp = tempfile.mkdtemp(prefix='t1153-')
    root = os.path.join(tmp, 'root')
    os.makedirs(root)
    with open(os.path.join(root, 'providers.json'), 'w', encoding='utf-8') as f:
        json.dump({"提供商": [
            {"provider": "shengsuan", "显示名": "shengsuan", "baseURL": "http://127.0.0.1:9/v1",
             "api": "openai-completions", "凭据引用": "SHENGSUAN_API_KEY",
             "模型": ["deepseek/deepseek-v4.1-flash"]},
            {"provider": "meta-prov", "显示名": "meta-prov", "baseURL": "http://127.0.0.1:9/v1",
             "api": "openai-completions", "凭据引用": "META_API_KEY",
             "模型": [{"id": "meta-model", "contextWindow": 250000},
                    {"id": "limit-model", "limit": {"context": 333000}}]},
            {"provider": "a", "显示名": "a", "baseURL": "http://127.0.0.1:9/v1",
             "api": "openai-completions", "凭据引用": "A_API_KEY",
             "模型": ["a/b"]},
        ]}, f, ensure_ascii=False)
    with open(os.path.join(root, '枢纽模型目录.json'), 'w', encoding='utf-8') as f:
        json.dump([
            {"id": "shengsuan/deepseek/deepseek-v4.1-flash", "名称": "v4.1 Flash", "上下文窗口": 1000000},
            {"id": "other/deepseek/deepseek-v4.1-flash", "名称": "Other", "上下文窗口": 200000},
            {"id": "exact-model", "名称": "Exact", "上下文窗口": 640000},
            {"id": "x/exact-model", "名称": "X Exact", "上下文窗口": 999999},
            {"id": "x/b", "名称": "X B", "上下文窗口": 123456},
        ], f, ensure_ascii=False)
    src = os.path.join(tmp, 'probe.light')
    with open(src, 'w', encoding='utf-8') as f:
        f.write(_片段.replace('__ROOT__', root.replace('\\', '/')))
    env = dict(os.environ)
    for _k in ('HARNESS_MODEL_CONTEXT_WINDOW', 'HARNESS_MODEL', 'HARNESS_ENDPOINT',
               'HARNESS_API_KEY', 'HARNESS_ROOT', 'HARNESS_CWD'):
        env.pop(_k, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUTF8'] = '1'
    p = subprocess.run([sys.executable, RUNNER, src], cwd=tmp, env=env,
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    assert p.returncode == 0, '片段执行失败（退出码 %s）\nSTDOUT:\n%s\nSTDERR:\n%s' % (
        p.returncode, p.stdout[-4000:], p.stderr[-4000:])
    out = {}
    for line in (p.stdout or '').splitlines():
        line = line.strip()
        if '=' in line and not line.startswith('-'):
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip()
    assert '--- T1153 OK ---' in (p.stdout or ''), '片段没有跑到结尾：\n%s' % (p.stdout[-3000:],)
    return out


@pytest.fixture(scope='module')
def 结果():
    return _run_片段()


def test_多段id经provider前缀命中真实窗口(结果):
    assert 结果['A_WIN'] == '1000000', 结果
    assert 结果['A_SRC'] == 'jet-hub', 结果
    assert 结果['B_WIN'] == '1048576' and 结果['B_SRC'] == '模型目录', 结果


def test_精确id优先且不误命中(结果):
    assert 结果['C_WIN'] == '640000', 结果
    assert 结果['D_WIN'] == '250000' and 结果['D_SRC'] == '自定义配置', 结果
    assert 结果['E_WIN'] == '333000', 结果
    assert 结果['F_WIN'] == '32768' and 结果['F_SRC'] == '环境默认', 结果
    assert 结果['G_WIN'] == '32768' and 结果['G_SRC'] == '环境默认', 结果


def test_api_models_返回自定义模型真实窗口(结果):
    assert 结果['API_CUSTOM_WIN'] == '1000000', 结果
    assert 结果['API_CUSTOM_SRC'] == 'jet-hub', 结果
    assert 结果['API_BUILTIN_WIN'] == '1048576', 结果
    assert 结果['API_FALLBACK_NONZERO'] == 'True', 结果


_CASES = r'''
const CASES = {
  async t1153() {
    const T = window.__lhTest;
    if (!T || typeof T.setModelCatalog !== 'function') throw new Error('缺少 __lhTest.setModelCatalog');
    const rows = [
      { id: 'deepseek/deepseek-v4.1-flash', 名称: 'v4.1 Flash', 提供商: 'shengsuan', 上下文窗口: 1000000, 窗口来源: 'jet-hub', 来源: '自定义' },
      { id: 'deepseek-flash', 名称: 'DeepSeek-V4.1-Flash', 提供商: 'deepseek-official', 上下文窗口: 1048576, 窗口来源: '模型目录', 来源: '内置' },
      { id: 'small-model', 名称: 'Small', 提供商: 'x', 上下文窗口: 32768, 窗口来源: '环境默认', 来源: '自定义' }
    ];
    function expect(actual, want, msg) {
      if (actual !== want) throw new Error(msg + '：期望 ' + JSON.stringify(want) + '，实际 ' + JSON.stringify(actual));
    }
    function includes(hay, needle, msg) {
      if (String(hay).indexOf(needle) < 0) throw new Error(msg + '：未找到 ' + JSON.stringify(needle) + ' in ' + JSON.stringify(String(hay).slice(0, 400)));
    }
    function allText(el) {
      let s = el.textContent || '';
      const kids = el.children || [];
      for (let i = 0; i < kids.length; i++) s += '\n' + allText(kids[i]);
      return s;
    }

    // 选中自定义模型（还没跑过任何一轮）→ chip 立即带窗口
    T.setModelCatalog(rows, 'deepseek/deepseek-v4.1-flash', 'deepseek-flash');
    function chipCtxEl() {
      const chip = document.getElementById('model-chip');
      const kids = chip.children || [];
      for (let i = 0; i < kids.length; i++) {
        if (kids[i].id === 'model-chip-ctx' || (kids[i].className || '').indexOf('model-chip-ctx') >= 0) return kids[i];
      }
      return document.getElementById('model-chip-ctx');
    }
    const chipCtx = chipCtxEl();
    includes(chipCtx.textContent, '1M', '模型 chip 应显示选中模型的窗口');
    expect(chipCtx.hidden, false, '有窗口时 chip 窗口不得隐藏');
    expect(T.currentModelWindowInfo().上下文窗口, 1000000, '当前模型窗口应为 1M');

    // 模型选择器每条目都带格式化窗口
    T.renderModelPopover();
    const pop = document.getElementById('model-popover');
    includes(pop.innerHTML, '1M ctx', '选择器应显示 1M ctx');
    includes(pop.innerHTML, '32.8k ctx', '选择器应显示小窗口 32.8k ctx');
    includes(pop.innerHTML, '1,000,000', '选择器条目 title 应带精确窗口');

    // 未开聊前打开上下文弹层，也应显示 / 1M 与来源
    T.renderStatDialog('context');
    const detailsText = allText(document.getElementById('sb-dialog-details'));
    includes(document.getElementById('sb-dialog-value').textContent, '/ 1M', '上下文弹层应显示 / 1M');
    includes(detailsText, '1,000,000', '弹层明细应有精确窗口');
    includes(detailsText, 'jet-hub', '弹层明细应标窗口来源');

    // 切到内置 1,048,576 模型 → chip 立即变 1M（仍可见）
    T.setModelCatalog(rows, 'deepseek-flash', 'deepseek-flash');
    includes(chipCtxEl().textContent, '1M', '内置模型 chip 也应显示窗口');
    expect(T.fmtContextWindow(32768), '32.8k', '32768 应格式化为 32.8k');
    expect(T.fmtContextWindow(0), '', '0 窗口不显示');
  }
};
'''


def test_前端选模型即刻显示窗口(tmp_path):
    from tests.webui_harness import run_case
    rc, out, err = run_case(tmp_path, _CASES, 't1153')
    assert rc == 0, ('前端窗口投影场景失败 rc=%s\n--- stdout ---\n%s\n--- stderr ---\n%s'
                     % (rc, out[-3000:], err[-3000:]))
    assert 'CASE_OK t1153' in out, out


def _契约(src_web, src_app):
    """静态契约：关键分支必须在；任一被删即返回缺失清单。"""
    missing = []
    for needle in ('段落 匹配枢纽条目(', '结尾(条目ID, "/" + 模型标识)',
                   '段落 找自定义模型行(', '提取提供商模型窗口(',
                   '设 来源 为 "自定义配置"', '设 来源 为 "jet-hub"',
                   '窗口来源', '取显示窗口(模型标识)'):
        if needle not in src_web:
            missing.append('web服务器.light 缺 ' + needle)
    # 自定义模型窗口不得再硬写 0
    if '字典设置(行, "上下文窗口", 0)' in src_web:
        missing.append('自定义模型窗口仍是硬编码 0')
    # 模型选择器/弹层/chip 的窗口投影
    for needle in ('fmtContextWindow', 'model-chip-ctx', '" ctx"', 'currentModelWindowInfo'):
        if needle not in src_app:
            missing.append('app.js 缺 ' + needle)
    return missing


def test_静态契约与反跑():
    web = open(os.path.join(ROOT, 'src', 'web服务器.light'), encoding='utf-8').read()
    app = open(os.path.join(ROOT, 'webui', 'app.js'), encoding='utf-8').read()
    assert _契约(web, app) == [], _契约(web, app)

    # 反跑 1：删掉 provider 前缀/后缀匹配分支 → 契约必红
    broken = web.replace('结尾(条目ID, "/" + 模型标识)', '假')
    assert _契约(broken, app) != [], '删掉自定义匹配分支后测试必须变红'

    # 反跑 2：把 /api/models 自定义窗口改回 0 → 契约必红
    broken2 = web.replace('字典设置(行, "上下文窗口", 转整数(字典获取(窗口信息, "窗口", 0)))',
                          '字典设置(行, "上下文窗口", 0)')
    assert _契约(broken2, app) != [], '把自定义窗口改回 0 后测试必须变红'

    # 反跑 3：前端去掉 chip 窗口投影 → 契约必红
    broken3 = app.replace('model-chip-ctx', 'model-chip-nope')
    assert _契约(web, broken3) != [], '删掉前端窗口投影后测试必须变红'
