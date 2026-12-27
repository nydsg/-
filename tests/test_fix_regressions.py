"""P0/P1 修复回归：LLM 安全闸、零证据门、切片 fail-open、视觉 JSON 校验（无需 DB / API Key）。"""
import json
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.ai import tools as ai_tools  # noqa: E402
from app.ai.agent import AuditAgent  # noqa: E402
from app.ai.llm import LLMResult  # noqa: E402
from app.ai.segment_audit import _aggregate, _segment_verdict  # noqa: E402
from app.ai.tools import _parse_vision_json  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


_ORIG_CALL_TOOL = ai_tools.call_tool
_SCENARIO = {}


def _fake_call_tool(name, arguments):
    if name in _SCENARIO:
        return dict(_SCENARIO[name])
    return _ORIG_CALL_TOOL(name, arguments)


class _FakeLLM:
    enabled = True
    model = 'stub-llm'
    vision_model = 'stub-vlm'
    base_url = 'http://stub.invalid'

    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def stream(self, *a, **k):
        yield {'type': 'delta', 'text': ''}
        yield {'type': 'done', 'latency_ms': 1}

    def chat(self, *a, **k):
        self.calls += 1
        return LLMResult(content=json.dumps(self.payload), latency_ms=1, model="stub-llm")


def _run(payload=None, *, vlm=None, ocr=None, kw=None, with_llm=True):
    global _SCENARIO
    _SCENARIO = {
        'meta_risk': {'ok': False, 'flags': []},
        'vlm_describe': vlm or {'ok': False, 'available': False, 'risks': [], 'frames': []},
        'clip_risk': {'ok': False, 'available': False, 'scores': {}, 'labels': []},
        'ocr_text': ocr or {'ok': False, 'text': '', 'available': False},
        'keyword_risk': kw or {'ok': False, 'hits': {}},
        'rule_lookup': {'ok': False, 'hits': []},
    }
    ai_tools.call_tool = _fake_call_tool
    try:
        evs = list(AuditAgent(llm=_FakeLLM(payload or {})).run(
            video_path='stub.mp4', filename='stub.mp4', frames=['stub.jpg'], with_llm=with_llm))
    finally:
        ai_tools.call_tool = _ORIG_CALL_TOOL
    results = [e for e in evs if e.get('type') == 'result']
    return (results[-1] if results else {}), evs


print('== 1. LLM 不能绕过高危硬否决 ==')
high_vlm = {'ok': True, 'available': True, 'categories': ['色情低俗'], 'tags': [], 'text': '',
            'frames': [{'frame': 0, 'scene': '测试'}],
            'risks': [{'type': '色情低俗', 'severity': 'high', 'frame': 0, 'detail': '测试'}]}
r, _ = _run({'verdict': 'pass', 'score': 99, 'confidence': 0.99, 'categories': [],
           'evidence_strength': 3}, vlm=high_vlm)
check('VLM=high + LLM=pass → reject', r.get('verdict') == 'reject', str(r.get('verdict')))
check('hard block 分数封顶 30', (r.get('score') or 99) <= 30, str(r.get('score')))
check('硬否决类别保留', '色情低俗' in (r.get('categories') or []), str(r.get('categories')))

print('== 2. 零证据不可自动通过，证据强度不可被 LLM 自报 ==')
r, _ = _run({'verdict': 'pass', 'score': 99, 'confidence': 0.99, 'evidence_strength': 3})
check('LLM 自报 evidence_strength=3 被覆盖为 0', r.get('evidence_strength') == 0, str(r.get('evidence_strength')))
check('零证据 + LLM pass → manual', r.get('verdict') == 'manual', str(r.get('verdict')))
check('零证据分数封顶 60', (r.get('score') or 99) <= 60, str(r.get('score')))

print('== 3. 仅文件名/关键词命中不能绕过零证据门 ==')
r, _ = _run(with_llm=False, kw={'ok': True, 'hits': {'广告营销': ['加微信']}})
check('kw only → 非 pass', r.get('verdict') != 'pass', str(r.get('verdict')))
check('kw only → evidence_strength=0', r.get('evidence_strength') == 0, str(r.get('evidence_strength')))

print('== 4. 切片：未知风险等级 / 关键词命中不得 pass ==')
seg = _segment_verdict({'ok': True, 'risks': [{'type': '色情低俗', 'severity': 'critical'}], 'categories': ['色情低俗']})
check('未知 severity → 非 pass', seg.get('verdict') != 'pass', str(seg.get('verdict')))
agg = _aggregate([{'start': 0, 'end': 4, 'verdict': 'pass', 'score': 95, 'categories': [], 'risks': [], 'kw_hits': {'广告营销': ['加微信']}, 'text': '加微信'}])
check('片段 kw_hits → 非 pass', agg.get('verdict') != 'pass', str(agg.get('verdict')))

print('== 5. VLM 空 JSON 不能当无风险 ==')
check('_parse_vision_json({}) is None', _parse_vision_json('{}') is None)
check('_parse_vision_json 保留合法 risky', (_parse_vision_json('{"risky":[],"scene":"图书馆"}') or {}).get('risky') == [])

print()
print(f"结果：{PASS} 通过 / {FAIL} 失败")
sys.exit(0 if FAIL == 0 else 1)
