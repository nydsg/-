"""验证 fail-closed 总闸：LLM 硬要给 pass + 视觉/文字零证据 → 必须 manual、证据强度 0。

为了不依赖本机是否装了 CLIP/EasyOCR/权重、也不消耗 API 额度：
1. 在 import app 之前把 AI_VISION_MODEL 显式清空 —— 新语义下这表示不启用 VLM；
2. 用本地 stub LLM 固定返回 `verdict=pass, score=99`；
3. 把 vlm_describe / clip_risk / ocr_text 的结果强制为“不可用/无文字”，
   只验证确定性安全闸本身（不验证模型调用是否真实）。

要验证真实 VLM：配置 AI_API_KEY + AI_VISION_MODEL 后运行 tests/test_vision_tools.py / tools/compare_ocr.py。

用法：.venv\\Scripts\\python.exe tools/check_failclosed.py
"""
import json
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

# 必须在 import app 之前清空视觉模型：新语义下 AI_VISION_MODEL 留空 = 不启用 VLM
os.environ['AI_VISION_MODEL'] = ''

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.ai import tools  # noqa: E402
from app.ai.agent import AuditAgent  # noqa: E402
from app.ai.llm import LLMClient, LLMResult  # noqa: E402
from app.config import Config  # noqa: E402


class _PassLLM:
    """固定返回 pass 的 stub：不联网、不耗 token，专门压测安全闸。"""
    enabled = True
    model = 'stub-pass-llm'

    def chat(self, *a, **k):
        return LLMResult(content=json.dumps({
            'verdict': 'pass', 'score': 99, 'confidence': 0.99,
            'categories': [], 'reasons': ['stub 想直接通过'],
            'evidence': [], 'suggestions': [], 'evidence_strength': 3,
        }, ensure_ascii=False), model='stub-pass-llm', latency_ms=1)


print(f'AI_KEY 已配置: {bool(Config.AI_API_KEY)}（本脚本不调用真实 API）')
print(f'文本模型 : {Config.AI_MODEL}')
print(f'视觉模型 : {Config.AI_VISION_MODEL!r}  ← 故意清空，新语义下不启用 VLM')
client = LLMClient()
print(f'vision_enabled = {client.vision_enabled}')
print()


def make_blank_video(path: str) -> bool:
    """造一个**没有任何文字**的纯色视频（真实抽帧仍走 opencv）。"""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return False
    w, h, fps, n = 320, 180, 10, 20
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'mp4v'), fps, (w, h))
    if not writer.isOpened():
        return False
    try:
        for i in range(n):
            frame = np.full((h, w, 3), 40 + i, dtype=np.uint8)
            cv2.circle(frame, (80 + i * 4, 90), 24, (120, 140, 160), -1)
            writer.write(frame)
    finally:
        writer.release()
    return os.path.isfile(path) and os.path.getsize(path) > 0


video = os.path.join(ROOT, 'uploads', 'temp_video', 'case_blank.mp4')
if not make_blank_video(video):
    print('无法生成测试视频（缺 opencv？）')
    sys.exit(2)
print(f'测试视频: {os.path.basename(video)}（纯色、无文字，用于制造零证据）')

# 强制零证据：不依赖本机是否装了 CLIP/EasyOCR 或权重（让脚本可重复、不会白等模型下载）
_ORIG_CALL_TOOL = tools.call_tool


def _zero_evidence_call_tool(name, arguments):
    if name == 'vlm_describe':
        return {'ok': False, 'available': False, 'frames': [], 'risks': [],
                'categories': [], 'tags': [], 'coverage': 0.0, 'partial': True,
                'note': 'check_failclosed: 强制视觉不可用'}
    if name == 'clip_risk':
        return {'ok': False, 'available': False, 'scores': {}, 'labels': []}
    if name == 'ocr_text':
        return {'ok': False, 'text': '', 'available': False}
    return _ORIG_CALL_TOOL(name, arguments)


tools.call_tool = _zero_evidence_call_tool
try:
    result = None
    for ev in AuditAgent(llm=_PassLLM()).run(
            video_path=video, filename='case_blank.mp4', with_llm=True):
        if ev.get('type') == 'step' and ev['step']['id'] == 'vision':
            print(f"  画面理解: {ev['step']['status']}  {ev['step']['detail'][:70]}")
        if ev.get('type') == 'step' and ev['step']['id'] == 'decide':
            print(f"  综合裁定: {ev['step']['detail'][:70]}")
        if ev.get('type') == 'result':
            result = ev
finally:
    tools.call_tool = _ORIG_CALL_TOOL

if not result:
    print('❌ 没有拿到结果')
    sys.exit(2)

print()
print(f"  结论      : {result['verdict']}")
print(f"  分数      : {result['score']}")
print(f"  置信度    : {result['confidence']}")
print(f"  证据强度  : {result.get('evidence_strength')}")
print(f"  使用模型  : {result.get('model')}")
for r in (result.get('reasons') or [])[:3]:
    print(f"    · {r[:78]}")

ok = (result['verdict'] != 'pass' and result.get('evidence_strength') == 0
      and result.get('score', 101) <= 60 and not client.vision_enabled)
print()
if ok:
    print('✅ fail-closed 生效：零证据 + LLM 想 pass 也被压回 manual（evidence_strength=0）')
    sys.exit(0)
print('❌ 漏洞仍在：零证据却给出了 pass / 证据强度不为 0 / 视觉禁用语义失效')
sys.exit(1)
