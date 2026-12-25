import { Badge } from './ui'
import { SegmentTimeline } from './SegmentTimeline'
import type {
  AuditRecord,
  AuditStep,
  SegmentAuditResult,
  SegmentItem,
  SegmentPlan,
} from '../lib/types'

const VERDICT_META: Record<
  string,
  { label: string; tone: 'success' | 'warn' | 'danger' | 'default'; emoji: string; bg: string }
> = {
  pass: { label: '通过', tone: 'success', emoji: '✅', bg: 'bg-emerald-50' },
  manual: { label: '转人工复核', tone: 'warn', emoji: '👀', bg: 'bg-amber-50' },
  reject: { label: '不通过', tone: 'danger', emoji: '⛔', bg: 'bg-rose-50' },
}

const STEP_META: Record<string, { label: string; tone: 'success' | 'danger' | 'brand' | 'default' }> = {
  done: { label: '完成', tone: 'success' },
  running: { label: '进行中', tone: 'brand' },
  error: { label: '失败', tone: 'danger' },
  skipped: { label: '跳过', tone: 'default' },
  pending: { label: '待执行', tone: 'default' },
}

function normalizeSegments(raw: SegmentItem[] | undefined): SegmentItem[] {
  return (raw ?? []).map((s, i) => ({
    index: typeof s.index === 'number' ? s.index : i,
    start: s.start ?? 0,
    end: s.end ?? 0,
    verdict: s.verdict ?? 'unknown',
    score: s.score ?? 0,
    confidence: s.confidence ?? 0,
    categories: s.categories ?? [],
    risks: s.risks ?? [],
    scene: s.scene ?? '',
    tags: s.tags ?? [],
    text: s.text ?? '',
    kw_hits: s.kw_hits ?? {},
    note: s.note ?? '',
    frame_ts: s.frame_ts,
    motion: s.motion,
    latency_ms: s.latency_ms ?? 0,
  }))
}

function planFromSegments(segs: SegmentItem[]): SegmentPlan {
  const duration = segs.reduce((max, s) => Math.max(max, s.end || 0), 0)
  const count = segs.length
  const avg = count ? Math.round((duration / count) * 100) / 100 : 0
  return {
    duration,
    count,
    segment_seconds: avg,
    segments: segs.map((s) => ({
      index: s.index,
      start: s.start,
      end: s.end,
      mid: Math.round(((s.start + s.end) / 2) * 100) / 100,
    })),
    meta: {},
  }
}

function segmentResultOf(audit: AuditRecord, segs: SegmentItem[], plan: SegmentPlan): SegmentAuditResult {
  return {
    mode: 'segment',
    verdict: audit.verdict,
    score: audit.score ?? 0,
    confidence: audit.confidence ?? 0,
    categories: audit.categories ?? [],
    reasons: audit.reasons ?? [],
    evidence_strength:
      audit.evidence_strength ?? segs.filter((s) => s.verdict !== 'unknown').length,
    narrative: audit.narrative,
    segments: segs,
    segment_seconds: plan.segment_seconds,
    duration: plan.duration,
    filename: '',
    elapsed_ms: audit.latency_ms ?? 0,
    ai_enabled: true,
    model: audit.model ?? '',
  }
}

function StepList({ steps }: { steps: AuditStep[] }) {
  return (
    <div>
      <h4 className="mb-2 text-xs font-semibold text-ink">Agent 推理步骤</h4>
      <ol className="space-y-2">
        {steps.map((s) => {
          const meta = STEP_META[s.status] ?? STEP_META.pending
          return (
            <li key={s.id} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs">
              <Badge tone={meta.tone}>{meta.label}</Badge>
              <span className="font-medium text-ink">{s.name}</span>
              {typeof s.elapsed_ms === 'number' && s.elapsed_ms > 0 && (
                <span className="text-[11px] text-ink-mute">{s.elapsed_ms}ms</span>
              )}
              {s.detail && (
                <span className="w-full leading-relaxed text-ink-soft">{s.detail}</span>
              )}
            </li>
          )
        })}
      </ol>
    </div>
  )
}

/**
 * 共用 AI 审核报告面板：作品页与审核台共用。
 * 展示结论/得分/置信度/判定理由/证据链/整改建议/推理步骤/切片时间轴；
 * 数据来自 GET /api/videos/<id> 的 audit 或审核队列的 item.audit（刷新后仍在）。
 */
