/**
 * SSE 分帧器（纯函数、可单测）。
 *
 * 必须自己分帧而不能用 EventSource：回答通过 POST 提交，EventSource 只支持 GET。
 * 硬性要求（见 openspec/specs/web-ui/spec.md「流式回答契约」）：
 * - 按空行切帧，跨 chunk 的半个事件要保留残余缓冲；
 * - 一个 chunk 可能包含多帧；
 * - `data:` 多行用 \n 拼接；以 `:` 开头的注释行忽略。
 */

export interface SseEvent {
  id?: string
  event: string
  data: string
}

const FRAME_END = /\r?\n\r?\n/

export class SseDecoder {
  private buffer = ''

  feed(chunk: string): SseEvent[] {
    this.buffer += chunk
    const out: SseEvent[] = []

    for (;;) {
      const match = FRAME_END.exec(this.buffer)
      if (!match || match.index === undefined) break

      const raw = this.buffer.slice(0, match.index)
      this.buffer = this.buffer.slice(match.index + match[0].length)

      const event = this.parseFrame(raw)
      if (event) out.push(event)
    }

    return out
  }

  /** 还有未成帧的残余（用于判断流是否被截断）。 */
  get pending(): string {
    return this.buffer
  }

  private parseFrame(raw: string): SseEvent | null {
    let event = 'message'
    let id: string | undefined
    const data: string[] = []

    for (const line of raw.split(/\r?\n/)) {
      if (line === '' || line.startsWith(':')) continue

      const colon = line.indexOf(':')
      const field = colon === -1 ? line : line.slice(0, colon)
      const value = colon === -1 ? '' : line.slice(colon + 1).replace(/^ /, '')

      if (field === 'event') event = value
      else if (field === 'id') id = value
      else if (field === 'data') data.push(value)
    }

    if (data.length === 0) return null
    return { id, event, data: data.join('\n') }
  }
}

export function parseData<T>(event: SseEvent): T | null {
  try {
    return JSON.parse(event.data) as T
  } catch {
    return null
  }
}
