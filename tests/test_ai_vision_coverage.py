"""VLM 部分帧失败 → coverage/partial 语义与切片 unknown 回归（不联网）。"""
import json
import os
import ssl
import sys
import tempfile

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app.ai.llm as llm_mod  # noqa: E402
from app.ai import tools  # noqa: E402
from app.ai.llm import LLMResult  # noqa: E402
from app.ai.segment_audit import _aggregate, _segment_verdict  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f'  OK   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}  {detail}')


def _vision_json(scene='图书馆'):
    return json.dumps({'scene': scene, 'persons': 1, 'text_in_image': '',
                       'risky': [], 'tags': ['校园'], 'safe': True}, ensure_ascii=False)


class _FakeVisionClient:
    vision_model = 'stub-vlm'
    vision_enabled = True
    plan = []
    calls = 0

    def vision(self, prompt, image_b64_list, max_tokens=700):
        type(self).calls += 1
        action = type(self).plan.pop(0) if type(self).plan else 'ok'
        if action == 'err':
            raise RuntimeError('stub network boom')
        if action == 'bad':
            return LLMResult(content='不是 JSON', model='stub', latency_ms=1)
        return LLMResult(content=_vision_json(), model='stub', latency_ms=1)


ORIG_LLM = llm_mod.LLMClient
ORIG_SELECT = tools.frame_select
ORIG_BUDGET = tools._VLM_TOTAL_BUDGET
llm_mod.LLMClient = _FakeVisionClient
tools.frame_select = lambda paths, keep=4: [{'path': p, 'index': i} for i, p in enumerate(paths[:keep])]

tmp = tempfile.TemporaryDirectory()
paths = []
for i in range(3):
    p = os.path.join(tmp.name, f'f{i}.jpg')
    with open(p, 'wb') as f:
        f.write(b'fake-image-bytes-' + bytes([65 + i]))
    paths.append(p)


def run_vlm(plan, n=3):
    tools._VLM_CACHE.clear()
    _FakeVisionClient.plan = list(plan)
    _FakeVisionClient.calls = 0
    return tools.vlm_describe(paths[:n], 'x.mp4', max_frames=n)


try:
    print('== 1. 全部成功 → coverage=1.0 / partial=False ==')
    r = run_vlm(['ok', 'ok', 'ok'])
    check('ok=True', r.get('ok') is True)
    check('coverage=1.0', r.get('coverage') == 1.0, str(r.get('coverage')))
    check('partial=False', r.get('partial') is False, str(r.get('partial')))
    check('expected_frames=3', r.get('expected_frames') == 3, str(r.get('expected_frames')))
    check('调用 3 次（每帧 1 次）', _FakeVisionClient.calls == 3, str(_FakeVisionClient.calls))

    print('== 2. 中间帧失败 → coverage=0.67 / partial=True ==')
    r = run_vlm(['ok', 'err', 'ok'])
    check('ok=True（有部分结果）', r.get('ok') is True)
    check('coverage=0.67', r.get('coverage') == 0.67, str(r.get('coverage')))
    check('partial=True', r.get('partial') is True, str(r.get('partial')))
    check('只接受 2 帧结果', len(r.get('frames') or []) == 2, str(len(r.get('frames') or [])))
    check('错误被记录', bool(r.get('errors')), str(r.get('errors')))
    check('异常不再叠加第二层重试（3 帧 = 3 次调用）', _FakeVisionClient.calls == 3,
          str(_FakeVisionClient.calls))

    print('== 3. 非 JSON 返回允许再试一次（tools 层 JSON 重试） ==')
    r = run_vlm(['bad', 'ok'], 1)
    check('bad → 重试后成功', r.get('ok') is True and len(r.get('frames') or []) == 1)
    check('该帧调用 2 次', _FakeVisionClient.calls == 2, str(_FakeVisionClient.calls))
    check('coverage=1.0', r.get('coverage') == 1.0, str(r.get('coverage')))

    print('== 4. 全部失败 → ok=False / coverage=0 / partial=True ==')
    r = run_vlm(['err', 'err', 'err'])
    check('ok=False', r.get('ok') is False)
    check('coverage=0.0', r.get('coverage') == 0.0, str(r.get('coverage')))
    check('partial=True', r.get('partial') is True)
    check('expected_frames=3', r.get('expected_frames') == 3, str(r.get('expected_frames')))

    print('== 5. 总预算耗尽 → 后续帧跳过并保留 partial ==')
    tools._VLM_TOTAL_BUDGET = -1
    r = run_vlm(['ok', 'ok', 'ok'])
    check('预算耗尽不调用模型', _FakeVisionClient.calls == 0, str(_FakeVisionClient.calls))
    check('预算耗尽 → ok=False / partial=True',
          r.get('ok') is False and r.get('partial') is True, str(r.get('ok')))
    check('错误说明提到总预算',
          any('总预算' in e for e in (r.get('errors') or [])), str(r.get('errors')))
    tools._VLM_TOTAL_BUDGET = ORIG_BUDGET

    print('== 6. 切片：partial → unknown → 聚合 manual ==')
    seg = _segment_verdict({'ok': True, 'partial': True, 'coverage': 0.5,
                            'risks': [], 'categories': []})
    check('partial 段 → unknown', seg.get('verdict') == 'unknown', str(seg.get('verdict')))
    agg = _aggregate([{'start': 0, 'end': 4, 'verdict': 'unknown', 'score': 50,
                       'categories': [], 'risks': [], 'kw_hits': {}},
                      {'start': 4, 'end': 8, 'verdict': 'pass', 'score': 95,
                       'categories': [], 'risks': [], 'kw_hits': {}}])
    check('含 unknown 段 → 整体 manual', agg.get('verdict') == 'manual', str(agg.get('verdict')))
    check('unknown 仍为 fail-closed 证据强度语义',
          agg.get('evidence_strength') == 1, str(agg.get('evidence_strength')))
finally:
    llm_mod.LLMClient = ORIG_LLM
    tools.frame_select = ORIG_SELECT
    tools._VLM_TOTAL_BUDGET = ORIG_BUDGET
    tools._VLM_CACHE.clear()
    tmp.cleanup()

print()
print(f'结果：{PASS} 通过 / {FAIL} 失败')
sys.exit(0 if FAIL == 0 else 1)
