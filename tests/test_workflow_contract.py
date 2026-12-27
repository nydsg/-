"""第二轮工作流契约：路由、安全头、同源校验、限流、证据序列化（无需 MySQL / AI Key）。"""
import os
import sys
from datetime import datetime, timedelta

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app.db as app_db  # noqa: E402


class FakeCursor:
    def __init__(self):
        self._rows = []
        self.lastrowid = 1
        self.rowcount = 0

    def execute(self, sql, params=None):
        self._rows = []
        return 0

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class FakeConn:
    def cursor(self, *a, **k):
        return FakeCursor()

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


app_db._connect = lambda dict_cursor=False: FakeConn()
app_db.ping = lambda: True

from app import create_app  # noqa: E402
from app.audit_report import build_audit_payload, parse_audit_payload  # noqa: E402
from app.api.auth import _days_since_created  # noqa: E402
from app.security import rate_limit  # noqa: E402
from flask import Flask, jsonify  # noqa: E402

app = create_app()
app.config.update(TESTING=True)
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


print('== 1. 新路由均已注册 ==')
rules = set(str(r) for r in app.url_map.iter_rules())
expected = [
    '/api/auth/auditor/me', '/api/auth/auditor/apply',
    '/api/auth/auditor/applications',
    '/api/auth/auditor/applications/<int:user_id>/approve',
    '/api/auth/auditor/applications/<int:user_id>/reject',
    '/api/videos/<int:video_id>/audit', '/api/videos/<int:video_id>/appeal',
    '/api/review/appeals', '/api/review/appeals/<int:appeal_id>/accept',
    '/api/review/appeals/<int:appeal_id>/reject',
]
for p in expected:
    check("route " + p, p in rules, str(sorted(r for r in rules if "appeal" in r or "auditor" in r))[:200])

print('== 2. 安全响应头 / CSP / 同源校验 ==')
c = app.test_client()
r = c.get('/')
check('X-Content-Type-Options nosniff', r.headers.get('X-Content-Type-Options') == 'nosniff', str(r.headers.get('X-Content-Type-Options')))
check('X-Frame-Options SAMEORIGIN', r.headers.get('X-Frame-Options') == 'SAMEORIGIN', str(r.headers.get('X-Frame-Options')))
check('CSP 存在且 default-src self', 'default-src' in (r.headers.get('Content-Security-Policy') or ''), str(r.headers.get('Content-Security-Policy')))
r = c.post('/api/ai/tags', json={'title': 'x'}, headers={'Origin': 'http://evil.example'})
check('跨站 Origin 被 403', r.status_code == 403, str(r.status_code))
r = c.post('/api/ai/tags', json={'title': 'x'}, headers={'Origin': 'http://localhost'})
check('同源 Origin 不被同源闸拦截（进入登录校验）', r.status_code == 401, str(r.status_code))
r = c.post('/api/ai/tags', json={'title': 'x'})
check('无 Origin 的本地调用可用（登录校验 401）', r.status_code == 401, str(r.status_code))

print('== 3. 付费 AI 端点登录要求 ==')
for path, payload in (('/api/ai/chat', {'message': 'hi'}), ('/api/ai/tags', {'title': 'x'}), ('/api/ai/copilot/stream', {}), ('/api/ai/audit/stream', {})):
    r = c.post(path, json=payload)
    check("未知用户不可匿名调用 " + path, r.status_code == 401, str(r.status_code))

print('== 4. 限流 helper ==')
mini = Flask(__name__)
mini.secret_key = "test"


@mini.get('/hit')
@rate_limit(2, 60, 'tiny')
def hit():
    return jsonify(ok=True)


mc = mini.test_client()
codes = [mc.get('/hit').status_code for _ in range(3)]
check('限流：前两次 200，第三次 429', codes == [200, 200, 429], str(codes))

print('== 5. 证据对象序列化/兼容 ==')
payload = build_audit_payload({
    'evidence': [{'type': 'rule', 'ref': 'R2-1', 'detail': 'x'}],
    'segments': [{'start': 0, 'end': 4, 'verdict': 'pass', 'scene': '图书馆',
                  'risks': [{'type': '广告营销'}]}],
    'reasons': ['ok'], 'categories': [], 'suggestions': [],
    'evidence_strength': 1, 'narrative': 'n', 'steps': [{'id': 'meta'}],
})
check('对象含 evidence/segments/reasons/steps', all(k in payload for k in ('evidence', 'segments', 'reasons', 'steps')))
roundtrip = parse_audit_payload(payload)
check('新格式 round-trip 保留 segments 与 evidence', roundtrip['segments'] == payload['segments'] and roundtrip['evidence'] == payload['evidence'])
legacy = parse_audit_payload('[{"type": "segment", "ref": "0-4s", "detail": "pass"}]')
check('旧列表形态兼容', legacy['evidence'][0]['ref'] == '0-4s' and legacy['segments'] == [])
check('None 兼容为空对象', parse_audit_payload(None)['evidence'] == [])

print('== 6. 审核员申请天数计算 ==')
check('40 天前注册 → 40 天', _days_since_created(datetime.now() - timedelta(days=40)) >= 40)
check('None → 0 天', _days_since_created(None) == 0)

print()
print(f"结果：{PASS} 通过 / {FAIL} 失败")
sys.exit(0 if FAIL == 0 else 1)
