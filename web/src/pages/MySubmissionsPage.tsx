import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, coverOf, formatViews } from '../lib/api'
import type { MyVideo } from '../lib/types'
import {
  Badge,
  EmptyState,
  ErrorState,
  SectionTitle,
  Skeleton,
  Spinner,
  coverFallback,
  errorMessage,
} from '../components/ui'

type Filter = 'all' | 'pending' | 'visible' | 'rejected' | 'hidden'

type Tone = 'success' | 'warn' | 'danger' | 'default' | 'brand'

const STATUS_META: Record<string, { label: string; tone: Tone }> = {
  visible: { label: '已发布', tone: 'success' },
  pending: { label: '待审核', tone: 'warn' },
  rejected: { label: '已拒绝', tone: 'danger' },
  hidden: { label: '已下架', tone: 'default' },
}

const APPEAL_META: Record<string, { label: string; tone: Tone }> = {
  pending: { label: '申诉审核中', tone: 'warn' },
  accepted: { label: '申诉通过', tone: 'success' },
  rejected: { label: '申诉未通过', tone: 'danger' },
}

const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'pending', label: '待审核' },
  { key: 'visible', label: '已发布' },
  { key: 'rejected', label: '已拒绝' },
  { key: 'hidden', label: '已下架' },
]

export function MySubmissionsPage() {
  const mine = useQuery({
    queryKey: ['my-videos'],
    queryFn: () => api.get<{ items: MyVideo[] }>('/videos/mine'),
    retry: 1,
  })
  const [filter, setFilter] = useState<Filter>('all')

  const items = mine.data?.items ?? []
  const counts: Record<Filter, number> = {
    all: items.length,
    pending: items.filter((v) => v.status === 'pending').length,
    visible: items.filter((v) => v.status === 'visible').length,
    rejected: items.filter((v) => v.status === 'rejected').length,
    hidden: items.filter((v) => v.status === 'hidden').length,
  }
  const shown = filter === 'all' ? items : items.filter((v) => v.status === filter)

  return (
    <div className="mx-auto max-w-4xl px-4 py-6">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <SectionTitle>我的投稿</SectionTitle>
          <p className="text-sm text-ink-soft">
            查看每件作品的审核状态；被拒绝时可提交申诉，处理结果会显示在这里。
          </p>
        </div>
        <Link to="/submit" className="btn-primary h-9 px-4 text-xs">
          + 新投稿
        </Link>
      </div>

      {mine.isLoading ? (
        <div className="space-y-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-32 w-full" />
          ))}
        </div>
      ) : mine.isError ? (
        <ErrorState
          title="我的投稿加载失败"
          message={errorMessage(mine.error)}
          onRetry={() => void mine.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title="还没有投稿"
          hint="上传你的校园作品，AI 审核与人工复核的结果都会显示在这里。"
          action={
            <Link to="/submit" className="btn-primary">
              去投稿
            </Link>
          }
        />
      ) : (
        <>
          <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="按状态筛选投稿">
            {FILTERS.map((f) => {
              const active = filter === f.key
              return (
                <button
                  key={f.key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setFilter(f.key)}
                  className={
                    'inline-flex items-center gap-1 rounded-pill px-3 py-1.5 text-xs transition-colors ' +
                    (active
                      ? 'bg-brand-700 font-medium text-white'
                      : 'bg-white text-ink-soft ring-1 ring-ink-line hover:bg-surface-subtle')
                  }
                >
                  {f.label}
                  <span className={active ? 'text-white' : 'text-ink-mute'}>{counts[f.key]}</span>
                </button>
              )
            })}
          </div>

          {shown.length ? (
            <div className="space-y-3">
              {shown.map((v) => (
                <SubmissionCard key={v.id} video={v} />
              ))}
            </div>
          ) : (
            <EmptyState
              title="该状态下暂无投稿"
              hint="切换筛选条件查看其他作品。"
              action={
                <button type="button" className="btn-ghost h-9 text-xs" onClick={() => setFilter('all')}>
                  查看全部
                </button>
              }
            />
          )}
        </>
      )}
    </div>
  )
}

