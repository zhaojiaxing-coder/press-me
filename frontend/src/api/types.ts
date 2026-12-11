/** 视图状态类型。字段与各能力规格的 HTTP 契约一一对应；前端不新增口径。 */

export type SessionState = 'created' | 'questioning' | 'finished' | 'reported'

export type Decision = 'follow_up' | 'next_question' | 'finish'

export interface TurnView {
  turn_index: number
  question_text: string
  answer_text?: string | null
  parent_turn_id?: number | null
  scores?: Record<string, number> | null
  decision?: Decision | null
  feedback?: string | null
  evaluation_failed: boolean
  tokens_in?: number | null
  tokens_out?: number | null
}

export interface SessionView {
  id: number
  state: SessionState
  interview_type: string
  strategy: string
  profile_id: number | null
  turns: TurnView[]
  current_question?: string | null
}

export interface SessionSummary {
  id: number
  state: SessionState
  interview_type: string
  created_at: string
  main_question_count: number
  stale?: boolean
}

export interface DimensionScore {
  key: string
  display: string
  mean: number
  weight: number
}

export interface TopicBlock {
  topic: string
  dimensions: Record<string, number>
  weak: string[]
  strong: string[]
  insufficient: string[]
  samples: number
}

export interface ReportView {
  session_id: number
  generated_at: string
  total: number
  dimensions: DimensionScore[]
  topics: TopicBlock[]
  turns: {
    turn_index: number
    question: string
    scores?: Record<string, number> | null
    decision?: Decision | null
  }[]
  comments: string
  suggestions: { text: string; turn_index?: number | null }[]
  missing_turns: number[]
  weights?: Record<string, number>
  profile_snapshot?: Record<string, unknown>
  coverage: { asked: number; exhausted: boolean }
  tokens?: { input: number; output: number; estimated_turns: number[] }
}

export interface QuestionView {
  id: number
  title: string
  body: string
  answer?: string | null
  topic: string
  difficulty: 'easy' | 'medium' | 'hard'
  source: string
  tags: string[]
  excluded: boolean
  embedded: boolean
}

export interface BankStats {
  total: number
  embedded: number
  excluded: number
  by_topic: { topic: string; count: number }[]
}

export interface ImportResult {
  channel: string
  added: number
  skipped: number
  failed: { target: string; reason: string }[]
  /** done / partial / skipped / not_requested：嵌入不可用不改变入库结论 */
  auto_embed?: 'done' | 'partial' | 'skipped' | 'not_requested'
}

/** 异步嵌入提交后的凭据（POST /api/bank/embed → 202）。 */
export interface EmbedAccepted {
  job_id: string
  total: number
}

/** 202 受理回执（飞书文件夹同步用；形状与嵌入一致，语义不同故另立名）。 */
export type JobAccepted = EmbedAccepted

/** 长任务进度（GET /api/bank/jobs/{id}，嵌入与飞书同步共用）。 */
export interface JobStatus {
  job_id: string
  kind: 'embed' | 'import_feishu'
  state: 'running' | 'done' | 'failed'
  processed: number
  total: number
  failed: { target: string; reason: string }[]
  message?: string | null
}

export interface ProjectItem {
  name: string
  description: string
  tech_stack: string[]
  highlights: string[]
}

export interface EducationView {
  school?: string
  major?: string
  degree?: string
  graduation?: string
}

export interface ProfileView {
  id: number
  skills: string[]
  projects: ProjectItem[]
  education: EducationView
  manually_edited: boolean
  created_at: string
}

/** PATCH /api/profiles/{id}：只提交出现过的字段，缺省字段保持原值。 */
export interface ProfilePatch {
  skills?: string[]
  projects?: ProjectItem[]
  education?: EducationView
}

/** SSE done 事件的载荷（契约见 interview-engine「HTTP 接口」的事件载荷段）。 */
export interface DonePayload {
  turn_index: number
  verdict?: {
    scores?: Record<string, number>
    decision?: Decision
    reason?: string
    feedback?: string
  }
  evaluation_failed: boolean
  next: { action: Decision }
}

/** SSE question 事件：下一题文本，恒在 done 之后到达。 */
export interface QuestionPayload {
  turn_index: number
  question_text: string
  parent_turn_id?: number | null
}

/** 运行期口径（/api/meta）：前端不得硬编码分制与字数上限。 */
export interface MetaView {
  max_answer_chars: number
  max_questions: number
  max_followup_depth: number
  max_context_tokens: number
  rubric: {
    version: string
    scale_min: number
    scale_max: number
    weak: number
    strong: number
    min_samples: number
    dimensions: { key: string; display: string; weight: number }[]
  }
}

export interface ErrorPayload {
  code: string
  message: string
  retryable: boolean
}
