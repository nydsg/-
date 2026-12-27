"""认证：注册 / 登录 / 登出 / 当前用户 / 审核员申请。"""
import logging
from datetime import datetime

from flask import Blueprint, session
from werkzeug.security import check_password_hash, generate_password_hash

from ..config import Config
from ..db import use_cursor, DatabaseUnavailable
from ..security import (auditor_required, body, fail, is_auditor, is_authenticated,
                        login_required, ok, rate_limit)

logger = logging.getLogger(__name__)
bp = Blueprint('auth', __name__)


def _public_user(row: dict) -> dict:
    return {
        'id': row['id'],
        'username': row['username'],
        'name': row.get('name') or row['username'],
        'school': row.get('school') or '未公开',
        'signature': row.get('signature') or '',
        'avatar': row.get('touxiang_url') or '',
        'bg': row.get('bg_url') or '',
        'is_auditor': False,
    }


@bp.post('/register')
@rate_limit(10, 3600, 'register')
def register():
    data = body()
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    confirm = data.get('confirm') or data.get('password1') or ''
    email = (data.get('email') or '').strip()

    if not username or not password or not email:
        return fail('用户名、密码、邮箱都不能为空')
    if len(username) < 2 or len(username) > 40:
        return fail('用户名长度需在 2~40 之间')
    if len(password) < 6:
        return fail('密码至少 6 位')
    if password != confirm:
        return fail('两次输入的密码不一致')

    with use_cursor(commit=True) as (_c, cur):
        cur.execute('SELECT id FROM users WHERE username = %s OR email = %s',
                    (username, email))
        if cur.fetchone():
            return fail('用户名或邮箱已被注册', 409)
        cur.execute(
            'INSERT INTO users (username, password, email, name) VALUES (%s,%s,%s,%s)',
            (username, generate_password_hash(password), email, username))
        uid = cur.lastrowid
    logger.info('新用户注册: %s (id=%s)', username, uid)
    return ok(id=uid, message='注册成功，请登录')


@bp.post('/login')
@rate_limit(20, 300, 'login')
def login():
    data = body()
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    if not username or not password:
        return fail('请输入用户名与密码')

    with use_cursor() as (_c, cur):
        cur.execute('SELECT * FROM users WHERE username = %s', (username,))
        user = cur.fetchone()
    if not user or not check_password_hash(user['password'], password):
        return fail('用户名或密码错误', 401)

    session.clear()                      # 防会话固定
    session.permanent = True
    session['user_id'] = user['id']
    session['username'] = user['username']
    session['name'] = user.get('name') or user['username']

    payload = _public_user(user)
    payload['is_auditor'] = is_auditor(user['id'])
    return ok(user=payload)


@bp.post('/logout')
def logout():
    session.clear()
    return ok(message='已退出登录')


@bp.get('/me')
def me():
    if not is_authenticated():
        return ok(user=None, authenticated=False)
    uid = session['user_id']
    with use_cursor() as (_c, cur):
        cur.execute('SELECT * FROM users WHERE id = %s', (uid,))
        user = cur.fetchone()
        if not user:
            session.clear()
            return ok(user=None, authenticated=False)
        cur.execute("""
            SELECT COUNT(*) AS c FROM dianzan d
            JOIN video_records v ON d.video_id = v.id
            WHERE v.user_id = %s
        """, (uid,))
        likes = (cur.fetchone() or {}).get('c', 0)
        cur.execute('SELECT COUNT(*) AS c FROM video_records WHERE user_id = %s', (uid,))
        works = (cur.fetchone() or {}).get('c', 0)
        cur.execute('SELECT COUNT(*) AS c FROM follows WHERE followed_id = %s', (uid,))
        fans = (cur.fetchone() or {}).get('c', 0)

    payload = _public_user(user)
    payload.update(is_auditor=is_auditor(uid), total_likes=likes,
                   works=works, fans=fans)
    return ok(user=payload, authenticated=True)

def _days_since_created(created_at) -> int:
    if not created_at:
        return 0
    if isinstance(created_at, str):
        try:
            created_at = datetime.fromisoformat(created_at)
        except ValueError:
            return 0
    return max(0, (datetime.now() - created_at).days)


def _application_dict(row) -> dict | None:
    if not row:
        return None
    return {
        'status': row.get('status') or 'pending',
        'created_at': str(row.get('created_at') or ''),
        'decided_at': str(row.get('decided_at') or '') if row.get('decided_at') else '',
    }