function SubmissionCard({ video }: { video: MyVideo }) {
  const qc = useQueryClient()
  const [reason, setReason] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const status = STATUS_META[video.status] ?? { label: video.status || '未知状态', tone: 'default' as Tone }
  const appeal = video.appeal ?? null
  const appealMeta = appeal ? APPEAL_META[appeal.status] ?? { label: appeal.status, tone: 'default' as Tone } : null
  // 被拒绝且没有进行中的申诉时可申诉；上次申诉被驳回后允许补充理由再申诉
  const canAppeal =
    video.status === 'rejected' && (!appeal || appeal.status === 'rejected')

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    const text = reason.trim()
    if (text.length < 5) {
      setError('申诉理由至少 5 个字，请说明为什么不应被判违规')
      return
    }
    setSubmitting(true)
    setError('')
    setNotice('')
    try {
      const res = await api.post<{ message?: string }>(`/videos/${video.id}/appeal`, { reason: text })
      setReason('')
      setNotice(res.message || '申诉已提交，等待审核员处理')
      await qc.invalidateQueries({ queryKey: ['my-videos'] })
    } catch (err) {
      setError(errorMessage(err, '提交申诉失败，请稍后重试'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <article className="card overflow-hidden">
      <div className="flex flex-col gap-4 p-4 sm:flex-row">
        <Link
          to={`/video/${video.id}`}
          className="relative block aspect-video w-full shrink-0 overflow-hidden rounded-lg bg-surface-subtle sm:w-44"
        >
          <img
            src={coverOf(video.cover)}
            alt={video.title}
            loading="lazy"
            onError={coverFallback}
            className="h-full w-full object-cover"
          />
        </Link>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={status.tone}>{status.label}</Badge>
            {appealMeta && <Badge tone={appealMeta.tone}>{appealMeta.label}</Badge>}
            <span className="text-[11px] text-ink-mute">
              {video.created_at ? String(video.created_at).slice(0, 16) : ''}
            </span>
          </div>
          <Link
            to={`/video/${video.id}`}
            className="mt-1.5 block break-words text-sm font-semibold text-ink hover:text-brand-700"
          >
            {video.title}
          </Link>
          <p className="mt-1 text-xs text-ink-mute">
            {formatViews(video.views)} 次播放
            {video.tags?.length ? ` · ${video.tags.map((t) => `#${t}`).join(' ')}` : ''}
          </p>

          {video.status === 'rejected' && video.violations && (
            <div className="mt-2 rounded-lg border border-rose-100 bg-rose-50/70 px-3 py-2 text-xs leading-relaxed text-rose-700">
              <span className="font-medium">违规 / 拒绝原因：</span>
              {video.violations}
            </div>
          )}
          {video.status === 'pending' && (
            <p className="mt-2 text-xs leading-relaxed text-ink-mute">
              AI 审核中或等待人工复核；结果出来后这里会自动更新。
            </p>
          )}

          {appeal && (
            <div className="mt-3 rounded-lg border border-ink-line/70 bg-surface-page/60 px-3 py-2.5 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-ink">我的申诉</span>
                <Badge tone={appealMeta?.tone ?? 'default'}>{appealMeta?.label ?? appeal.status}</Badge>
                {appeal.created_at && (
                  <span className="text-[11px] text-ink-mute">
                    提交于 {String(appeal.created_at).slice(0, 16)}
                  </span>
                )}
              </div>
              <p className="mt-1 whitespace-pre-wrap break-words leading-relaxed text-ink-soft">
                申诉理由：{appeal.reason}
              </p>
              {appeal.decision_note && (
                <p className="mt-1 whitespace-pre-wrap break-words leading-relaxed text-ink-soft">
                  审核员说明：{appeal.decision_note}
                </p>
              )}
              {appeal.decided_at && (
                <p className="mt-1 text-[11px] text-ink-mute">
                  处理时间：{String(appeal.decided_at).slice(0, 16)}
                </p>
              )}
              {appeal.status === 'pending' && (
                <p className="mt-1 text-ink-mute">审核员会尽快处理，请耐心等待。</p>
              )}
              {appeal.status === 'accepted' && (
                <p className="mt-1 text-emerald-700">申诉已通过，作品将恢复展示。</p>
              )}
            </div>
          )}

          {notice && (
            <p role="status" className="mt-2 text-xs text-emerald-700">
              {notice}
            </p>
          )}

          {canAppeal && (
            <form className="mt-3 rounded-lg border border-dashed border-ink-line bg-surface-page/50 p-3" onSubmit={submit}>
              <label
                htmlFor={`appeal-${video.id}`}
                className="mb-1 block text-xs font-medium text-ink-soft"
              >
                {appeal ? '补充申诉理由（再次申诉）' : '认为被误判？填写申诉理由'}
              </label>
              <textarea
                id={`appeal-${video.id}`}
                rows={2}
                maxLength={500}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                disabled={submitting}
                placeholder="请说明作品内容、为什么不应被判违规（最多 500 字）"
                className="input resize-y text-xs"
              />
              {error && (
                <p role="alert" className="mt-1 text-xs text-rose-600">
                  {error}
                </p>
              )}
              <div className="mt-1.5 flex items-center justify-between gap-2">
                <span className="text-[11px] text-ink-mute">{reason.length}/500</span>
                <button
                  type="submit"
                  disabled={submitting || !reason.trim()}
                  className="btn-primary h-8 px-3 text-xs"
                >
                  {submitting && <Spinner className="h-3 w-3 border-white/40 border-t-white" />}
                  {submitting ? '提交中…' : '提交申诉'}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </article>
  )
}
