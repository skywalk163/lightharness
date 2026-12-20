# -*- coding: utf-8 -*-
"""T-0395 会话级工作目录（后端）判据。

每个用例起一个独立 Light 子进程，走真实的 Web服务端 / 会话存储 / 路由处理器。
旧实现下关键用例必红：
  - 旧 `取会话` 没有请求目录入参，`POST /api/sessions` 不认 工作目录；
  - 旧 `会话库.新建会话` 只收标题，索引里没有会话 cwd；
  - 旧 `GET /api/sessions/:id` 详情没有 工作目录 键。
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 120
# T-0523 D1 第二层：driver 调 处理对话 会起 T-0490 的排队唤醒循环（当 真 + sleep，
# 非守护线程），业务跑完后进程永不退出——修前 subprocess 120s TimeoutExpired 的机制。
# 契约：_run 给 driver 末尾统一追加结束标记行，见到标记即 kill 并按业务完成解析
# （rc=0）；进程先退出且无标记 = 崩溃，按真实退出码返回（原 subprocess.run 语义）。
DONE_MARK = 'T0523-DRIVER-DONE'


def _lp(p) -> str:
    return str(p).replace('\\', '/')


def _find_sibling(name):
    """运行时依赖的兄弟仓定位（与 运行.py 的探测口径一致，但不依赖宿主环境）。"""
    candidates = [
        os.environ.get(name, ''),
        os.path.join(ROOT, '..', 'lightplugin' if name == 'LIGHTPLUGIN' else 'light'),
        os.path.join(ROOT, '..', '..', 'lightplugin' if name == 'LIGHTPLUGIN' else 'light'),
        '/home/skywalk/dswork/' + ('lightplugin' if name == 'LIGHTPLUGIN' else 'light'),
    ]
    for c in candidates:
        if c and os.path.isdir(c):
            return os.path.normpath(c)
    return ''


def _run(src: str, tmp_path, cwd=None):
    f = tmp_path / 'driver.light'
    f.write_text(src + '\n打印("' + DONE_MARK + '")\n', encoding='utf-8', newline='\n')
    env = {k: v for k, v in os.environ.items() if k not in ('HARNESS_ROOT', 'HARNESS_CWD')}
    # 本卡只碰后端会话目录，但 Web服务端 间接依赖 lightplugin 的 生产挂载；
    # worker 的 worktree 在 .hive/wt（无 ../lightplugin），必须显式给路径，
    # 否则 Light 报 “No module named 生产挂载”，5 条用例会集体假红。
    for key in ('LIGHTPLUGIN', 'LIGHT_MERGE'):
        found = _find_sibling(key)
        if found:
            env[key] = found
        else:
            env.pop(key, None)
    proc = subprocess.Popen(
        [sys.executable, RUNNER, str(f)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', errors='replace',
        cwd=str(cwd or tmp_path), env=env,
    )
    buf = []
    reader = threading.Thread(target=lambda: buf.extend(iter(proc.stdout)), daemon=True)
    reader.start()
    deadline = time.time() + TIMEOUT_SEC
    done = False
    while time.time() < deadline:
        if DONE_MARK in ''.join(buf):
            done = True
            break
        if proc.poll() is not None:
            reader.join(timeout=10)
            if DONE_MARK in ''.join(buf):
                done = True
            break
        time.sleep(0.2)
    try:
        proc.kill()
    except Exception:
        pass
    reader.join(timeout=10)
    combined = ''.join(buf)
    kv = {}
    for line in combined.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    if not done:
        # 进程还挂着且没见到标记 = 业务真没跑完（真 hang），按原语义抛超时
        if proc.poll() is None:
            raise subprocess.TimeoutExpired([sys.executable, RUNNER, str(f)],
                                            TIMEOUT_SEC, output=combined)
        # 进程已退出但无标记 = 崩溃/业务失败：返回真实退出码，交给业务断言红
        return proc.returncode, combined, kv
    # T-0395 诊断留痕：写到 worktree 下（仅本地排查用，不参与 git 提交）
    try:
        debug = os.path.join(ROOT, '.hive', 'verify-debug')
        os.makedirs(debug, exist_ok=True)
        with open(os.path.join(debug, 'T0395-' + os.path.basename(str(f)) + '.log'),
                  'w', encoding='utf-8') as fh:
            fh.write('rc=0(done)\n' + combined)
    except OSError:
        pass
    return 0, combined, kv


def _same(a: str, b: str) -> bool:
    norm = lambda s: os.path.normcase(os.path.normpath(s.strip()))
    return norm(a) == norm(b)


@pytest.fixture
def short_root():
    """T-0523 判据侧短根：会话存储把「会话工作目录」整条路径编码成磁盘目录名
    （--<转义路径>--），pytest tmp_path 的超长中文名编码后超 Windows MAX_PATH(260)，
    增量保存创建目录失败 → 处理对话 500「会话保存失败」（修前被进程挂住掩盖）。
    改用系统 Temp 下的短根目录，语义与 tmp_path 等价（任意临时目录），业务断言不变。"""
    d = pathlib.Path(tempfile.mkdtemp(prefix='t0523'))
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


BOOT = '''
从 web服务器 导入 Web服务端
从 会话存储 导入 会话存储
从 持久化 导入 读入会话
从 工作目录 导入 解析工作目录, 断言可用
从 工具_路径安全 导入 取根目录, 解析安全路径
从 文件系统 导入 创建目录, 写入文件, 路径连接
从 字符串处理 导入 编码
从 JSON 导入 解析JSON, 序列化JSON
从 内置核心字典 导入 字典获取
从 认证 导入 初始化认证
'''


def _new_service(root):
    return f'''
初始化认证()
设 根 为 "{_lp(root)}"
设 库 为 新建 会话存储(路径连接(根, "sessions"))
设 服务 为 新建 Web服务端()
服务.设置会话库(库)
'''


def _body(title, cwd_expr=None):
    if cwd_expr is None:
        return f'序列化JSON(["标题": "{title}"])'
    return f'序列化JSON(["标题": "{title}", "工作目录": {cwd_expr}])'


# --------------------------------------------------------------------------- #
# 1. 两条会话各自不同目录并发存在，路径安全各按各根（反证）
# --------------------------------------------------------------------------- #

# T-0523：driver 重导入 web服务器（冷启动约 59s），并发争用下全局 60s 会先杀判据；沿 T-0456 先例放宽到 300s。
@pytest.mark.timeout(300)
def test_两条会话不同目录并发存在且路径安全各按各根(tmp_path):
    a = tmp_path / '甲项目'
    b = tmp_path / '乙项目'
    a.mkdir(); b.mkdir()
    (a / 'own.txt').write_text('A', encoding='utf-8')
    (b / 'own.txt').write_text('B', encoding='utf-8')

    src = BOOT + _new_service(tmp_path) + f'''
设 甲目录 为 "{_lp(a)}"
设 乙目录 为 "{_lp(b)}"
设 甲应 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{{}},"体":编码({_body('甲', '甲目录')})], "")
设 乙应 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{{}},"体":编码({_body('乙', '乙目录')})], "")
设 甲元 为 解析JSON(甲应["体"])
设 乙元 为 解析JSON(乙应["体"])
设 甲会 为 服务.取会话(甲元["id"])
设 乙会 为 服务.取会话(乙元["id"])
设 甲根 为 取根目录(甲会.取工作目录())
设 乙根 为 取根目录(乙会.取工作目录())
打印("状态甲=" + 转字符串(甲应["状态"]))
打印("状态乙=" + 转字符串(乙应["状态"]))
打印("甲cwd=" + 甲会.取工作目录())
打印("乙cwd=" + 乙会.取工作目录())
打印("甲读自己=" + 转字符串(解析安全路径(甲根, "own.txt")["ok"]))
打印("乙读自己=" + 转字符串(解析安全路径(乙根, "own.txt")["ok"]))
打印("甲读乙=" + 转字符串(解析安全路径(甲根, "../乙项目/own.txt")["ok"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['状态甲'] == '200' and kv['状态乙'] == '200', out
    assert _same(kv['甲cwd'], str(a)), f'甲会话 cwd 不对：{out}'
    assert _same(kv['乙cwd'], str(b)), f'乙会话 cwd 不对：{out}'
    assert kv['甲读自己'] == 'True' and kv['乙读自己'] == 'True', f'各自读自己目录被拒\n{out}'
    assert kv['甲读乙'] == 'False', f'甲越界读到乙的文件（各根未生效）\n{out}'


# --------------------------------------------------------------------------- #
# 2. GET /api/sessions/:id 的 cwd，与重启后 cwd 不丢
# --------------------------------------------------------------------------- #

# T-0523：driver 重导入 web服务器（冷启动约 59s），并发争用下全局 60s 会先杀判据；沿 T-0456 先例放宽到 300s。
@pytest.mark.timeout(300)
def test_会话详情cwd与重启后cwd不丢(tmp_path):
    target = tmp_path / '项目'
    target.mkdir()

    src = BOOT + _new_service(tmp_path) + f'''
设 目录 为 "{_lp(target)}"
设 应 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{{}},"体":编码({_body('持久', '目录')})], "")
设 元 为 解析JSON(应["体"])
设 详 为 服务.处理会话详情(元["id"])
设 详体 为 解析JSON(详["体"])
打印("id=" + 元["id"])
打印("详情cwd=" + 详体["工作目录"])
# 新实例（模拟重启）：索引元数据与新 Web服务端 都要能恢复 cwd
设 库2 为 新建 会话存储(路径连接(根, "sessions"))
设 服务2 为 新建 Web服务端()
服务2.设置会话库(库2)
设 元2 为 库2.取元数据(元["id"])
设 会2 为 服务2.取会话(元["id"])
打印("索引cwd=" + 元2["工作目录"])
打印("重启cwd=" + 会2.取工作目录())
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert _same(kv['详情cwd'], str(target)), f'详情没有 cwd\n{out}'
    assert _same(kv['索引cwd'], str(target)), f'索引没持久化 cwd\n{out}'
    assert _same(kv['重启cwd'], str(target)), f'重启后 cwd 丢失\n{out}'


# --------------------------------------------------------------------------- #
# 3. 非法目录 400，且索引里没有新会话
# --------------------------------------------------------------------------- #

# T-0523：driver 重导入 web服务器（冷启动约 59s），并发争用下全局 60s 会先杀判据；沿 T-0456 先例放宽到 300s。
@pytest.mark.timeout(300)
def test_非法目录400且不建会话(tmp_path):
    a_file = tmp_path / '是文件.txt'
    a_file.write_text('x', encoding='utf-8')

    src = BOOT + _new_service(tmp_path) + f'''
设 前数 为 长(库.列表会话())
设 缺 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{{}},"体":编码({_body('缺', '"' + _lp(tmp_path / '不存在') + '"')})], "")
设 文 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{{}},"体":编码({_body('文', '"' + _lp(a_file) + '"')})], "")
设 相 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{{}},"体":编码({_body('相', '"relative/dir"')})], "")
设 后数 为 长(库.列表会话())
打印("缺状态=" + 转字符串(缺["状态"]))
打印("文状态=" + 转字符串(文["状态"]))
打印("相状态=" + 转字符串(相["状态"]))
打印("缺体=" + 转字符串(缺["体"]))
打印("前数=" + 转字符串(前数))
打印("后数=" + 转字符串(后数))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['缺状态'] == kv['文状态'] == kv['相状态'] == '400', f'非法目录未拒绝\n{out}'
    assert kv['缺体'].strip(), f'400 必须带明确理由\n{out}'
    assert kv['前数'] == kv['后数'], f'非法请求写进了索引\n{out}'


# --------------------------------------------------------------------------- #
# 4. 不传工作目录时回退全局（旧行为不变）
# --------------------------------------------------------------------------- #

# T-0523：driver 重导入 web服务器（冷启动约 59s），并发争用下全局 60s 会先杀判据；沿 T-0456 先例放宽到 300s。
@pytest.mark.timeout(300)
def test_不传目录回退全局(tmp_path):
    g = tmp_path / '全局'
    g.mkdir()

    src = BOOT + _new_service(tmp_path) + f'''
设 全局 为 "{_lp(g)}"
服务.生效工作目录 为 全局
设 应 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{{}},"体":编码({_body('默认')})], "")
设 元 为 解析JSON(应["体"])
设 会 为 服务.取会话(元["id"])
设 懒 为 服务.取会话("")
打印("显式cwd=" + 会.取工作目录())
打印("惰性cwd=" + 懒.取工作目录())
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert _same(kv['显式cwd'], str(g)), f'未回退全局：{out}'
    assert _same(kv['惰性cwd'], str(g)), f'惰性建会话未回退全局：{out}'


# --------------------------------------------------------------------------- #
# 5. POST /v1/chat/completions 首条消息带 工作目录 → 写入新会话头信息
# --------------------------------------------------------------------------- #
# T-0523：真起服务的 E2E——冷启动实测约 59s（见 test_T0456_收口接线.py 注释），
# pytest.ini 全局 --timeout=60 会在服务起完前先杀判据（修前留证：64s Timeout）。
# 沿 T-0456 先例显式放宽到 300s；subprocess 层 TIMEOUT_SEC=120 不动，仍先于 300 出清晰报错。
@pytest.mark.timeout(300)
def test_对话首条消息带目录写入新会话头信息(tmp_path, short_root):
    target = short_root / '聊天项目'
    target.mkdir()
    bad_dir = short_root / '不存在聊天目录'

    src = BOOT + """
