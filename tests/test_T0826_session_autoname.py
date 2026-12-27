# -*- coding: utf-8 -*-
"""T-0826 判据：新会话首条消息自动命名（WebUI 默认流式路径）。

用户现场：新建会话后侧栏/顶栏一直叫「新会话」；非流式路径其实已有标题生成，
但 WebUI 走的是流式 `后台跑一轮`，漏了那段，于是永远不改名。

判据：
  a. 真起 Web 服务 + mock LLM，首轮流式请求后 `/api/sessions` 标题不再等于「新会话」，
     且 SSE 里有 `会话标题` 帧、标题与会话库一致；
  b. 第二条消息不覆盖首条标题；
  c. 用户先手动命名（非「新会话」）时，首轮自动命名不得覆盖；
  d. 前端收到 `会话标题` 帧会同步顶栏 + 侧栏（静态锚点 + DOM 行为）；
  e. 非流式路径仍走同一入口。
"""
import importlib
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
SIDEBAR_JS = os.path.join(ROOT, 'webui', 'sidebar.js')
WEB_LIGHT = os.path.join(ROOT, 'src', 'web服务器.light')

# 复用 T-0557 的真服务 + 本地 mock LLM harness（起服务/端口/鉴权/请求都已封装）。
# 该模块的 fixture 只有被 pytest 请求时才启动，import 本身无副作用。
_T0557 = importlib.import_module('tests.test_T0557_排队全链路E2E')


def _frames(body):
    out = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith('data:'):
            continue
        raw = line[5:].strip()
        if not raw or raw == '[DONE]':
            continue
        try:
            out.append(json.loads(raw))
        except ValueError:
            pass
    return out


def _sessions(srv):
    st, body = srv.get('/api/sessions')
    assert st == 200, (st, body[:400])
    data = json.loads(body)
    assert isinstance(data, list), data
    return data


def _title_of(srv, sid):
    for meta in _sessions(srv):
        if meta.get('id') == sid:
            return str(meta.get('标题') or '')
    return ''


def _new_chat(srv, text):
    return srv.post('/v1/chat/completions', {
        'messages': [{'role': 'user', 'content': text}],
        'stream': True,
    })


@pytest.fixture(scope='module')
def _t0826_server(tmp_path_factory):
    # T-1332：Windows 冷启动真服务 ~90-140s；两条 E2E 共用同一个服务/mock
    # （各自创建独立 session，互不覆盖），避免起两次服务在并行全量里触发 180s 超时。
    work = tmp_path_factory.mktemp('t0826')
    mock = _T0557._Mock(work)
    srv = _T0557._Server(work, mock)
    try:
        yield srv
    finally:
        srv.stop()
        mock.stop()


def test_首轮流式消息自动命名且推送标题帧(_t0826_server):
    srv = _t0826_server
    first = '咱们的lightharness项目，运行新会话后，不像其它的 agent 那样自动给一个会话名'
    st, body = _new_chat(srv, first)
    assert st == 200, (st, body[:800])
    frames = _frames(body)
    sessions = [f for f in frames if f.get('种类') == '会话']
    titled = [f for f in frames if f.get('种类') == '会话标题']
    assert sessions, '流里缺会话绑定帧: %s' % frames[:5]
    sid = sessions[0].get('session_id')
    assert sid, sessions[0]
    title = _title_of(srv, sid)
    assert title and title != '新会话', '首轮流式消息后标题仍是默认值: %r' % title
    assert title == 'lightharness项目', '标题应取首句并去掉口头前缀: %r' % title
    assert titled, '流里缺「会话标题」帧（前端无法即时更新侧栏）'
    assert titled[0].get('标题') == title, titled[0]

    # b. 第二条不覆盖首条标题
    st2, body2 = _new_chat(srv, '第二条消息不应该改标题')
    assert st2 == 200, (st2, body2[:400])
    assert _title_of(srv, sid) == title, '第二条消息覆盖了首条标题'


def test_手动命名不被首轮覆盖(_t0826_server):
    srv = _t0826_server
    st, body = srv.post('/api/sessions', {'标题': '我手动起的名字'})
    assert st == 200, (st, body[:400])
    sid = json.loads(body).get('id')
    assert sid, body[:400]
    st2, body2 = srv.post('/v1/chat/completions', {
        'messages': [{'role': 'user', 'content': '首条消息不应覆盖手动标题'}],
        'stream': True, 'session_id': sid,
    })
    assert st2 == 200, (st2, body2[:400])
    assert _title_of(srv, sid) == '我手动起的名字', '首轮自动命名覆盖了手动标题'


def test_静态_双路径共用自动命名入口():
    web = open(WEB_LIGHT, 'r', encoding='utf-8').read()
    app = open(APP_JS, 'r', encoding='utf-8').read()
    sidebar = open(SIDEBAR_JS, 'r', encoding='utf-8').read()

    assert '段落 自动命名会话(服务, 会话标识, 首条文本):' in web, '缺唯一命名入口'
    assert '自动命名会话(服务, 会话标识, 载具["文本"])' in web, '流式路径未调用自动命名'
    assert '["种类": "会话标题"' in web, '流式路径未推「会话标题」帧'
    assert '自动命名会话(服务, 实际会话标识, 载具["文本"])' in web, '非流式路径未共用入口'
    assert '如果 当前元数据.获取("标题", "") != "新会话"' in web, '不得覆盖手动命名'

    assert 'json.种类 === "会话标题"' in app, '前端未处理「会话标题」帧'
    assert 'Sidebar.updateTitleLocal' in app, '前端标题帧未同步侧栏'
    assert 'updateTitleLocal: updateTitleLocal' in sidebar, 'Sidebar 未导出 updateTitleLocal'
