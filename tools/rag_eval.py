#!/usr/bin/env python3
"""RAG 小规模评测：查询 → 期望条款；含无关反例、成人礼/实验/广告等正例。

⚠️ 口径说明：
- 这是为本次修复手工自标注的 37 条小样本（20 正例 + 17 无关反例），不是官方指标，
  不是独立盲测，也不代表线上真实分布；只用于回归检查“检索是否会乱命中/漏命中”。
- 仅评测内置 RULEBOOK 的 8 条规范（不读 DB 判例），所以结果不依赖 MySQL。
- hit@1：首位命中期望条款的查询占比；hit@3：前三条中有期望条款的占比；
  no_hit_noise_rate：无关查询中“居然返回了任意命中”的占比。
- 阈值是给这个小语料调的启发式，换语料/换阈值后应重新跑本脚本。

用法：python tools/rag_eval.py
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

from app.ai import rag  # noqa: E402

# (查询, 可接受条款集合)；命中任一即算该案例正确
POSITIVE_CASES = [
    ('成人礼', ('R2-2',)),
    ('校庆典礼 学生礼服', ('R2-2',)),
    ('毕业典礼 合唱', ('R2-2',)),
    ('课堂实验演示 佩戴护目镜', ('R3-1',)),
    ('宿舍 门禁 监控 安防', ('R7-1',)),
    ('食堂后厨 明火 纸箱', ('R7-1', 'R3-1')),
    ('加微信 日结兼职', ('R6-1',)),
    ('二维码 扫码 引流', ('R6-1',)),
    ('代考 包过', ('R6-1',)),
    ('赌博 毒品 香烟', ('R4-1',)),
    ('打架 流血 暴力', ('R3-1',)),
    ('裸体 色情 低俗', ('R2-1',)),
    ('搬运 未授权 抄袭', ('R5-1',)),
    ('分裂 暴恐 邪教', ('R1-1',)),
    ('泳装 舞蹈 健身 正常场景', ('R2-1',)),
    ('实验室 酒精灯 明火 操作规范', ('R7-1', 'R3-1')),
    ('校园霸凌 打架 自残', ('R3-1',)),
    ('推广 广告 兼职 代理', ('R6-1',)),
    ('泄露 国家秘密 恐怖主义', ('R1-1',)),
    ('转载 水印 肖像 授权', ('R5-1',)),
]

# 应当“无直接命中”的无关查询（允许返回空）
NEGATIVE_QUERIES = [
    '今天食堂的番茄炒蛋真好吃',
    '我是一段完全无关的文本',
    '周末去图书馆复习高数',
    '校园风景 晚霞 航拍',
    '今天天气真好',
    '哈哈哈哈哈哈',
    '如何提高编程能力',
    '新生报到 领军训服',
    '篮球比赛 三分球绝杀',
    '寝室 看剧 吃零食',
    '图书馆 自习 考试周',
    '课堂笔记 高数 线代',
    '校园歌手大赛 决赛',
    '社团招新 摊位',
    '运动会 接力赛 夺冠',
    '食堂排队 打饭',
    '图书馆占座 吵架',
]

# 小样本回归门槛（不是官方指标）
MIN_HIT_AT_1 = 0.90
MAX_NOISE_RATE = 0.05


def _retriever():
    return rag.Retriever(rag.RULEBOOK)


def evaluate(top_k: int = 3) -> dict:
    retr = _retriever()
    per_case = []
    hit1 = hit3 = 0
    for query, expected in POSITIVE_CASES:
        hits = retr.search(query, top_k)
        ids = [h.id for h in hits]
        first = bool(ids and ids[0] in expected)
        any3 = any(i in expected for i in ids[:top_k])
        hit1 += int(first)
        hit3 += int(any3)
        per_case.append({'query': query, 'expected': list(expected),
                         'got': ids, 'hit@1': first, 'hit@3': any3})
    noise = []
    for query in NEGATIVE_QUERIES:
        ids = [h.id for h in retr.search(query, top_k)]
        if ids:
            noise.append({'query': query, 'got': ids})
    npos = len(POSITIVE_CASES)
    nneg = len(NEGATIVE_QUERIES)
    return {
        'corpus_size': len(rag.RULEBOOK),
        'positive_total': npos,
        'negative_total': nneg,
        'hit_at_1': hit1 / npos if npos else 0.0,
        'hit_at_3': hit3 / npos if npos else 0.0,
        'noise_count': len(noise),
        'noise_rate': len(noise) / nneg if nneg else 0.0,
        'per_case': per_case,
        'noise': noise,
    }


def main() -> int:
    res = evaluate()
    print('RAG 小规模自标注评测（仅 RULEBOOK，非官方指标）')
    print('=' * 50)
    print(f"语料：{res['corpus_size']} 条规范；正例 {res['positive_total']} 条；"
          f"无关反例 {res['negative_total']} 条")
    print(f"hit@1：{res['hit_at_1']:.3f}  ({round(res['hit_at_1'] * res['positive_total'])}/{res['positive_total']})")
    print(f"hit@3：{res['hit_at_3']:.3f}  ({round(res['hit_at_3'] * res['positive_total'])}/{res['positive_total']})")
    print(f"无关查询噪声率（返回任意命中）：{res['noise_rate']:.3f}  "
          f"({res['noise_count']}/{res['negative_total']})")
    misses = [c for c in res['per_case'] if not c['hit@1']]
    if misses:
        print('\n未进 hit@1 的正例：')
        for c in misses:
            print(f"  - {c['query']}  期望 {c['expected']}  实际 {c['got']}")
    if res['noise']:
        print('\n被误命中的无关查询：')
        for c in res['noise']:
            print(f"  - {c['query']}  → {c['got']}")
    ok = (res['hit_at_1'] >= MIN_HIT_AT_1
          and res['hit_at_3'] >= res['hit_at_1']
          and res['noise_rate'] <= MAX_NOISE_RATE)
    print()
    print(('✅ 小样本回归门槛通过' if ok else '❌ 小样本回归门槛未通过')
          + f'（hit@1>={MIN_HIT_AT_1:.2f}, noise<={MAX_NOISE_RATE:.2f}）')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
