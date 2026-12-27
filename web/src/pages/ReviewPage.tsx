import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { api } from "../lib/api"
import type {
  AuditRecord,
  AuditorApplication,
  AuditorMe,
  ReviewAppeal,
  SegmentAuditResult,
  SegmentItem,
  SegmentPlan,
} from "../lib/types"
import { streamSSE } from "../lib/stream"
import { useAuth } from "../store/auth"
import { Badge, EmptyState, ErrorState, SectionTitle, Skeleton, errorMessage } from "../components/ui"
import { SegmentTimeline } from "../components/SegmentTimeline"
import { AuditReportPanel } from "../components/AuditReportPanel"

interface QueueItem {
  id: number
  video_id?: number
  uploader: string
  url: string
  tags: string
  status: string
  reason: string
  created_at: string
  audit?: AuditRecord | null
}

interface AiRun {
  id: number
  filename: string
  verdict: string
  score: number
  confidence: number
  created_at: string
}

const APPEAL_META: Record<string, { label: string; tone: "success" | "warn" | "danger" | "default" }> = {
  pending: { label: "申诉待处理", tone: "warn" },
  accepted: { label: "申诉通过", tone: "success" },
  rejected: { label: "申诉驳回", tone: "danger" },
}

const APP_STATUS: Record<string, { label: string; tone: "success" | "warn" | "danger" | "default" }> = {
  pending: { label: "待审批", tone: "warn" },
  approved: { label: "已通过", tone: "success" },
  rejected: { label: "已拒绝", tone: "danger" },
}

function verdictMeta(verdict: string) {
  if (verdict === "pass") return { label: "通过", tone: "success" as const }
  if (verdict === "reject") return { label: "拒绝", tone: "danger" as const }
  return { label: "转人工", tone: "warn" as const }
}

export function ReviewPage() {
  const user = useAuth((s) => s.user)
  // RequireAuth 已保证 user 非空；仍保留防御分支
  if (!user) return null
  if (!user.is_auditor) return <AuditorApplyView />
  return <ReviewConsole />
}

