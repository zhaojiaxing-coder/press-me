// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import BankView from './BankView.vue'

function jsonResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => 'application/json' },
    json: async () => body,
  }
}

function buttonByText(wrapper: ReturnType<typeof mount>, text: string) {
  const button = wrapper.findAll('button').find((item) => item.text().includes(text))
  if (!button) throw new Error(`未找到按钮：${text}`)
  return button
}

describe('BankView 导入', () => {
  it('飞书通道收到 202 后轮询到完成，并展示逐篇失败原因', async () => {
    const fetchMock = vi.fn(async (input: string) => {
      const url = String(input)
      if (url.includes('/bank/stats')) {
        return jsonResponse({ total: 0, embedded: 0, excluded: 0, by_topic: [] })
      }
      if (url.includes('/questions?limit=')) return jsonResponse([])
      if (url.endsWith('/bank/import')) return jsonResponse({ job_id: 'j1', total: 2 }, 202)
      if (url.includes('/bank/jobs/j1')) {
        return jsonResponse({
          job_id: 'j1',
          kind: 'import_feishu',
          state: 'done',
          processed: 2,
          total: 2,
          failed: [{ target: '表格', reason: '不支持的文档类型：sheet' }],
          message: null,
        })
      }
      throw new Error(`未预期的请求：${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    const wrapper = mount(BankView)
    await flushPromises()

    await wrapper.find('select[aria-label="导入通道"]').setValue('feishu')
    await wrapper.find('input[aria-label="导入来源"]').setValue('fldcnTEST')
    await buttonByText(wrapper, '开始导入').trigger('click')
    await flushPromises()

    // 不能把 202 的回执当成导入结果渲染成「新增 undefined」
    expect(wrapper.text()).not.toContain('新增 undefined')
    expect(wrapper.text()).toContain('同步完成：2 篇文档，失败 1 篇')
    expect(wrapper.text()).toContain('不支持的文档类型：sheet')
  })

  it('文件通道仍是同步返回，直接展示新增与跳过数', async () => {
    const fetchMock = vi.fn(async (input: string) => {
      const url = String(input)
      if (url.includes('/bank/stats')) {
        return jsonResponse({ total: 3, embedded: 0, excluded: 0, by_topic: [] })
      }
      if (url.includes('/questions?limit=')) return jsonResponse([])
      if (url.endsWith('/bank/import')) {
        return jsonResponse({
          channel: 'file',
          added: 3,
          skipped: 1,
          failed: [],
          auto_embed: 'not_requested',
        })
      }
      throw new Error(`未预期的请求：${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    const wrapper = mount(BankView)
    await flushPromises()

    await wrapper.find('input[aria-label="导入来源"]').setValue('tests/fixtures/jvm.md')
    await buttonByText(wrapper, '开始导入').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('新增 3 · 跳过 1 · 失败 0')
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/bank/jobs/'))).toBe(false)
  })
})