@bp.get('/auditor/me')
@login_required
def auditor_me():
    """当前用户的审核员资格与申请状态（供个人主页/审核台 UI 使用）。"""
    uid = session['user_id']
    with use_cursor() as (_c, cur):
        cur.execute('SELECT created_at FROM users WHERE id = %s', (uid,))
        user = cur.fetchone()
        cur.execute(
            'SELECT status, created_at, decided_at FROM auditor_apply WHERE user_id = %s',
            (uid,))
        approw = cur.fetchone()
    days = _days_since_created(user.get('created_at') if user else None)
    min_days = Config.AUDITOR_APPLY_MIN_DAYS
    is_aud = is_auditor(uid)
    return ok(
        is_auditor=is_aud,
        eligible=bool((not is_aud) and days >= min_days),
        days_registered=days,
        min_days=min_days,
        self_auditor_enabled=bool(Config.ALLOW_SELF_AUDITOR),
        application=_application_dict(approw),
    )


@bp.post('/auditor/apply')
@login_required
@rate_limit(5, 3600, 'auditor-apply')
def apply_auditor():
    """注册满 N 天可申请，由现有审核员在审核台审批；可配置本地自助开通。"""
    uid = session['user_id']
    if is_auditor(uid):
        return ok(message='你已经是审核员了', is_auditor=True)

    min_days = Config.AUDITOR_APPLY_MIN_DAYS
    with use_cursor(commit=True) as (_c, cur):
        cur.execute('SELECT created_at FROM users WHERE id = %s', (uid,))
        row = cur.fetchone()
        if not row:
            return fail('用户不存在', 404)
        days = _days_since_created(row.get('created_at'))
        if days < min_days:
            return fail(f'注册未满 {min_days} 天（已 {days} 天，还需 {min_days - days} 天）', 403)
        if Config.ALLOW_SELF_AUDITOR:
            cur.execute('INSERT IGNORE INTO auditor (user_id) VALUES (%s)', (uid,))
            cur.execute(
                "INSERT INTO auditor_apply (user_id, status) VALUES (%s, 'approved') "
                "ON DUPLICATE KEY UPDATE status = 'approved'", (uid,))
            return ok(days=days, is_auditor=True,
                      message='已按本地演示开关直接开通审核员')
        cur.execute("""
            INSERT INTO auditor_apply (user_id, status) VALUES (%s, 'pending')
            ON DUPLICATE KEY UPDATE status = IF(status = 'rejected', 'pending', status)
        """, (uid,))
    return ok(days=days, is_auditor=False, message='申请已提交，等待审核员审批')


@bp.get('/auditor/applications')
@auditor_required
def applications():
    """审核员查看待审批的审核员申请（不再匿名、不再硬编码空数组）。"""
    with use_cursor() as (_c, cur):
        cur.execute("""
            SELECT a.user_id, a.status, a.created_at, a.decided_at,
                   u.username, u.name, u.school, u.created_at AS user_created_at
            FROM auditor_apply a JOIN users u ON a.user_id = u.id
            WHERE a.status = 'pending'
              AND NOT EXISTS (SELECT 1 FROM auditor au WHERE au.user_id = a.user_id)
            ORDER BY a.created_at ASC LIMIT 50
        """)
        rows = cur.fetchall() or []
    return ok(items=[{
        'user_id': r['user_id'],
        'username': r.get('username') or '',
        'name': r.get('name') or r.get('username') or '同学',
        'school': r.get('school') or '未公开',
        'status': r.get('status') or 'pending',
        'created_at': str(r.get('created_at') or ''),
        'days_registered': _days_since_created(r.get('user_created_at')),
    } for r in rows])


@bp.post('/auditor/applications/<int:user_id>/approve')
@auditor_required
def approve_application(user_id: int):
    with use_cursor(commit=True) as (_c, cur):
        cur.execute('SELECT status FROM auditor_apply WHERE user_id = %s', (user_id,))
        row = cur.fetchone()
        if not row:
            return fail('申请不存在', 404)
        cur.execute('INSERT IGNORE INTO auditor (user_id) VALUES (%s)', (user_id,))
        cur.execute("UPDATE auditor_apply SET status = 'approved', decided_at = NOW() "
                    'WHERE user_id = %s', (user_id,))
    return ok(message='已通过审核员申请')


@bp.post('/auditor/applications/<int:user_id>/reject')
@auditor_required
def reject_application(user_id: int):
    with use_cursor(commit=True) as (_c, cur):
        cur.execute('SELECT status FROM auditor_apply WHERE user_id = %s', (user_id,))
        row = cur.fetchone()
        if not row:
            return fail('申请不存在', 404)
        cur.execute("UPDATE auditor_apply SET status = 'rejected', decided_at = NOW() "
                    'WHERE user_id = %s', (user_id,))
    return ok(message='已拒绝审核员申请')
