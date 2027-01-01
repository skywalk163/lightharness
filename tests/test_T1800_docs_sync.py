# -*- coding: utf-8 -*-
"""T-1800 判据：dsh 0.4.1 吸收与设置生效口径文档同步（静态校验，零依赖）。

校验函数 check_docs(webui_doc, config_doc, changelog) 为纯函数，便于临时字符串反证：
  - docs/webui-对标dsh.md：已知遗留第 4 条标注已完成（T-1796/T-1797）、不再留
    “无消费点/暂无效果/未落地能力”过时表述；链接 0.4.1-alpha.1 增量清单并记录
    T-1798；记录失败轮 failure-copy 吸收（T-1799）落点；
  - docs/配置参考.md：含「工作步骤展示」与「性能与用量」两生效键、默认 standard /
    detailed、四模式/二模式枚举、非法回落、降级项口径（默认可为空、en/权限仍加）；
  - CHANGELOG.md：顶部新增 `## [未发布] — 2027-01-01` 且在 `## [v0.7.1-rc1]` 上方，
    保留历史 `v0.7.1-rc1` 段，记录四项变化与卡号/测试文件名；
  - 反证：删默认 standard / 删「性能与用量」键 / 删卡号 → 校验必须判红。
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI_DOC = os.path.join(ROOT, 'docs', 'webui-对标dsh.md')
CONFIG_DOC = os.path.join(ROOT, 'docs', '配置参考.md')
CHANGELOG = os.path.join(ROOT, 'CHANGELOG.md')

STALE_WORDS = ('界面暂无效果', '暂无效果', '无消费点')
CARD_IDS = ('T-1796', 'T-1797', 'T-1798', 'T-1799')


def _read(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def check_docs(webui_doc, config_doc, changelog):
    problems = []
    # ---- webui-对标dsh.md ----
    for kw in ('T-1796', 'T-1797', 'T-1799', '0.4.1-alpha.1增量清单.md', 'failure-copy',
               '工作步骤展示', '性能与用量', '已完成'):
        if kw not in webui_doc:
            problems.append('webui 对标文档缺 %s' % kw)
    if '### 4.' not in webui_doc or 'T-1796 / T-1797' not in webui_doc:
        problems.append('webui 对标文档未把遗留第 4 条标为 T-1796/T-1797 已完成')
    for w in STALE_WORDS:
        if w in webui_doc:
            problems.append('webui 对标文档仍保留过时表述：%s' % w)
    if 'renderHistory' not in webui_doc or 'addFailure' not in webui_doc:
        problems.append('webui 对标文档缺失败轮渲染落点')
    if 'history' not in webui_doc:  # 历史留痕段落保留（宽松锚点）
        problems.append('webui 对标文档缺历史留痕')
    # ---- 配置参考 ----
    for kw in ('工作步骤展示', '性能与用量', 'standard', 'detailed',
               'compact', 'verbose', '/api/settings/effective',
               'language=en', 'workspaceWrite', '降级项'):
        if kw not in config_doc:
            problems.append('配置参考缺 %s' % kw)
    for kw in ('默认值', '非法', '回落', '即时生效', '记账'):
        if kw not in config_doc:
            problems.append('配置参考缺口径关键词 %s' % kw)
    # ---- CHANGELOG ----
    top = '## [未发布] — 2027-01-01'
    if top not in changelog:
        problems.append('CHANGELOG 缺新 [未发布] — 2027-01-01 段')
    else:
        i_top = changelog.index(top)
        i_old = changelog.find('## [v0.7.1-rc1]')
        if i_old < 0:
            problems.append('CHANGELOG 缺历史 v0.7.1-rc1 段')
        elif i_top > i_old:
            problems.append('CHANGELOG 新段未位于 [v0.7.1-rc1] 上方')
        seg = changelog[i_top:i_old if i_old > i_top else len(changelog)]
        for card in CARD_IDS:
            if card not in seg:
                problems.append('CHANGELOG 新段缺卡号 %s' % card)
        for testname in ('test_T1796_transcript_view.py', 'test_T1797_performance_usage.py',
                         'test_T1798_041_delta_list.py', 'test_T1799_failure_copy.py',
                         'test_T1800_docs_sync.py'):
            if testname not in seg:
                problems.append('CHANGELOG 新段缺测试文件名 %s' % testname)
        for kw in ('默认改为标准', 'standard', 'detailed', '性能与用量', '脱敏', '增量甄别清单'):
            if kw not in seg:
                problems.append('CHANGELOG 新段缺变化点 %s' % kw)
    if '## [未发布] — 2026-11-23' not in changelog:
        problems.append('CHANGELOG 历史 [未发布] — 2026-11-23 段丢失')
    return problems


def test_三文档口径同步():
    problems = check_docs(_read(WEBUI_DOC), _read(CONFIG_DOC), _read(CHANGELOG))
    assert not problems, '文档口径校验失败：%r' % problems


def test_反证_删默认standard判红():
    webui = _read(WEBUI_DOC)
    cfg = _read(CONFIG_DOC)
    log = _read(CHANGELOG)
    assert not check_docs(webui, cfg, log)
    bad = cfg.replace('standard', '')
    problems = check_docs(webui, bad, log)
    assert any('standard' in p for p in problems), problems
    bad2 = log.replace('standard', '')
    problems2 = check_docs(webui, cfg, bad2)
    assert any('standard' in p or '默认改为标准' in p for p in problems2), problems2


def test_反证_删性能与用量键判红():
    webui = _read(WEBUI_DOC)
    cfg = _read(CONFIG_DOC)
    log = _read(CHANGELOG)
    bad = cfg.replace('性能与用量', '')
    problems = check_docs(webui, bad, log)
    assert any('性能与用量' in p for p in problems), problems
    bad2 = webui.replace('性能与用量', '')
    assert any('性能与用量' in p for p in check_docs(bad2, cfg, log))


def test_反证_删卡号判红():
    webui = _read(WEBUI_DOC)
    cfg = _read(CONFIG_DOC)
    log = _read(CHANGELOG)
    bad = log.replace('T-1799', '')
    problems = check_docs(webui, cfg, bad)
    assert any('T-1799' in p for p in problems), problems
    bad2 = webui.replace('T-1796', '')
    assert any('T-1796' in p for p in check_docs(bad2, cfg, log))


def test_反证_过时表述回潮判红():
    webui = _read(WEBUI_DOC)
    cfg = _read(CONFIG_DOC)
    log = _read(CHANGELOG)
    bad = webui + '\n界面暂无效果\n'
    problems = check_docs(bad, cfg, log)
    assert any('界面暂无效果' in p for p in problems), problems


def test_反证_新changelog段位置错误判红():
    webui = _read(WEBUI_DOC)
    cfg = _read(CONFIG_DOC)
    log = _read(CHANGELOG)
    top = '## [未发布] — 2027-01-01'
    i = log.index(top)
    j = log.index('## [v0.7.1-rc1]')
    # 把新段搬到 v0.7.1-rc1 之后应判红
    moved = log[:i] + log[j:] + log[i:j]
    problems = check_docs(webui, cfg, moved)
    assert any('上方' in p for p in problems), problems