从 总入口 导入 组装注册表
从 流 导入 造块开始, 造文本增量, 造块结束, 造结束, 造停止原因

类 模拟客户端:
  属性 模型名 等于 "mock"
  段落 构造:
    设 己.模型名 为 "mock"
  段落 对话响应(消息表, 选项表, 工具表, 增量回调 = 空):
    设 文本 为 "ok"
    返回 [造块开始(0, "text"), 造文本增量(0, 文本), 造块结束(0, ["type":"text","text":文本]), 造结束(造停止原因())]
""" + _new_service(short_root) + f"""
服务.配置(新建 模拟客户端(), 组装注册表(), 根, 30.0, "", 空)
设 目录 为 "{_lp(target)}"
设 聊天体 为 序列化JSON(["model":"mock","messages":[["role":"user","content":"你好"]],"工作目录":目录])
设 应 为 服务.处理对话(["方法":"POST","路径":"/v1/chat/completions","头":{{}},"体":编码(聊天体)], "", "")
设 坏体 为 序列化JSON(["model":"mock","messages":[["role":"user","content":"你好"]],"工作目录":"{_lp(bad_dir)}"])
设 坏应 为 服务.处理对话(["方法":"POST","路径":"/v1/chat/completions","头":{{}},"体":编码(坏体)], "", "")
设 标识 为 ""
遍历 键 之 字典键列表(服务.会话表):
  设 标识 为 键
