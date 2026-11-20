/**
 * 输入框的纯判定逻辑：抽成纯函数以便单测（组件里只剩绑定）。
 *
 * 规格见 openspec/specs/web-ui/spec.md「回答输入约束」：
 * - 空/纯空白、请求进行中、会话非 questioning → 不可发送；
 * - 输入法组合态下的 Enter 只用于上屏，不能发送；
 * - Safari 在 compositionend 之后才派发 keydown，此时 isComposing 已是 false，
 *   但 keyCode 仍为 229 —— 必须同时拦这个值，否则选字后最后一次回车会误发。
 */

export interface EnterKeyLike {
  key: string
  shiftKey: boolean
  isComposing?: boolean
  keyCode?: number
}

export interface SendState {
  text: string
  busy: boolean
  sessionState: string
  remaining: number
}

export function shouldSubmitOnEnter(event: EnterKeyLike, composing: boolean): boolean {
  if (event.key !== 'Enter') return false
  if (composing || event.isComposing) return false
  if (event.keyCode === 229) return false
  if (event.shiftKey) return false
  return true
}

export function isSendEnabled({ text, busy, sessionState, remaining }: SendState): boolean {
  if (busy) return false
  if (sessionState !== 'questioning') return false
  if (remaining < 0) return false
  return text.trim().length > 0
}
