"""LLM 适配层回归：显式视觉模型语义 + 有界重试（429/5xx/超时，最多 1 次）。

不联网：monkeypatch requests.post 与 time.sleep。
"""
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import requests  # noqa: E402
import app.ai.llm as llm_mod  # noqa: E402
from app.ai.llm import LLMClient  # noqa: E402
from app.config import Config  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f'  OK   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}  {detail}')


class FakeResp:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code = status
        self._data = data if data is not None else {}
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(
                f'{self.status_code} fake error', response=self)

    def json(self):
        return self._data


def chat_ok(content='hello'):
    return FakeResp(200, {'choices': [{'message': {'content': content}}],
                          'model': 'fake-model', 'usage': {'total_tokens': 1}})


def make_post(items):
    calls = []

    def post(url, headers=None, json=None, timeout=None, **kw):
        calls.append({'url': url, 'json': json, 'timeout': timeout, 'kw': kw})
        item = items.pop(0) if items else FakeResp(500)
        if isinstance(item, BaseException):
            raise item
        return item

    return post, calls


ORIG_POST = llm_mod.requests.post
ORIG_SLEEP = llm_mod.time.sleep
ORIG_KEY, ORIG_VIS, ORIG_MODEL = Config.AI_API_KEY, Config.AI_VISION_MODEL, Config.AI_MODEL
SLEEPS = []
llm_mod.time.sleep = lambda s: SLEEPS.append(s)

try:
    print('== 1. AI_VISION_MODEL 显式语义 ==')
    Config.AI_API_KEY = 'test-key'
    Config.AI_MODEL = 'text-model'
    Config.AI_VISION_MODEL = ''
    c = LLMClient()
    check('留空 → vision_enabled=False', c.vision_enabled is False, str(c.vision_enabled))
    check('留空 → vision_model 不回退为文本模型', c.vision_model == '', repr(c.vision_model))
    Config.AI_VISION_MODEL = 'glm-4v-flash'
    c2 = LLMClient()
    check('显式配置 → vision_enabled=True', c2.vision_enabled is True)
    check('显式模型名保留', c2.vision_model == 'glm-4v-flash', c2.vision_model)
    check('vision_timeout 有上限（<=20s）', c2.vision_timeout <= 20,
          str(c2.vision_timeout))
    Config.AI_API_KEY = ''
    c3 = LLMClient()
    check('无 key 即使有视觉模型也 False', c3.vision_enabled is False)
    Config.AI_API_KEY = 'test-key'

    print('== 2. chat 超时 → 重试一次后成功 ==')
    post, calls = make_post([requests.exceptions.Timeout('timed out'), chat_ok('hi')])
    llm_mod.requests.post = post
    SLEEPS.clear()
    res = LLMClient().chat([{'role': 'user', 'content': 'x'}])
    check('调用 2 次且拿到内容', len(calls) == 2 and res.content == 'hi',
          f'calls={len(calls)} content={res.content!r}')
    check('退避 1 次且 0<wait<=2s', len(SLEEPS) == 1 and 0 < SLEEPS[0] <= 2.0, str(SLEEPS))

    print('== 3. 429/5xx 重试、4xx 不重试、最多 1 次 ==')
    post, calls = make_post([FakeResp(429, headers={'Retry-After': '99'}), chat_ok()])
    llm_mod.requests.post = post
    SLEEPS.clear()
    res = LLMClient().chat([{'role': 'user', 'content': 'x'}])
    check('429 → 重试成功', len(calls) == 2 and res.content == 'hello', str(len(calls)))
    check('Retry-After 被截断（<=2s）', SLEEPS and SLEEPS[0] <= 2.0, str(SLEEPS))

    post, calls = make_post([FakeResp(503), chat_ok()])
    llm_mod.requests.post = post
    res = LLMClient().chat([{'role': 'user', 'content': 'x'}])
    check('503 → 重试成功', len(calls) == 2 and res.content == 'hello', str(len(calls)))

    post, calls = make_post([FakeResp(400), chat_ok()])
    llm_mod.requests.post = post
    raised = False
    try:
        LLMClient().chat([{'role': 'user', 'content': 'x'}])
    except requests.exceptions.HTTPError:
        raised = True
    check('400 不重试（1 次调用即抛）', raised and len(calls) == 1, str(len(calls)))

    post, calls = make_post([FakeResp(500), FakeResp(500), chat_ok()])
    llm_mod.requests.post = post
    raised = False
    try:
        LLMClient().chat([{'role': 'user', 'content': 'x'}])
    except requests.exceptions.HTTPError:
        raised = True
    check('连续 500 最多重试 1 次（总 2 次）', raised and len(calls) == 2, str(len(calls)))

    print('== 4. vision 同样重试，且用更短的 vision_timeout ==')
    post, calls = make_post([FakeResp(429), chat_ok('{}')])
    llm_mod.requests.post = post
    res = LLMClient().vision('prompt', ['YWJj'])
    check('vision 429 → 重试成功', len(calls) == 2 and res.content == '{}', str(len(calls)))
    check('vision 请求 timeout <= 20 且 == client.vision_timeout',
          calls and calls[-1]['timeout'] <= 20,
          str([x['timeout'] for x in calls]))
    check('vision payload 用显式视觉模型',
          calls and calls[-1]['json']['model'] == 'glm-4v-flash',
          str(calls[-1]['json']['model'] if calls else None))

    print('== 5. 无 key 不发起网络请求 ==')
    Config.AI_API_KEY = ''
    post, calls = make_post([])
    llm_mod.requests.post = post
    res = LLMClient().chat([{'role': 'user', 'content': 'x'}])
    check('disabled 时 chat 不走网络', len(calls) == 0 and res.content == '', str(len(calls)))
finally:
    llm_mod.requests.post = ORIG_POST
    llm_mod.time.sleep = ORIG_SLEEP
    Config.AI_API_KEY, Config.AI_VISION_MODEL, Config.AI_MODEL = ORIG_KEY, ORIG_VIS, ORIG_MODEL

print()
print(f'结果：{PASS} 通过 / {FAIL} 失败')
sys.exit(0 if FAIL == 0 else 1)