设 会 为 服务.会话表[标识]
设 元 为 库.取元数据(标识)
打印("状态=" + 转字符串(应["状态"]))
打印("坏状态=" + 转字符串(坏应["状态"]))
打印("cwd=" + 会.取工作目录())
打印("键=" + 标识)
打印("库数=" + 转字符串(长(库.列表会话())))
设 索引值 为 "空"
如果 元 != 空:
  设 索引值 为 元["工作目录"]
打印("索引cwd=" + 索引值)
"""
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['状态'] == '200', f'对话失败\n{out}'
    assert kv['坏状态'] == '400', f'completions 非法目录未拒绝\n{out}'
    assert _same(kv['cwd'], str(target)), f'首条消息没把目录写进会话头信息\n{out}'
    assert _same(kv['索引cwd'], str(target)), f'索引没记下会话目录\n{out}'


# --------------------------------------------------------------------------- #
# 6. 空体 / 非字典体仍按旧行为建会话（T-0395 主控补丁：多了可选键不能把 200 变 500）
# --------------------------------------------------------------------------- #

# T-0523：driver 重导入 web服务器（冷启动约 59s），并发争用下全局 60s 会先杀判据；沿 T-0456 先例放宽到 300s。
@pytest.mark.timeout(300)
def test_空体与非字典体仍建会话(tmp_path):
    src = BOOT + _new_service(tmp_path) + '''
设 空体 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{}, "体":编码("")], "")
设 数组体 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{}, "体":编码("[1,2]")], "")
设 坏体 为 服务.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{}, "体":编码("{坏JSON")], "")
打印("空状态=" + 转字符串(空体["状态"]))
打印("数组状态=" + 转字符串(数组体["状态"]))
打印("坏状态=" + 转字符串(坏体["状态"]))
打印("数=" + 转字符串(长(库.列表会话())))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['空状态'] == '200' and kv['数组状态'] == '200' and kv['坏状态'] == '200', \
        f'空体/非字典体被拒（旧行为是建会话）\n{out}'
    assert kv['数'] == '3', f'三条请求应各建一个会话\n{out}'
