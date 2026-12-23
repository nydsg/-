"""审核证据的读写与兼容：把一次审核的完整结果存进 audit_runs.evidence JSON。"""
import json


def build_audit_payload(result_holder: dict) -> dict:
    """从 Agent 的 result 事件构造可回放的证据对象（整片 + 切片）。"""
    evidence = result_holder.get('evidence')
    segments = result_holder.get('segments') or []
    if evidence is None and segments:
        evidence = []
        for s in segments[:10]:
            detail = str(s.get('verdict') or '')
            if s.get('scene'):
                detail += f"｜{s['scene']}"
            if s.get('risks'):
                detail += '｜' + '、'.join(str(r.get('type') or '') for r in s['risks'])
            evidence.append({
                'type': 'segment',
                'ref': f"{s.get('start')}–{s.get('end')}s",
                'detail': detail,
            })
    return {
        'evidence': evidence if isinstance(evidence, list) else [],
        'segments': segments if isinstance(segments, list) else [],
        'steps': result_holder.get('steps') if isinstance(result_holder.get('steps'), list) else [],
        'reasons': result_holder.get('reasons') if isinstance(result_holder.get('reasons'), list) else [],
        'categories': result_holder.get('categories') if isinstance(result_holder.get('categories'), list) else [],
        'suggestions': result_holder.get('suggestions') if isinstance(result_holder.get('suggestions'), list) else [],
        'evidence_strength': result_holder.get('evidence_strength'),
        'narrative': result_holder.get('narrative') or '',
    }


def parse_audit_payload(raw) -> dict:
    """兼容新对象与第一版列表形态的 evidence JSON。"""
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            data = None
    if isinstance(data, list):
        return {'evidence': data, 'reasons': [], 'categories': [],
                'suggestions': [], 'segments': [], 'steps': [],
                'evidence_strength': None, 'narrative': ''}
    if not isinstance(data, dict):
        data = {}

    def _list(key):
        value = data.get(key)
        return value if isinstance(value, list) else []

    return {
        'evidence': _list('evidence'),
        'segments': _list('segments'),
        'steps': _list('steps'),
        'reasons': _list('reasons'),
        'categories': _list('categories'),
        'suggestions': _list('suggestions'),
        'evidence_strength': data.get('evidence_strength'),
        'narrative': data.get('narrative') if isinstance(data.get('narrative'), str) else '',
    }


def latest_audit(cur, video_id) -> dict | None:
    """读取某作品最新一次审核报告；没有记录返回 None。"""
    if not video_id:
        return None
    cur.execute("""
        SELECT id, video_id, filename, verdict, score, confidence, evidence,
               model, latency_ms, created_at
        FROM audit_runs WHERE video_id = %s ORDER BY id DESC LIMIT 1
    """, (video_id,))
    row = cur.fetchone()
    if not row:
        return None
    payload = parse_audit_payload(row.get('evidence'))
    return {
        'id': row.get('id'),
        'video_id': row.get('video_id'),
        'filename': row.get('filename') or '',
        'verdict': row.get('verdict') or 'manual',
        'score': row.get('score'),
        'confidence': row.get('confidence'),
        'model': row.get('model') or '',
        'latency_ms': row.get('latency_ms'),
        'created_at': str(row.get('created_at') or ''),
        **payload,
    }
