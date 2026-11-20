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
}

export interface ProjectItem {
  name: string
  description: string
  tech_stack: string[]
  highlights: string[]
}

export interface ProfileView {
  id: number
  skills: string[]
  projects: ProjectItem[]
  education: { school?: string; major?: string; degree?: string; graduation?: string }
  manually_edited: boolean
  created_at: string
}

/** SSE done 事件的载荷形态（见 interview-engine「流式交互」）。 */
export interface DonePayload {
  turn_index?: number
  verdict?: {
    scores?: Record<string, number>
    decision?: Decision
    reason?: string
    feedback?: string
  }
  next?: { action: Decision; question?: string }
}

export interface ErrorPayload {
  code: string
  message: string
  retryable: boolean
}
