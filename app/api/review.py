"""人工审核台：待审队列 / 通过 / 拒绝 / 申诉处理。"""
import json
import logging
import os
import shutil
import uuid

from flask import Blueprint, session

from ..config import Config
from ..db import use_cursor
from ..security import auditor_required, body, fail, ok
from ..ai import rag

logger = logging.getLogger(__name__)
bp = Blueprint('review', __name__)


@bp.get('/review/queue')
@auditor_required
def queue():
    """待审队列：优先展示 AI 已经跑过、结论为 manual 的（人机协作的落点）。"""
    from ..audit_report import latest_audit

    with use_cursor() as (_c, cur):
        cur.execute("""
            SELECT n.id, n.user_id, n.zuopin_url, n.tags, n.status, n.reason,
                   n.created_at, u.name AS uploader,
                   (SELECT MAX(v.id) FROM video_records v
                     WHERE v.user_id = n.user_id AND v.zuopin_url = n.zuopin_url) AS video_id
            FROM NOAI_shenhe n LEFT JOIN users u ON n.user_id = u.id
            WHERE n.status = 'pending'
              AND NOT EXISTS (
                SELECT 1 FROM video_records v
                WHERE v.user_id = n.user_id AND v.zuopin_url = n.zuopin_url
                  AND v.audit_result IN ('visible', 'rejected', 'hidden')
              )
            ORDER BY n.created_at ASC LIMIT 30
        """)
        rows = cur.fetchall() or []
        items = []
        for r in rows:
            items.append({
                'id': r['id'], 'video_id': r.get('video_id'),
                'uploader': r.get('uploader') or '同学',
                'url': r.get('zuopin_url') or '', 'tags': r.get('tags') or '',
                'status': r['status'], 'reason': r.get('reason') or '',
                'created_at': str(r.get('created_at') or ''),
                'audit': latest_audit(cur, r.get('video_id')),
            })

        cur.execute("""
            SELECT id, filename, verdict, score, confidence, created_at
            FROM audit_runs ORDER BY id DESC LIMIT 30
        """)
        runs = cur.fetchall() or []

    return ok(items=items, ai_runs=[{
        'id': x['id'], 'filename': x.get('filename'), 'verdict': x.get('verdict'),
        'score': x.get('score'), 'confidence': x.get('confidence'),
        'created_at': str(x.get('created_at') or ''),
    } for x in runs])


@bp.post('/review/<int:pending_id>/approve')
@auditor_required
def approve(pending_id: int):
    """过审：保留原投稿 URL 与文件，只切换状态并移出人工队列。"""
    with use_cursor(commit=True) as (_c, cur):
        cur.execute('SELECT * FROM NOAI_shenhe WHERE id = %s', (pending_id,))
        row = cur.fetchone()
        if not row:
            return fail('待审记录不存在', 404)
        if row.get('status') != 'pending':
            return fail('该投稿不在待审核状态', 409)

        uid = row['user_id']
        url = row.get('zuopin_url') or ''
        cur.execute(
            'SELECT id FROM video_records WHERE user_id = %s AND zuopin_url = %s '
            'ORDER BY id DESC LIMIT 1', (uid, url))
        video = cur.fetchone()
        filename = os.path.basename(url)
        if video:
            # 新上传流程的文件就在 uploads/，URL 原本可用；只改状态，绝不重写 URL
            cur.execute("UPDATE video_records SET audit_result = 'visible' WHERE id = %s",
                        (video['id'],))
        else:
            # 兼容旧版：旧数据才需要把 NOAIuploads 的暂存文件搬进正式目录
            src = os.path.join(Config.NOAI_DIR, filename)
            if not os.path.isfile(src):
                return fail('待审视频文件不存在，无法通过', 409)
            stem, ext = os.path.splitext(filename)
            folder = os.path.join(Config.UPLOAD_DIR, f'{stem}_{uuid.uuid4().hex[:6]}{ext}')
            os.makedirs(folder, exist_ok=True)
            dst = os.path.join(folder, filename)
            shutil.move(src, dst)
            new_url = f'/uploads/{os.path.basename(folder)}/{filename}'
            cur.execute('SELECT username FROM users WHERE id = %s', (uid,))
            user = cur.fetchone() or {}
            cur.execute("""
                INSERT INTO video_records
                  (user_id, username, zuopin_name, saved_name, zuopin_path,
                   zuopin_url, file_size, upload_time, tags, audit_result)
                VALUES (%s,%s,%s,%s,%s,%s,%s,NOW(),%s,'visible')
            """, (uid, user.get('username'), filename, filename, dst,
                  new_url, os.path.getsize(dst), row.get('tags') or ''))
        cur.execute('DELETE FROM NOAI_shenhe WHERE id = %s', (pending_id,))

    # 判例回流：人工通过即一条“合规判例”
    rag.save_case(title=f'人工通过：{filename}', content=f'标签：{row.get("tags") or "无"}',
                  labels=row.get('tags') or '人工通过', verdict='pass')
    return ok(message='已通过并发布')


