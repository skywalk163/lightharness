# -*- coding: utf-8 -*-
"""T-1187：DSH 真实生态文档静态判据（只读文档，不跑运行时）。"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DSH_DOC = os.path.join(ROOT, 'docs', 'DSH插件直用.md')
DEV_DOC = os.path.join(ROOT, 'docs', '插件开发指南.md')

_ANCHORS = (
    '--host-modules',
    'DSH_BRIDGE_HOST_MODULES',
    '--auto-stub-services',
    'stubbedServices',
    'applyTimeoutMs',
    'quietPluginStderr',
    'hostModules',
    'profiles/node_modules',
    '兼容矩阵',
    '容错桩',
)

# 旧的夸大/自相矛盾绝对句，不应再出现在文档里。
_BANNED_ABSOLUTES = (
    '所有 dsh 插件直接可用',
    '所有 dsh 插件都直接可用',
    '所有 dsh 插件均可直接使用',
    '所有 dsh 插件都能直接加载',
    '完全兼容所有 dsh 插件',
    '已完全兼容所有 dsh 插件',
)


def _read(path):
    assert os.path.isfile(path), '文档缺失: %s' % path
    with open(path, encoding='utf-8') as f:
        return f.read()


def test_直用文档含R228锚点与实测矩阵():
    text = _read(DSH_DOC)
    missing = [a for a in _ANCHORS if a not in text]
    assert not missing, ('docs/DSH插件直用.md 缺少锚点: %s' % missing)
    # 四字段默认值与侧车/插件口径
    for field in ('`hostModules`', '`autoStubServices`', '`applyTimeoutMs`', '`quietPluginStderr`'):
        assert field in text, ('缺少配置字段说明: %s' % field)
    assert '`8000`' in text, '缺少 applyTimeoutMs 默认值 8000'
    assert '--apply-timeout' in text, '缺少 --apply-timeout 开关说明'
    assert '--quiet-plugin-stderr' in text, '缺少 --quiet-plugin-stderr 开关说明'
    # 兼容矩阵覆盖四类实测例子
    for example in ('dsh-text-stats', 'dsh-providers-hub', 'dsh-llm-workbuddy', 'dsh-roam', 'dsh-trae-api'):
        assert example in text, ('兼容矩阵缺少实测例子: %s' % example)
    # 边界必须写清
    assert '不是真实服务' in text, '缺少“容错桩不是真实服务”边界'
    assert 'UI' in text and '无模型工具' in text, '缺少 UI 插件无模型工具说明'
    assert '损坏' in text and '符号链接' in text, '缺少损坏符号链接边界'
    assert '副作用' in text, '缺少 apply 副作用边界'
    # 旧的快速上手仍可用
    assert '## 快速上手' in text and 'DSH桥同步' in text and 'DSH桥安装' in text


def test_开发指南指向直用文档且提R228能力():
    text = _read(DEV_DOC)
    assert 'DSH插件直用.md' in text, 'docs/插件开发指南.md 未指向 DSH插件直用.md'
    assert ('hostModules' in text) or ('auto-stub' in text), (
        'docs/插件开发指南.md 未提及 R228 能力（hostModules 或 auto-stub）')
    assert 'R228' in text, 'docs/插件开发指南.md 桥接段未标注 R228'


def test_文档无旧的夸大绝对句():
    for path in (DSH_DOC, DEV_DOC):
        text = _read(path)
        for bad in _BANNED_ABSOLUTES:
            assert bad not in text, ('%s 出现旧绝对句: %s' % (os.path.basename(path), bad))