export function AuditReportPanel({
  audit,
  title = 'AI 审核报告',
  defaultOpen = false,
  compact = false,
  id,
  className = '',
  emptyHint = '该作品尚无已保存的 AI 审核记录。提交审核后，结论、证据链与切片时间轴会显示在这里。',
}: {
  audit?: AuditRecord | null
  title?: string
  defaultOpen?: boolean
  compact?: boolean
  id?: string
  className?: string
  emptyHint?: string
}) {
  if (!audit) {
    return (
      <div id={id} className={'card p-4 ' + className}>
        <h3 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
          <span aria-hidden="true">🛡️</span> {title}
        </h3>
        <p className="mt-2 text-xs leading-relaxed text-ink-mute">{emptyHint}</p>
      </div>
    )
  }

  const meta = VERDICT_META[audit.verdict] ?? VERDICT_META.manual
  const score = audit.score ?? 0
  const confidence = audit.confidence ?? 0
  const reasons = audit.reasons ?? []
  const categories = audit.categories ?? []
  const evidence = audit.evidence ?? []
  const suggestions = audit.suggestions ?? []
  const steps = audit.steps ?? []
  const segs = normalizeSegments(audit.segments)
  const plan = segs.length ? planFromSegments(segs) : null
  const segResult = plan ? segmentResultOf(audit, segs, plan) : null
  const evidenceStrength =
    audit.evidence_strength ?? segs.filter((s) => s.verdict !== 'unknown').length

  return (
    <details
      id={id}
      open={defaultOpen}
      className={
        (compact ? 'rounded-xl border border-ink-line/70 bg-white ' : 'card ') +
        'overflow-hidden ' +
        className
      }
    >
      <summary
        className={
          'flex cursor-pointer list-none flex-wrap items-center gap-2 border-b border-ink-line/60 px-4 py-3 ' +
          meta.bg
        }
      >
        <span className="text-lg" aria-hidden="true">
          {meta.emoji}
        </span>
        <span className="text-sm font-semibold text-ink">{title}</span>
        <Badge tone={meta.tone}>{meta.label}</Badge>
        <span className="text-xs text-ink-soft">
          {score} / 100 分 · 置信度 {(confidence * 100).toFixed(0)}%
        </span>
        {evidenceStrength > 0 && (
          <span className="text-[11px] text-ink-mute">有效证据 {evidenceStrength} 段</span>
        )}
        <span className="ml-auto text-[11px] text-ink-mute">点击展开 / 收起 AI 依据</span>
      </summary>

      <div className={compact ? 'space-y-4 p-4' : 'space-y-5 p-5'}>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Metric label="综合得分" value={`${score} / 100`} />
          <Metric label="置信度" value={`${(confidence * 100).toFixed(0)}%`} />
          <Metric label="证据强度" value={evidenceStrength > 0 ? `${evidenceStrength} 段` : '—'} />
          <Metric
            label="耗时"
            value={typeof audit.latency_ms === 'number' ? `${audit.latency_ms}ms` : '—'}
          />
        </div>

        {(audit.model || audit.created_at) && (
          <p className="text-[11px] text-ink-mute">
            {audit.model && <>模型 {audit.model}</>}
            {audit.model && audit.created_at && ' · '}
            {audit.created_at && <>审核时间 {String(audit.created_at).slice(0, 19)}</>}
          </p>
        )}

        {categories.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {categories.map((c) => (
              <Badge key={c} tone="danger">
                {c}
              </Badge>
            ))}
          </div>
        )}

        {audit.narrative && (
          <p className="rounded-lg bg-surface-subtle px-3 py-2 text-xs leading-relaxed text-ink-soft">
            {audit.narrative}
          </p>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <h4 className="mb-2 text-xs font-semibold text-ink">判定理由</h4>
            {reasons.length ? (
              <ul className="space-y-1.5">
                {reasons.map((r, i) => (
                  <li key={i} className="flex gap-2 text-xs leading-relaxed text-ink-soft">
                    <span className="text-brand-600" aria-hidden="true">
                      ·
                    </span>
                    <span>{r}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-ink-mute">未记录判定理由</p>
            )}
          </div>
          <div>
            <h4 className="mb-2 text-xs font-semibold text-ink">证据链（可回溯到条款 / 片段）</h4>
            {evidence.length ? (
              <ul className="space-y-1.5">
                {evidence.map((e, i) => (
                  <li
                    key={i}
                    className="rounded-lg bg-surface-subtle px-2.5 py-1.5 text-xs leading-relaxed"
                  >
                    {e.type && <Badge>{e.type}</Badge>}
                    <span className="ml-1 font-medium text-brand-700">{e.ref}</span>
                    {e.detail && <span className="ml-1.5 text-ink-soft">{e.detail}</span>}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-ink-mute">未记录逐条证据（证据链为空）</p>
            )}
          </div>
        </div>

        {suggestions.length > 0 && (
          <div className="rounded-lg border border-emerald-100 bg-emerald-50/60 px-3 py-2.5">
            <h4 className="mb-1 text-xs font-semibold text-ink">整改建议</h4>
            <ul className="list-inside list-disc space-y-0.5 text-xs text-ink-soft">
              {suggestions.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ul>
          </div>
        )}

        {steps.length > 0 && <StepList steps={steps} />}

        {plan && segResult && (
          <SegmentTimeline
            plan={plan}
            segments={segs}
            result={segResult}
            running={false}
            compact={compact}
            title="切片审核时间轴（逐时间段判定）"
          />
        )}
        {!plan && (
          <p className="text-[11px] text-ink-mute">
            本次为整片审核，无切片时间轴。
          </p>
        )}
      </div>
    </details>
  )
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-ink-line/70 bg-surface-page/70 px-3 py-2">
      <p className="text-[11px] text-ink-mute">{label}</p>
      <p className="mt-0.5 text-sm font-semibold text-ink">{value}</p>
    </div>
  )
}
