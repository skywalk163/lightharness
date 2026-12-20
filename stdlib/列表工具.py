# -*- coding: utf-8 -*-
"""
光明标准库 - 列表工具模块（Python 实现）

与 列表工具.light 保持接口一致。
"""

from typing import List, Any, Optional


def _补偿收敛(高位: float, 补偿: float) -> float:
    if 补偿 == 0.0:
        return 高位
    if 补偿 - 补偿 != 0.0:
        return 高位
    return 高位 + 补偿


def 求和(列表: List[Any], 长整上限: int = 9223372036854775807,
         启用补偿: bool = True, 整数进补偿: bool = True) -> Any:
    """列表求和（与 列表工具.light / CPython builtin_sum_impl 逐位等价）。"""
    长度值 = len(列表)
    长整下限 = 0 - 长整上限 - 1
    精确上限 = 9223372036854775807
    精确下限 = 0 - 9223372036854775807 - 1
    索引 = 0
    整值 = 0
    结果 = None
    首段切出 = False
    while 索引 < 长度值:
        元素 = 列表[索引]
        整型判定 = type(元素) is int or type(元素) is bool
        走快路 = False
        if 整型判定:
            if 元素 >= 长整下限 and 元素 <= 长整上限:
                if 整值 >= 0:
                    if 元素 <= 精确上限 - 整值:
                        走快路 = True
                else:
                    if 元素 >= 精确下限 - 整值:
                        走快路 = True
        if 走快路:
            整值 = 整值 + 元素
            索引 = 索引 + 1
        else:
            结果 = 整值 + 元素
            首段切出 = True
            索引 = 索引 + 1
            break
    if not 首段切出:
        return 整值
    if type(结果) is float:
        高位 = 结果
        补偿 = 0.0
        次段切出 = False
        while 索引 < 长度值:
            元素 = 列表[索引]
            有参量 = False
            参量 = 0.0
            是浮点 = False
            if type(元素) is float:
                参量 = 元素
                有参量 = True
                是浮点 = True
            elif isinstance(元素, int):
                参量 = float(元素)
                有参量 = True
            if 有参量:
                if 启用补偿:
                    if 整数进补偿 or 是浮点:
                        临时 = 高位 + 参量
                        if abs(高位) >= abs(参量):
                            补偿 = 补偿 + ((高位 - 临时) + 参量)
                        else:
                            补偿 = 补偿 + ((参量 - 临时) + 高位)
                        高位 = 临时
                    else:
                        if 元素 > 长整上限 or 元素 < 长整下限:
                            高位 = _补偿收敛(高位, 补偿)
                            高位 = 高位 + 元素
                            补偿 = 0.0
                        else:
                            高位 = 高位 + 参量
                else:
                    高位 = 高位 + 参量
                索引 = 索引 + 1
            else:
                结果 = _补偿收敛(高位, 补偿) + 元素
                次段切出 = True
                索引 = 索引 + 1
                break
        if not 次段切出:
            return _补偿收敛(高位, 补偿)
    while 索引 < 长度值:
        结果 = 结果 + 列表[索引]
        索引 = 索引 + 1
    return 结果


def 最大值(列表: List[Any]) -> Any:
    """列表最大值（与原生腿一致：空列表返回 None）。"""
    if not 列表:
        return None
    return max(列表)


def 最小值(列表: List[Any]) -> Any:
    """列表最小值（与原生腿一致：空列表返回 None）。"""
    if not 列表:
        return None
    return min(列表)


def 平均值(列表: List[Any], 长整上限: int = 9223372036854775807,
          启用补偿: bool = True, 整数进补偿: bool = True) -> Any:
    """列表平均值（空列表返回 0；透传宿主参数给求和）。"""
    if not 列表:
        return 0
    return 求和(列表, 长整上限, 启用补偿, 整数进补偿) / len(列表)


def 反转列表(列表: List[Any]) -> List[Any]:
    """反转列表"""
    return list(reversed(列表))


def 包含(列表: List[Any], 元素: Any) -> bool:
    """判断列表是否包含元素"""
    return 元素 in 列表


def 查找索引(列表: List[Any], 元素: Any) -> int:
    """查找元素在列表中的索引"""
    try:
        return 列表.index(元素)
    except ValueError:
        return -1


def 计数(列表: List[Any], 元素: Any) -> int:
    """计数元素在列表中出现的次数"""
    return 列表.count(元素)


def 连接(列表甲: List[Any], 列表乙: List[Any]) -> List[Any]:
    """连接两个列表"""
    return 列表甲 + 列表乙


def 范围(起始: int, 结束: int) -> List[int]:
    """生成范围列表"""
    return list(range(起始, 结束))


__all__ = [
    '求和', '最大值', '最小值', '平均值',
    '反转列表', '包含', '查找索引', '计数',
    '连接', '范围',
]