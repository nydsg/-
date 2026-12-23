"""审核状态机回归：公开可见性、作者状态切换、人工通过/拒绝写回（DB 打桩，无需 MySQL）。"""
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app.db as app_db  # noqa: E402

QUERIES = []
HANDLER = lambda sql, params: []


def handler(sql, params):
    return HANDLER(sql, params)


class FakeCursor:
    def __init__(self, dict_mode):
        self._rows = []
        self.lastrowid = 1
        self.rowcount = 1
        self._dict = dict_mode

    def execute(self, sql, params=None):
        QUERIES.append((" ".join(sql.split()), params))
        self._rows = handler(sql, params) or []
        self.rowcount = len(self._rows)
        return self.rowcount

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class FakeConn:
    def cursor(self, *a, **k):
        return FakeCursor(False)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


app_db._connect = lambda dict_cursor=False: FakeConn()
app_db.ping = lambda: True
from app import create_app  # noqa: E402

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


ROW = {
    'id': 7, 'user_id': 5, 'zuopin_name': '待审作品', 'zuopin_desc': '',
    'zuopin_url': '/uploads/x/x.mp4', 'cover_path': '', 'file_size': 10,
    'upload_time': None, 'view_count': 0, 'tags': '', 'username': 'lin',
    'author_name': '林同学', 'author_avatar': '', 'audit_result': 'pending',
    'violations': '',
}


def reset(sql_queries=True):
    global QUERIES
    if sql_queries:
        QUERIES = []


print('== 1. 公开列表强制只查 visible ==')
reset()
HANDLER = lambda sql, params: []
c = app.test_client()
r = c.get('/api/videos?page=1&size=12')
check('/api/videos 200', r.status_code == 200, str(r.status_code))
check('列表 SQL 含 audit_result = visible', any("audit_result = 'visible'" in q for q, _ in QUERIES))

print('== 2. 未过审详情：匿名/非作者 404，作者本人可见 ==')


def detail_handler(sql, params):
    s = ' '.join(sql.split())
    if 'FROM video_records v LEFT JOIN users u ON v.user_id = u.id WHERE v.id = %s' in s:
        return [ROW]
    if 'SELECT COUNT(*) AS c FROM' in s:
        return [{'c': 0}]
    return []


HANDLER = detail_handler
c = app.test_client()
r = c.get('/api/videos/7')
check('匿名看 pending → 404', r.status_code == 404, str(r.status_code))
with c.session_transaction() as sess:
    sess['user_id'] = 5
r = c.get('/api/videos/7')
check('作者看自己的 pending → 200', r.status_code == 200 and (r.get_json().get('video') or {}).get('id') == 7, str(r.status_code))

print('== 3. 作者不能把 pending/rejected 改成 visible；只能下架/恢复 ==')


def status_client(current):
    global HANDLER
    def h(sql, params):
        if 'SELECT audit_result FROM video_records WHERE id = %s AND user_id = %s' in ' '.join(sql.split()):
            return [{'audit_result': current}]
        return []
    HANDLER = h
    cli = app.test_client()
    with cli.session_transaction() as sess:
        sess['user_id'] = 5
    return cli

reset()
cli = status_client("pending")
r = cli.post('/api/videos/7/status', json={'status': 'visible'})
check('pending → visible 被拒 409', r.status_code == 409, str(r.status_code))
check('未执行 UPDATE', not any(q.startswith('UPDATE video_records') for q, _ in QUERIES))

reset()
cli = status_client("visible")
r = cli.post('/api/videos/7/status', json={'status': 'hidden'})
check('作者 visible → hidden 允许', r.status_code == 200, str(r.status_code))
check('确实写入 hidden', any(q.startswith('UPDATE video_records SET audit_result') and p and p[0] == 'hidden' for q, p in QUERIES))

reset()
cli = status_client("hidden")
r = cli.post('/api/videos/7/status', json={'status': 'visible'})
check('作者 hidden → visible 恢复允许', r.status_code == 200, str(r.status_code))

reset()
cli = status_client("rejected")
r = cli.post('/api/videos/7/status', json={'status': 'visible'})
check('rejected → visible 被拒 409', r.status_code == 409, str(r.status_code))

print('== 4. 人工通过只改状态、不改 URL；拒绝同步 video_records ==')
NOAI = {
    'id': 10, 'user_id': 5, 'zuopin_url': '/uploads/x_abc/x.mp4', 'tags': '校园',
    'status': 'pending', 'reason': '等待审核', 'created_at': None,
}


def approve_handler(sql, params):
    s = ' '.join(sql.split())
    if 'FROM auditor WHERE user_id' in s:
        return [{'x': 1}]
    if 'FROM NOAI_shenhe WHERE id = %s' in s:
        return [NOAI]
    if 'SELECT id FROM video_records WHERE user_id = %s AND zuopin_url = %s' in s:
        return [{'id': 7}]
    return []


HANDLER = approve_handler
reset()
c = app.test_client()
with c.session_transaction() as sess:
    sess['user_id'] = 99
r = c.post('/api/review/10/approve')
check('审核员通过 200', r.status_code == 200, str(r.status_code))
updates = [q for q, _ in QUERIES if q.startswith('UPDATE video_records')]
check('通过写回 visible', any("SET audit_result = 'visible' WHERE id = %s" in q for q in updates), str(updates))
check('通过不重写 zuopin_url/zuopin_path', all('zuopin_url' not in q and 'zuopin_path' not in q for q in updates), str(updates))
check('通过后删除 NOAI 队列项', any(q.startswith('DELETE FROM NOAI_shenhe WHERE id = %s') for q, _ in QUERIES))


def reject_handler(sql, params):
    s = ' '.join(sql.split())
    if 'FROM auditor WHERE user_id' in s:
        return [{'x': 1}]
    if 'FROM NOAI_shenhe WHERE id = %s' in s:
        return [NOAI]
    if 'SELECT id FROM video_records WHERE user_id = %s AND zuopin_url = %s' in s:
        return [{'id': 7}]
    return []


HANDLER = reject_handler
reset()
r = c.post('/api/review/10/reject', json={'reason': '广告营销'})
check('审核员拒绝 200', r.status_code == 200, str(r.status_code))
check('拒绝同步 video_records.rejected', any("SET audit_result = 'rejected'" in q for q, _ in QUERIES if q.startswith('UPDATE video_records')))
check('拒绝状态写入 NOAI', any("SET status = 'rejected'" in q for q, _ in QUERIES if q.startswith('UPDATE NOAI_shenhe')))

print()
print(f"结果：{PASS} 通过 / {FAIL} 失败")
sys.exit(0 if FAIL == 0 else 1)
