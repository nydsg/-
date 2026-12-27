/** 与后端 API 一一对应的类型定义（严格模式下前端的第一道防线） */

export interface User {
  id: number
  username: string
  name: string
  school: string
  signature: string
  avatar: string
  bg: string
  is_auditor?: boolean
  total_likes?: number
  works?: number
  fans?: number
}

export interface VideoCard {
  id: number
  title: string
  desc?: string
  url: string
  cover: string
  views: number
  tags: string[]
  author: string
  author_id?: number
  author_avatar?: string
  created_at?: string
  duration?: string
  status?: string
}

export interface VideoDetail extends VideoCard {
  likes: number
  collects: number
  comment_count: number
  audit_result?: string
  violations?: string
  /** 最新一次审核记录（含证据链与切片）；无记录时为 null */
  audit?: AuditRecord | null
}

export interface Comment {
  id: number
  content: string
  author: string
  user_id: number
  avatar: string
  created_at: string
  reply_to: string
  replies: Comment[]
}

/* ---------------- 切片审核 ---------------- */
export interface SegmentItem {
  index: number
  start: number
  end: number
  verdict: 'pass' | 'manual' | 'reject' | 'unknown'
  score: number
  confidence: number
  categories: string[]
  risks: { type: string; severity: string; frame?: number; detail: string }[]
  scene: string
  tags: string[]
  text: string
  kw_hits: Record<string, string[]>
  note: string
  frame_ts?: number
  motion?: number
  latency_ms: number
}

export interface SegmentPlan {
  duration: number
  count: number
  segment_seconds: number
  segments: { index: number; start: number; end: number; mid: number }[]
  meta: { fps?: number; frames?: number; width?: number; height?: number }
}

export interface SegmentAuditResult {
  mode: 'segment'
  verdict: 'pass' | 'manual' | 'reject'
  score: number
  confidence: number
  categories: string[]
  reasons: string[]
  evidence_strength: number
  narrative?: string
  segments: SegmentItem[]
  segment_seconds: number
  duration: number
  filename: string
  elapsed_ms: number
  ai_enabled: boolean
  model: string
}

export interface TagCount {
  name: string
  count: number
}

export interface RagHit {
  id: string
  title: string
  text: string
  cat: string
  score: number
  source: 'rulebook' | 'case' | string
}

export type Verdict = 'pass' | 'manual' | 'reject'

export interface AuditStep {
  id: string
  name: string
  status: 'pending' | 'running' | 'done' | 'skipped' | 'error'
  detail: string
  elapsed_ms: number
  data?: Record<string, unknown>
}

export interface AuditResult {
  verdict: Verdict
  score: number
  confidence: number
  categories: string[]
  reasons: string[]
  evidence: { type: string; ref: string; detail: string }[]
  suggestions: string[]
  steps: AuditStep[]
  elapsed_ms: number
  model: string
  ai_enabled: boolean
}

/* ---------------- 证据历史 / 审核报告 ---------------- */
export interface AuditEvidence {
  type: string
  ref: string
  detail: string
}

/** GET /api/videos/<id> 的 audit、/api/review/queue 的 item.audit 共用 */
export interface AuditRecord {
  id?: number
  verdict: Verdict
  score: number
  confidence: number
  reasons: string[]
  categories: string[]
  evidence: AuditEvidence[]
  suggestions: string[]
  evidence_strength?: number
  narrative?: string
  segments?: SegmentItem[]
  steps?: AuditStep[]
  model?: string
  latency_ms?: number
  created_at?: string
}

/* ---------------- 我的投稿 / 申诉 ---------------- */
export interface AppealInfo {
  id: number
  status: 'pending' | 'accepted' | 'rejected' | string
  reason: string
  decision_note?: string
  created_at?: string
  decided_at?: string
}

export interface MyVideo extends VideoCard {
  status: string
  violations?: string
  appeal?: AppealInfo | null
}

export interface ReviewAppeal {
  id: number
  video_id?: number
  title?: string
  url?: string
  uploader?: string
  appeal_reason?: string
  status?: 'pending' | 'accepted' | 'rejected' | string
  decision_note?: string
  violation_reason?: string
  created_at?: string
  decided_at?: string
}

/* ---------------- 审核员申请 ---------------- */
export interface AuditorMe {
  is_auditor: boolean
  eligible: boolean
  days_registered: number
  min_days?: number
  self_auditor_enabled?: boolean
  application: { status: string; created_at?: string; decided_at?: string } | null
}

export interface AuditorApplication {
  user_id: number
  username: string
  name: string
  school?: string
  status: string
  created_at?: string
  days_registered?: number
}

export interface AiStatus {
  ai_enabled: boolean
  model: string
  base_url: string
  rag_docs: number
  rag_sample: RagHit[]
  capabilities: string[]
}

export interface ApiEnvelope<T> {
  success: boolean
  error?: string
  message?: string
  data?: T
}

export interface Paged<T> {
  items: T[]
  total: number
  page: number
  size: number
  has_more?: boolean
}