@bp.post('/review/<int:pending_id>/reject')
@auditor_required
def reject(pending_id: int):
    data = body()
    reason = (data.get('reason') or '内容不符合社区规范').strip()[:200]
    with use_cursor(commit=True) as (_c, cur):
        cur.execute('SELECT * FROM NOAI_shenhe WHERE id = %s', (pending_id,))
        row = cur.fetchone()
        if not row:
            return fail('待审记录不存在', 404)
        if row.get('status') != 'pending':
            return fail('该投稿不在待审核状态', 409)
        cur.execute("UPDATE NOAI_shenhe SET status = 'rejected', reason = %s WHERE id = %s",
                    (reason, pending_id))
        cur.execute(
            'SELECT id FROM video_records WHERE user_id = %s AND zuopin_url = %s '
            'ORDER BY id DESC LIMIT 1', (row.get('user_id'), row.get('zuopin_url') or ''))
        video = cur.fetchone()
        if video:
            cur.execute("UPDATE video_records SET audit_result = 'rejected', violations = %s "
                        'WHERE id = %s', (reason[:500], video['id']))
    rag.save_case(title=f'人工拒绝：{os.path.basename(row.get("zuopin_url") or "")}',
                  content=reason, labels='人工拒绝', verdict='reject')
    return ok(message='已拒绝', reason=reason)


@bp.get('/review/appeals')
@auditor_required
def appeals():
    """审核员查看学生提交的申诉：待处理在前，含作品与错误信息。"""
    with use_cursor() as (_c, cur):
        cur.execute("""
            SELECT a.id, a.video_id, a.user_id, a.reason AS appeal_reason, a.status,
                   a.decision_note, a.created_at, a.decided_at,
                   v.zuopin_name AS title, v.zuopin_url AS url, v.violations,
                   u.name AS uploader
            FROM appeals a
            JOIN video_records v ON a.video_id = v.id
            LEFT JOIN users u ON a.user_id = u.id
            ORDER BY FIELD(a.status, 'pending', 'accepted', 'rejected'), a.created_at DESC
            LIMIT 50
        """)
        rows = cur.fetchall() or []
    return ok(items=[{
        'id': r['id'], 'video_id': r.get('video_id'),
        'title': r.get('title') or '未命名作品', 'url': r.get('url') or '',
        'uploader': r.get('uploader') or '同学',
        'appeal_reason': r.get('appeal_reason') or '',
        'status': r.get('status') or 'pending',
        'decision_note': r.get('decision_note') or '',
        'violation_reason': r.get('violations') or '',
        'created_at': str(r.get('created_at') or ''),
        'decided_at': str(r.get('decided_at') or '') if r.get('decided_at') else '',
    } for r in rows])


def _decide_appeal(appeal_id: int, accept: bool):
    """审核员处理申诉：通过则改判为可见并沉淀为正向判例。"""
    data = body()
    note = (data.get('note') or '').strip()[:500]
    with use_cursor(commit=True) as (_c, cur):
        cur.execute('SELECT * FROM appeals WHERE id = %s', (appeal_id,))
        row = cur.fetchone()
        if not row:
            return fail('申诉不存在', 404)
        if row.get('status') != 'pending':
            return fail('该申诉已处理', 409)
        status = 'accepted' if accept else 'rejected'
        cur.execute(
            'UPDATE appeals SET status = %s, decision_note = %s, decided_at = NOW() '
            'WHERE id = %s', (status, note, appeal_id))
        if accept:
            cur.execute("UPDATE video_records SET audit_result = 'visible' WHERE id = %s",
                        (row['video_id'],))
            cur.execute('DELETE FROM NOAI_shenhe WHERE user_id = %s AND zuopin_url = '
                        '(SELECT zuopin_url FROM video_records WHERE id = %s)',
                        (row['user_id'], row['video_id']))
        else:
            cur.execute("UPDATE video_records SET audit_result = 'rejected' WHERE id = %s",
                        (row['video_id'],))

    if accept:
        rag.save_case(title=f'申诉改判通过：{row["video_id"]}',
                      content=f'学生申诉：{row.get("reason") or ""}；审核员说明：{note or "复核通过"}',
                      labels='人工复核,申诉通过', verdict='pass')
    return ok(message='申诉已通过，作品已恢复展示' if accept else '申诉已驳回，维持原结论')


@bp.post('/review/appeals/<int:appeal_id>/accept')
@auditor_required
def accept_appeal(appeal_id: int):
    return _decide_appeal(appeal_id, True)


@bp.post('/review/appeals/<int:appeal_id>/reject')
@auditor_required
def reject_appeal(appeal_id: int):
    return _decide_appeal(appeal_id, False)


@bp.get('/review/cases')
@auditor_required
def cases():
    """判例库：查看 RAG 语料（技术文档里“越用越准”的证据）。"""
    with use_cursor() as (_c, cur):
        cur.execute("""
            SELECT id, title, content, labels, verdict, source, created_at
            FROM audit_cases ORDER BY id DESC LIMIT 50
        """)
        rows = cur.fetchall() or []
    return ok(items=[{
        'id': r['id'], 'title': r.get('title'), 'content': r.get('content'),
        'labels': r.get('labels'), 'verdict': r.get('verdict'),
        'source': r.get('source'), 'created_at': str(r.get('created_at') or ''),
    } for r in rows], rules=len(rag.RULEBOOK))


@bp.post('/review/cases')
@auditor_required
def add_case():
    data = body()
    title = (data.get('title') or '').strip()
    if not title:
        return fail('判例标题不能为空')
    rag.save_case(title=title, content=(data.get('content') or '')[:2000],
                  labels=(data.get('labels') or '')[:255],
                  verdict=(data.get('verdict') or 'pass'))
    return ok(message='判例已入库，下次检索将命中')
