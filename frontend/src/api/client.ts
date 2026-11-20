/** HTTP 与 SSE 客户端。所有请求同源到 /api，密钥只留在服务端。 */

import { SseDecoder, parseData } from './sse'
import type { DonePayload, ErrorPayload } from './types'

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function readDetail(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown }
    if (typeof body.detail === 'string') return body.detail
  } catch {
    /* 响应不是 JSON，退回状态码 */
  }
  return `HTTP ${res.status}`
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')

  const res = await fetch(`/api${path}`, { ...init, headers })
  if (!res.ok) throw new ApiError(res.status, await readDetail(res))
  if (res.status === 204) return undefined as T

  const contentType = res.headers.get('content-type') ?? ''
  if (!contentType.includes('application/json')) {
    // 例如 SPA 回落返回的 HTML：给出可读错误，而不是让 res.json() 抛 SyntaxError
    throw new ApiError(res.status, `响应不是 JSON（content-type: ${contentType || '缺失'}）`)
  }
  return (await res.json()) as T
}

export interface StreamHandlers {
  onQuestion?: (text: string) => void
  onFeedback?: (delta: string, full: string) => void
  onDone?: (payload: DonePayload) => void
  onError?: (payload: ErrorPayload) => void
}

export interface StreamResult {
  done: boolean
  lastEventId?: string
}

/**
 * 提交回答并消费 SSE。EventSource 只支持 GET，无法承载 POST，故用 fetch + ReadableStream。
 * 流结束时若未收到 done，由调用方按「重连并拉全量状态」处理。
 */
export async function streamAnswer(
  sessionId: number,
  answer: string,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<StreamResult> {
  const res = await fetch(`/api/sessions/${sessionId}/answer`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({ answer }),
    signal,
  })

  if (!res.ok) throw new ApiError(res.status, await readDetail(res))
  if (!res.body) throw new ApiError(0, '连接未返回可读流')

  const reader = res.body.getReader()
  const text = new TextDecoder()
  const sse = new SseDecoder()

  let feedback = ''
  let done = false
  let lastEventId: string | undefined

  for (;;) {
    const chunk = await reader.read()
    if (chunk.done) break

    for (const event of sse.feed(text.decode(chunk.value, { stream: true }))) {
      if (event.id) lastEventId = event.id

      switch (event.event) {
        case 'question': {
          const payload = parseData<{ question?: string; content?: string }>(event)
          const question = payload?.question ?? payload?.content
          if (question) handlers.onQuestion?.(question)
          break
        }
        case 'feedback': {
          const payload = parseData<{ content?: string; delta?: string }>(event)
          const delta = payload?.delta ?? payload?.content ?? ''
          if (delta) {
            feedback += delta
            handlers.onFeedback?.(delta, feedback)
          }
          break
        }
        case 'done': {
          done = true
          const payload = parseData<DonePayload>(event)
          if (payload) handlers.onDone?.(payload)
          break
        }
        case 'error': {
          const payload = parseData<ErrorPayload>(event)
          if (payload) handlers.onError?.(payload)
          break
        }
        default:
          break
      }
    }
  }

  return { done, lastEventId }
}
