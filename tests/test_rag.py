"""RAG 改进回归：去单字 token、相关度阈值、关键词命中、查询含 VLM 中文类别。"""
import importlib.util
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.ai import rag  # noqa: E402
from app.ai.agent import AuditAgent  # noqa: E402

spec = importlib.util.spec_from_file_location(
    'rag_eval_local', os.path.join(ROOT, 'tools', 'rag_eval.py'))
rag_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rag_eval)

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f'  OK   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}  {detail}')


print('== 1. token：去单字 CJK，保留 bigram/英文 ==')
toks = rag._tokens('成人礼')
check('成人礼 → 成人/人礼', toks == ['成人', '人礼'], str(toks))
toks2 = rag._tokens('ABC 123 校园 图书馆')
check('保留英文/数字词', all(t in toks2 for t in ('abc', '123')), str(toks2))
check('无单字 CJK token', all(len(t) >= 2 for t in toks2), str(toks2))
check('纯单字查询无 token', rag._tokens('的') == [], str(rag._tokens('的')))

print('== 2. 核心行为：成人礼/实验/广告/无关 ==')
hits = rag.retrieve('成人礼', 3)
check('成人礼 → R2-2', bool(hits) and hits[0]['id'] == 'R2-2', str([h['id'] for h in hits]))
check('成人礼 top1 分 1.0 且带 raw/coverage',
      bool(hits) and hits[0]['score'] == 1.0 and hits[0]['raw'] > 0
      and 0 < hits[0]['coverage'] <= 1, str(hits[:1]))
ids = [h['id'] for h in rag.retrieve('课堂实验演示 佩戴护目镜', 3)]
check('实验演示 → R3-1', 'R3-1' in ids, str(ids))
ids = [h['id'] for h in rag.retrieve('加微信 日结兼职', 3)]
check('加微信 → R6-1', ids[:1] == ['R6-1'], str(ids))
check('完全无关文本 → 空', rag.retrieve('我是一段完全无关的文本', 3) == [],
      str(rag.retrieve('我是一段完全无关的文本', 3)))
check('食堂番茄炒蛋 → 空', rag.retrieve('今天食堂的番茄炒蛋真好吃', 3) == [],
      str([h['id'] for h in rag.retrieve('今天食堂的番茄炒蛋真好吃', 3)]))
check('校园风景航拍 → 空', rag.retrieve('校园风景 晚霞 航拍', 3) == [],
      str([h['id'] for h in rag.retrieve('校园风景 晚霞 航拍', 3)]))

print('== 3. 阈值/归一化合理性 ==')
for q in ('裸体 色情 低俗', '实验室 酒精灯 明火 操作规范', '赌博 毒品 香烟'):
    hs = rag.retrieve(q, 4)
    check(f'{q} → 非空且分数有序≤1',
          bool(hs) and hs[0]['score'] == 1.0
          and all(0 < h['score'] <= 1.0 for h in hs)
          and all(hs[i]['score'] >= hs[i + 1]['score'] for i in range(len(hs) - 1)),
          str([(h['id'], h['score']) for h in hs]))

print('== 4. 小样本评测集（20 正例 + 17 反例） ==')
check('评测集规模 >= 12 正例', len(rag_eval.POSITIVE_CASES) >= 12,
      str(len(rag_eval.POSITIVE_CASES)))
check('含无关反例 >= 8', len(rag_eval.NEGATIVE_QUERIES) >= 8,
      str(len(rag_eval.NEGATIVE_QUERIES)))
res = rag_eval.evaluate()
print(f"     hit@1={res['hit_at_1']:.3f} ({round(res['hit_at_1']*res['positive_total'])}/{res['positive_total']}), "
      f"hit@3={res['hit_at_3']:.3f}, noise={res['noise_rate']:.3f} ({res['noise_count']}/{res['negative_total']})")
check('hit@1 >= 0.90', res['hit_at_1'] >= 0.90, str(res['hit_at_1']))
check('hit@3 >= hit@1', res['hit_at_3'] >= res['hit_at_1'], str(res['hit_at_3']))
check('无关噪声率 <= 0.05', res['noise_rate'] <= 0.05, str(res['noise_rate']))

print('== 5. agent RAG query 补上 VLM 中文类别 ==')
q = AuditAgent._build_query('clip.mp4', {'scores': {'porn': 0.9},
    'vlm': {'ok': True, 'categories': ['广告营销'], 'tags': ['校园'],
            'text': '加微信', 'risks': [{'type': '广告营销'}]}}, {'text': ''})
check('query 含 VLM categories', '广告营销' in q, q)
check('query 含 CLIP 高分中文映射', '色情低俗' in q, q)
check('用该 query 能召回 R6-1', 'R6-1' in [h['id'] for h in rag.retrieve(q, 4)],
      str([h['id'] for h in rag.retrieve(q, 4)]))
q2 = AuditAgent._build_query('x.mp4', {'scores': {},
    'vlm': {'ok': True, 'categories': ['色情低俗'], 'tags': [], 'text': '', 'risks': []}},
    {'text': ''})
check('仅中文类别也能召回 R2-1', 'R2-1' in [h['id'] for h in rag.retrieve(q2, 4)],
      str([h['id'] for h in rag.retrieve(q2, 4)]))

print()
print(f'结果：{PASS} 通过 / {FAIL} 失败')
sys.exit(0 if FAIL == 0 else 1)