/* ---------------- 非审核员：审核员申请资格 / 状态 ---------------- */
function AuditorApplyView() {
  const qc = useQueryClient()
  const fetchMe = useAuth((s) => s.fetchMe)
  const me = useQuery({
    queryKey: ["auditor-me"],
    queryFn: () => api.get<AuditorMe>("/auth/auditor/me"),
    retry: 1,
  })
  const [applying, setApplying] = useState(false)
  const [message, setMessage] = useState("")
  const [error, setError] = useState("")

  // 刚被管理员批准时，重新拉取 /auth/me 让 user.is_auditor 生效并进入审核台
  useEffect(() => {
    if (me.data?.is_auditor) void fetchMe()
  }, [me.data?.is_auditor, fetchMe])

  const apply = async () => {
    setApplying(true)
    setError("")
    setMessage("")
    try {
      const res = await api.post<{ message?: string }>("/auth/auditor/apply")
      setMessage(res.message || "申请已提交，等待管理员审批")
      await qc.invalidateQueries({ queryKey: ["auditor-me"] })
    } catch (err) {
      setError(errorMessage(err, "申请失败，请稍后重试"))
    } finally {
      setApplying(false)
    }
  }

  const data = me.data
  const app = data?.application ?? null
  const appMeta = app ? APP_STATUS[app.status] ?? { label: app.status, tone: "default" as const } : null
  const canApply = !!data && !data.is_auditor && data.eligible && (!app || app.status === "rejected")
  const minDays = data?.min_days ?? 30
  const missingDays = data ? Math.max(0, minDays - (data.days_registered ?? 0)) : 0

  return (
    <div className="mx-auto max-w-3xl px-4 py-12">
      <div className="card p-8 text-center">
        <div className="text-3xl" aria-hidden="true">
          🛡️
        </div>
        <h1 className="mt-3 text-lg font-semibold text-ink">审核台仅审核员可访问</h1>
        <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-ink-soft">
          审核员负责复核 AI 转人工的投稿、处理作者申诉。注册满 {data?.min_days ?? 30} 天后可在此申请，由现有审核员审批后开通。
        </p>

        {me.isLoading ? (
          <div className="mx-auto mt-6 max-w-lg space-y-2 text-left">
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : me.isError ? (
          <div className="mx-auto mt-6 max-w-lg text-left">
            <ErrorState
              title="申请资格加载失败"
              message={errorMessage(me.error)}
              onRetry={() => void me.refetch()}
            />
          </div>
        ) : data ? (
          <div className="mx-auto mt-6 max-w-lg rounded-xl border border-ink-line bg-surface-page/60 p-5 text-left">
            {data.is_auditor ? (
              <p role="status" className="text-center text-sm text-emerald-700">
                你已获得审核员资格，正在刷新权限并进入审核台…
              </p>
            ) : (
              <>
                <div className="grid grid-cols-3 gap-2">
                  <div className="rounded-lg border border-ink-line/70 bg-white px-3 py-2">
                    <p className="text-[11px] text-ink-mute">已注册</p>
                    <p className="mt-0.5 text-sm font-semibold text-ink">
                      {data.days_registered ?? "—"} 天
                    </p>
                  </div>
                  <div className="rounded-lg border border-ink-line/70 bg-white px-3 py-2">
                    <p className="text-[11px] text-ink-mute">申请资格</p>
                    <p className="mt-0.5 text-sm font-semibold text-ink">
                      {data.eligible ? "已满足" : `还需 ${missingDays} 天`}
                    </p>
                  </div>
                  <div className="rounded-lg border border-ink-line/70 bg-white px-3 py-2">
                    <p className="text-[11px] text-ink-mute">申请状态</p>
                    <p className="mt-0.5 flex items-center gap-1 text-sm font-semibold text-ink">
                      {appMeta ? <Badge tone={appMeta.tone}>{appMeta.label}</Badge> : "尚未申请"}
                    </p>
                  </div>
                </div>

                {app && (
                  <p className="mt-3 text-xs leading-relaxed text-ink-soft">
                    {app.status === "pending" && "申请已提交，等待管理员审批；通过后刷新页面即可进入审核台。"}
                    {app.status === "rejected" && "上次申请未获通过；如仍符合条件，可重新提交申请。"}
                    {app.status === "approved" && "申请已通过，正在确认权限…"}
                    {app.created_at && `（提交于 ${String(app.created_at).slice(0, 16)}）`}
                  </p>
                )}
                {!data.eligible && (
                  <p className="mt-2 text-xs leading-relaxed text-ink-soft">
                    审核员需注册满 {minDays} 天。你已注册 {data.days_registered ?? 0} 天，还差 {missingDays} 天。
                  </p>
                )}

                {message && (
                  <p role="status" className="mt-3 rounded-lg bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
                    {message}
                  </p>
                )}
                {error && (
                  <p role="alert" className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">
                    {error}
                  </p>
                )}

                {canApply && (
                  <button
                    type="button"
                    onClick={() => void apply()}
                    disabled={applying}
                    className="btn-primary mt-4 h-10 px-5 text-sm"
                  >
                    {applying ? "提交中…" : app?.status === "rejected" ? "重新申请成为审核员" : "申请成为审核员"}
                  </button>
                )}
                {data.eligible && app?.status === "pending" && (
                  <button
                    type="button"
                    onClick={() => void me.refetch()}
                    className="btn-ghost mt-4 h-9 text-xs"
                  >
                    刷新申请状态
                  </button>
                )}
              </>
            )}
          </div>
        ) : null}
      </div>
      <div className="mt-4 text-center">
        <Link to="/" className="text-xs text-brand-700 hover:underline">
          回首页
        </Link>
      </div>
    </div>
  )
}

/* ---------------- 审核员：审核台 ---------------- */
function ReviewConsole() {
  const qc = useQueryClient()
  const queue = useQuery({
    queryKey: ["review-queue"],
    queryFn: () => api.get<{ items: QueueItem[]; ai_runs: AiRun[] }>("/review/queue"),
    retry: 1,
  })
  const [busy, setBusy] = useState<number | null>(null)
  const [reasons, setReasons] = useState<Record<number, string>>({})
  const [reasonErrors, setReasonErrors] = useState<Record<number, string>>({})
  const [notice, setNotice] = useState("")
  const [actionError, setActionError] = useState("")
  // 切片分析：一次只分析一条，避免同时打爆模型额度
  const [segFor, setSegFor] = useState<number | null>(null)
  const [segBusy, setSegBusy] = useState(false)
  const [segPlan, setSegPlan] = useState<SegmentPlan | null>(null)
  const [segments, setSegments] = useState<SegmentItem[]>([])
  const [segResult, setSegResult] = useState<SegmentAuditResult | null>(null)
  const [segError, setSegError] = useState("")

  const items = queue.data?.items ?? []
  const aiRuns = queue.data?.ai_runs ?? []

  const act = async (id: number, action: "approve" | "reject") => {
    const reason = (reasons[id] ?? "").trim()
    if (action === "reject" && !reason) {
      setReasonErrors((prev) => ({ ...prev, [id]: "请填写拒绝理由（会作为判例入库，也用于作者申诉）" }))
      return
    }
    setBusy(id)
    setNotice("")
    setActionError("")
    try {
      const res = await api.post<{ message?: string }>(
        `/review/${id}/${action}`,
        action === "reject" ? { reason } : {},
      )
      setNotice(res.message || (action === "approve" ? "已通过并发布" : "已拒绝"))
      if (action === "reject") {
        setReasons((prev) => {
          const next = { ...prev }
          delete next[id]
          return next
        })
        setReasonErrors((prev) => {
          const next = { ...prev }
          delete next[id]
          return next
        })
      }
      if (segFor === id) setSegFor(null)
      await qc.invalidateQueries({ queryKey: ["review-queue"] })
      await qc.invalidateQueries({ queryKey: ["review-appeals"] })
    } catch (err) {
      setActionError(errorMessage(err, action === "approve" ? "通过失败，请重试" : "拒绝失败，请重试"))
    } finally {
      setBusy(null)
    }
  }

  /** 对某条待审投稿跑切片审核：逐段判定，定位到秒；完成后刷新队列以显示落库的 audit */
  const analyzeSegments = async (pendingId: number) => {
    if (segBusy) return
    setSegFor(pendingId)
    setSegBusy(true)
    setSegError("")
    setSegPlan(null)
    setSegments([])
    setSegResult(null)
    await streamSSE(
      "/api/ai/audit/segment/stream",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pending_id: pendingId }),
      },
      {
        onEvent: (ev: any) => {
          if (ev.type === "plan") {
            setSegPlan(ev.plan as SegmentPlan)
          } else if (ev.type === "segment") {
            setSegments((prev) =>
              [...prev, ev.segment as SegmentItem].sort((a, b) => a.index - b.index),
            )
          } else if (ev.type === "result") {
            setSegResult(ev as SegmentAuditResult)
          } else if (ev.type === "error") {
            setSegError(ev.message ?? "切片审核失败")
          }
        },
        onError: (err) => setSegError(err.message),
        onDone: () => setSegBusy(false),
      },
    )
    setSegBusy(false)
    void qc.invalidateQueries({ queryKey: ["review-queue"] })
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-6">
      <SectionTitle>人工审核台</SectionTitle>
      <p className="mb-5 text-sm leading-relaxed text-ink-soft">
        AI 给出「转人工」的投稿会进入这里；每条投稿都带 AI 审核结论与证据链，可展开核对后决定通过或拒绝。你的结论会回流成判例，让后续检索更准。
      </p>

      {notice && (
        <div role="status" className="mb-4 rounded-lg bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
          {notice}
        </div>
      )}
      {actionError && (
        <div role="alert" className="mb-4 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">
          {actionError}
        </div>
      )}

      <AppealsSection />
      <ApplicationsSection />

      <section className="mt-8">
        <SectionTitle
          extra={
            <span className="text-xs text-ink-mute">待人工复核 {items.length} 条</span>
          }
        >
          待审核队列
        </SectionTitle>

        {queue.isLoading ? (
          <div className="space-y-3">
            {[0, 1].map((i) => (
              <Skeleton key={i} className="h-28 w-full" />
            ))}
          </div>
        ) : queue.isError ? (
          <ErrorState
            title="审核队列加载失败"
            message={errorMessage(queue.error)}
            onRetry={() => void queue.refetch()}
          />
        ) : items.length ? (
          <div className="space-y-4">
            {items.map((item) => {
              const busyThis = busy === item.id
              const isSeg = segFor === item.id
              const segRunningThis = segBusy && isSeg
              return (
                <div key={item.id} className="card p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="warn">待人工复核</Badge>
                    <span className="text-sm text-ink">投稿人：{item.uploader}</span>
                    <span className="text-xs text-ink-mute">
                      {String(item.created_at || "").slice(0, 16)}
                    </span>
                    {item.tags && <span className="chip-brand">#{item.tags}</span>}
                    {item.video_id && (
                      <Link
                        to={`/video/${item.video_id}`}
                        className="ml-auto text-xs font-medium text-brand-700 hover:underline"
                      >
                        查看作品页 →
                      </Link>
                    )}
                  </div>
                  <div className="mt-3 overflow-hidden rounded-lg bg-black">
                    <video
                      src={item.url}
                      controls
                      preload="metadata"
                      aria-label={`待审视频：投稿人 ${item.uploader}`}
                      className="aspect-video w-full"
                    />
                  </div>

                  <AuditReportPanel
                    audit={item.audit}
                    compact
                    title="AI 审核结论与证据"
                    defaultOpen={false}
                    className="mt-3"
                    emptyHint="这条投稿还没有已保存的 AI 审核记录。可点击下方「切片分析」现场生成，完成后会自动刷新并显示证据。"
                  />

                  <div className="mt-3 flex flex-wrap items-start gap-2">
                    <div className="min-w-[220px] flex-1">
                      <label htmlFor={`reject-reason-${item.id}`} className="sr-only">
                        拒绝理由
                      </label>
                      <input
                        id={`reject-reason-${item.id}`}
                        className="input h-9 w-full text-xs"
                        placeholder="拒绝理由（必填，会作为判例入库）"
                        value={reasons[item.id] ?? ""}
                        onChange={(e) => {
                          const value = e.target.value
                          setReasons((prev) => ({ ...prev, [item.id]: value }))
                          if (reasonErrors[item.id]) {
                            setReasonErrors((prev) => {
                              const next = { ...prev }
                              delete next[item.id]
                              return next
                            })
                          }
                        }}
                        disabled={busyThis}
                        aria-invalid={!!reasonErrors[item.id]}
                      />
                      {reasonErrors[item.id] && (
                        <p role="alert" className="mt-1 text-[11px] text-rose-600">
                          {reasonErrors[item.id]}
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      disabled={busyThis || segBusy}
                      onClick={() =>
                        isSeg ? setSegFor(null) : void analyzeSegments(item.id)
                      }
                      className="btn-soft h-9 text-xs"
                    >
                      {segRunningThis
                        ? "分析中…"
                        : isSeg
                          ? "收起切片分析"
                          : "🔍 切片分析"}
                    </button>
                    <button
                      type="button"
                      disabled={busyThis || segRunningThis}
                      onClick={() => void act(item.id, "approve")}
                      className="btn-primary h-9 text-xs"
                    >
                      通过并发布
                    </button>
                    <button
                      type="button"
                      disabled={busyThis || segRunningThis}
                      onClick={() => void act(item.id, "reject")}
                      className="btn-ghost h-9 text-xs text-rose-600"
                    >
                      拒绝
                    </button>
                  </div>

                  {segError && isSeg && (
                    <p role="alert" className="mt-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">
                      {segError}
                    </p>
                  )}
                  {isSeg && (
                    <div className="mt-3">
                      <SegmentTimeline
                        plan={segPlan}
                        segments={segments}
                        result={segResult}
                        running={segBusy}
                        compact
                        title="切片分析（定位问题片段）"
                      />
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        ) : (
          <EmptyState title="队列已清空" hint="没有待人工审核的投稿。" />
        )}
      </section>

      {aiRuns.length > 0 && (
        <section className="mt-8">
          <SectionTitle>最近 AI 审核记录</SectionTitle>
          <div className="card divide-y divide-ink-line/70 overflow-hidden">
            {aiRuns.map((r) => {
              const vm = verdictMeta(r.verdict)
              return (
                <div key={r.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm">
                  <Badge tone={vm.tone}>{vm.label}</Badge>
                  <span className="min-w-0 flex-1 truncate text-ink-soft">{r.filename}</span>
                  <span className="text-xs text-ink-mute">得分 {r.score}</span>
                  {r.created_at && (
                    <span className="text-xs text-ink-mute">
                      {String(r.created_at).slice(0, 16)}
                    </span>
                  )}
                </div>
              )
            })}
          </div>
        </section>
      )}
    </div>
  )
}

/* ---------------- 作者申诉处理 ---------------- */
function AppealsSection() {
  const qc = useQueryClient()
  const appeals = useQuery({
    queryKey: ["review-appeals"],
    queryFn: () => api.get<{ items: ReviewAppeal[] }>("/review/appeals"),
    retry: 1,
  })
  const [notes, setNotes] = useState<Record<number, string>>({})
  const [busy, setBusy] = useState<number | null>(null)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")

  const act = async (id: number, action: "accept" | "reject") => {
    setBusy(id)
    setError("")
    setNotice("")
    try {
      const note = (notes[id] ?? "").trim()
      const res = await api.post<{ message?: string }>(`/review/appeals/${id}/${action}`, { note })
      setNotice(res.message || (action === "accept" ? "已受理申诉" : "已驳回申诉"))
      setNotes((prev) => {
        const next = { ...prev }
        delete next[id]
        return next
      })
      await qc.invalidateQueries({ queryKey: ["review-appeals"] })
      void qc.invalidateQueries({ queryKey: ["review-queue"] })
    } catch (err) {
      setError(errorMessage(err, "处理申诉失败，请重试"))
    } finally {
      setBusy(null)
    }
  }

  const raw = appeals.data?.items ?? []
  const items = [...raw].sort(
    (a, b) => (a.status === "pending" ? 0 : 1) - (b.status === "pending" ? 0 : 1),
  )
  const pendingCount = raw.filter((a) => a.status === "pending").length

  return (
    <section className="mt-8">
      <SectionTitle
        extra={<span className="text-xs text-ink-mute">{pendingCount} 条待处理</span>}
      >
        作者申诉
      </SectionTitle>
      {notice && (
        <p role="status" className="mb-2 rounded-lg bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="mb-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">
          {error}
        </p>
      )}
      {appeals.isLoading ? (
        <div className="space-y-2">
          <Skeleton className="h-24 w-full" />
        </div>
      ) : appeals.isError ? (
        <ErrorState
          title="申诉列表加载失败"
          message={errorMessage(appeals.error)}
          onRetry={() => void appeals.refetch()}
        />
      ) : items.length ? (
        <div className="space-y-3">
          {items.map((a) => {
            const meta = APPEAL_META[a.status ?? "pending"] ?? {
              label: a.status ?? "未知状态",
              tone: "default" as const,
            }
            const pending = a.status === "pending"
            return (
              <div key={a.id} className="card p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={meta.tone}>{meta.label}</Badge>
                  <span className="text-sm font-medium text-ink">{a.title || "未命名作品"}</span>
                  <span className="text-xs text-ink-mute">投稿人：{a.uploader || "同学"}</span>
                  {a.created_at && (
                    <span className="text-xs text-ink-mute">
                      {String(a.created_at).slice(0, 16)}
                    </span>
                  )}
                  {a.video_id && (
                    <Link
                      to={`/video/${a.video_id}`}
                      className="ml-auto text-xs font-medium text-brand-700 hover:underline"
                    >
                      查看作品页 →
                    </Link>
                  )}
                </div>

                <div className="mt-3 grid gap-2 sm:grid-cols-2">
                  <div className="rounded-lg bg-rose-50/70 px-3 py-2 text-xs leading-relaxed text-rose-700">
                    <span className="font-medium">原拒绝理由：</span>
                    {a.violation_reason || "（未记录）"}
                  </div>
                  <div className="rounded-lg bg-brand-50 px-3 py-2 text-xs leading-relaxed text-ink-soft">
                    <span className="font-medium text-ink">申诉理由：</span>
                    {a.appeal_reason || "（未填写）"}
                  </div>
                </div>
                {a.url && (
                  <a
                    href={a.url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-2 inline-block text-xs font-medium text-brand-700 hover:underline"
                  >
                    打开申诉视频 ↗
                  </a>
                )}

                {pending ? (
                  <div className="mt-3 flex flex-wrap items-start gap-2">
                    <div className="min-w-[220px] flex-1">
                      <label htmlFor={`appeal-note-${a.id}`} className="sr-only">
                        申诉处理说明
                      </label>
                      <textarea
                        id={`appeal-note-${a.id}`}
                        rows={2}
                        className="input resize-y text-xs"
                        placeholder="处理说明（会反馈给作者，可选）"
                        value={notes[a.id] ?? ""}
                        onChange={(e) =>
                          setNotes((prev) => ({ ...prev, [a.id]: e.target.value }))
                        }
                        disabled={busy === a.id}
                      />
                    </div>
                    <button
                      type="button"
                      disabled={busy === a.id}
                      onClick={() => void act(a.id, "accept")}
                      className="btn-primary h-9 text-xs"
                    >
                      {busy === a.id ? "处理中…" : "受理申诉并通过"}
                    </button>
                    <button
                      type="button"
                      disabled={busy === a.id}
                      onClick={() => void act(a.id, "reject")}
                      className="btn-ghost h-9 text-xs text-rose-600"
                    >
                      驳回申诉
                    </button>
                  </div>
                ) : (
                  (a.decision_note || a.decided_at) && (
                    <p className="mt-2 text-xs leading-relaxed text-ink-soft">
                      处理说明：{a.decision_note || "（无）"}
                      {a.decided_at && ` · ${String(a.decided_at).slice(0, 16)}`}
                    </p>
                  )
                )}
              </div>
            )
          })}
        </div>
      ) : (
        <p className="rounded-card border border-dashed border-ink-line bg-white/60 px-4 py-6 text-center text-xs text-ink-mute">
          暂无作者申诉。
        </p>
      )}
    </section>
  )
}

/* ---------------- 审核员申请审批 ---------------- */
function ApplicationsSection() {
  const qc = useQueryClient()
  const applications = useQuery({
    queryKey: ["auditor-applications"],
    queryFn: () => api.get<{ items: AuditorApplication[] }>("/auth/auditor/applications"),
    retry: 1,
  })
  const [busy, setBusy] = useState<number | null>(null)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")

  const act = async (userId: number, action: "approve" | "reject") => {
    setBusy(userId)
    setError("")
    setNotice("")
    try {
      const res = await api.post<{ message?: string }>(
        `/auth/auditor/applications/${userId}/${action}`,
      )
      setNotice(res.message || (action === "approve" ? "已通过该审核员申请" : "已拒绝该审核员申请"))
      await qc.invalidateQueries({ queryKey: ["auditor-applications"] })
    } catch (err) {
      setError(errorMessage(err, "处理审核员申请失败，请重试"))
    } finally {
      setBusy(null)
    }
  }

  const items = applications.data?.items ?? []

  return (
    <section className="mt-8">
      <SectionTitle
        extra={<span className="text-xs text-ink-mute">{items.length} 条申请</span>}
      >
        审核员申请
      </SectionTitle>
      {notice && (
        <p role="status" className="mb-2 rounded-lg bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="mb-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">
          {error}
        </p>
      )}
      {applications.isLoading ? (
        <Skeleton className="h-16 w-full" />
      ) : applications.isError ? (
        <ErrorState
          title="审核员申请加载失败"
          message={errorMessage(applications.error)}
          onRetry={() => void applications.refetch()}
        />
      ) : items.length ? (
        <div className="card divide-y divide-ink-line/70 overflow-hidden">
          {items.map((a) => {
            const meta = APP_STATUS[a.status] ?? { label: a.status || "未知", tone: "default" as const }
            return (
              <div key={a.user_id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm text-ink">
                    <span className="font-medium">{a.name || a.username}</span>
                    <span className="text-xs text-ink-mute">@{a.username}</span>
                    <Badge tone={meta.tone}>{meta.label}</Badge>
                  </p>
                  <p className="mt-0.5 text-xs text-ink-mute">
                    {a.school || "未公开学校"}
                    {typeof a.days_registered === "number" && ` · 已注册 ${a.days_registered} 天`}
                    {a.created_at && ` · 申请于 ${String(a.created_at).slice(0, 16)}`}
                  </p>
                </div>
                {a.status === "pending" && (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busy === a.user_id}
                      onClick={() => void act(a.user_id, "approve")}
                      className="btn-primary h-9 text-xs"
                    >
                      {busy === a.user_id ? "处理中…" : "批准成为审核员"}
                    </button>
                    <button
                      type="button"
                      disabled={busy === a.user_id}
                      onClick={() => void act(a.user_id, "reject")}
                      className="btn-ghost h-9 text-xs text-rose-600"
                    >
                      拒绝
                    </button>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      ) : (
        <p className="rounded-card border border-dashed border-ink-line bg-white/60 px-4 py-6 text-center text-xs text-ink-mute">
          暂无待审批的审核员申请。
        </p>
      )}
    </section>
  )
}
