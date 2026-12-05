# -*- coding: utf-8 -*-
"""T-0633：T-0557 四条 xfail 的「清账」守护。

为什么要这一张：那四条 xfail 的理由统一写着「T-0558 待开卡」，但 **T-0558 从未存在**
（该号段后来被 LightPrism 占用）。于是四条真缺口被一个不存在的卡号挂着，谁都不会再来收。
本卡把口径补齐后，账必须真销：
  - 四条用例上不许再挂 xfail（strict=False 也算——「改成 strict=True 继续失败」不算清账）；
  - 文件里不许再出现 T-0558 这个卡号；
  - 四条用例必须真的有断言（不是删掉断言换绿灯）；
  - 反向自检：往源码里注入一条 xfail，检查器必须报出来（否则检查器本身是摆设）。
"""
import ast
import pathlib

TARGET = pathlib.Path(__file__).with_name('test_T0557_排队全链路E2E.py')

# 任务卡点名的四条
清算名单 = [
    'test_孤儿兜底_非流式占用时第二条应排队落库',
    'test_断流后执行项与心跳应可见',
    'test_卡死时队列状态应为无响应',
    'test_永不返回时可停止并释放',
]


def _提到xfail(节点):
    for 子 in ast.walk(节点):
        if isinstance(子, ast.Attribute) and 子.attr == 'xfail':
            return True
    return False


def _扫源码(源码):
    """返回 {"缺失": [...], "带xfail": {名字: [装饰器文本]}, "无断言": [...]}。"""
    树 = ast.parse(源码)
    函数表 = {}
    for 节点 in 树.body:
        if isinstance(节点, (ast.FunctionDef, ast.AsyncFunctionDef)):
            函数表[节点.name] = 节点
    缺失 = [名 for 名 in 清算名单 if 名 not in 函数表]
    带xfail = {}
    无断言 = []
    for 名 in 清算名单:
        节点 = 函数表.get(名)
        if 节点 is None:
            continue
        装饰 = [ast.unparse(d) for d in 节点.decorator_list if _提到xfail(d)]
        if 装饰:
            带xfail[名] = 装饰
        if not any(isinstance(子, ast.Assert) for 子 in ast.walk(节点)):
            无断言.append(名)
    return {'缺失': 缺失, '带xfail': 带xfail, '无断言': 无断言}


def _扫文件(路径):
    return _扫源码(pathlib.Path(路径).read_text(encoding='utf-8'))


def test_四条xfail已真清账():
    结果 = _扫文件(TARGET)
    assert 结果['缺失'] == [], '清算名单里的用例不见了（被改名/删掉？）：%r' % 结果['缺失']
    assert 结果['带xfail'] == {}, '这四条仍挂着 xfail，账没真销：%r' % 结果['带xfail']
    assert 结果['无断言'] == [], '这四条必须保留真实断言，不许删断言换绿灯：%r' % 结果['无断言']


def test_不再挂不存在的T0558():
    源码 = TARGET.read_text(encoding='utf-8')
    assert 'T-0558' not in 源码, 'T-0558 从未存在，不该再出现在判据文件里（理由请指向 T-0633）'


def test_反向自检_注入xfail能被检出(tmp_path):
    源码 = TARGET.read_text(encoding='utf-8')
    名 = 清算名单[1]
    标记 = 'def %s(' % 名
    assert 标记 in 源码
    注入 = 源码.replace(
        标记,
        '@pytest.mark.xfail(strict=False, reason="注入的自检标记")\n' + 标记,
        1)
    坏文件 = tmp_path / 'test_T0557_注入xfail.py'
    坏文件.write_text(注入, encoding='utf-8')
    结果 = _扫文件(坏文件)
    assert 结果['带xfail'].get(名), '检查器失效：注入的 xfail 没被检出（%r）' % 结果
