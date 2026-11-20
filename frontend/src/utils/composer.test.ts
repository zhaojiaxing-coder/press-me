import { describe, expect, it } from 'vitest'

import { isSendEnabled, shouldSubmitOnEnter } from './composer'

const enter = (patch: Partial<Parameters<typeof shouldSubmitOnEnter>[0]> = {}) => ({
  key: 'Enter',
  shiftKey: false,
  ...patch,
})

describe('shouldSubmitOnEnter', () => {
  it('普通回车发送', () => {
    expect(shouldSubmitOnEnter(enter(), false)).toBe(true)
  })

  it('Shift+Enter 换行不发送', () => {
    expect(shouldSubmitOnEnter(enter({ shiftKey: true }), false)).toBe(false)
  })

  it('组合态（compositionstart 后）回车不发送', () => {
    expect(shouldSubmitOnEnter(enter(), true)).toBe(false)
  })

  it('浏览器自带 isComposing 标记时也不发送', () => {
    expect(shouldSubmitOnEnter(enter({ isComposing: true }), false)).toBe(false)
  })

  it('Safari 时序：compositionend 后 keyCode=229 仍要拦', () => {
    expect(shouldSubmitOnEnter(enter({ keyCode: 229 }), false)).toBe(false)
  })

  it('非回车键一律不发送', () => {
    expect(shouldSubmitOnEnter(enter({ key: 'a' }), false)).toBe(false)
  })
})

describe('isSendEnabled', () => {
  const base = { text: '布隆过滤器', busy: false, sessionState: 'questioning', remaining: 10 }

  it('正常可发送', () => {
    expect(isSendEnabled(base)).toBe(true)
  })

  it('空文本或纯空白不可发送', () => {
    expect(isSendEnabled({ ...base, text: '' })).toBe(false)
    expect(isSendEnabled({ ...base, text: '   \n ' })).toBe(false)
  })

  it('请求进行中不可发送', () => {
    expect(isSendEnabled({ ...base, busy: true })).toBe(false)
  })

  it('会话非进行中不可发送', () => {
    expect(isSendEnabled({ ...base, sessionState: 'finished' })).toBe(false)
  })

  it('超出字数上限不可发送', () => {
    expect(isSendEnabled({ ...base, remaining: -1 })).toBe(false)
  })
})
