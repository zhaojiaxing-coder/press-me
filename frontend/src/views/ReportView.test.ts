// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { MetaView, ReportView as ReportData } from '../api/types'
import ReportView from './ReportView.vue'

const echarts = vi.hoisted(() => {
  const chart = { setOption: vi.fn(), resize: vi.fn(), dispose: vi.fn() }
  return { use: vi.fn(), init: vi.fn(() => chart), chart }
})

vi.mock('echarts/core', () => ({ use: echarts.use, init: echarts.init }))
vi.mock('echarts/charts', () => ({ RadarChart: {} }))
vi.mock('echarts/renderers', () => ({ CanvasRenderer: {} }))

const meta: MetaView = {
  max_answer_chars: 8000,
  max_questions: 12,
  max_followup_depth: 3,
  max_context_tokens: 8000,
  rubric: {
    version: '1',
    scale_min: 0,
    scale_max: 5,
    weak: 2.5,
    strong: 4,
    min_samples: 2,
    dimensions: [],
  },
}

const report: ReportData = {
  session_id: 3,
  generated_at: '2026-11-21T10:00:00',
  total: 3.75,
  dimensions: [{ key: 'correctness', display: '正确性', mean: 4, weight: 1 }],
  topics: [],
  turns: [
    { turn_index: 1, question: 'JVM 内存结构？', scores: { correctness: 4 }, decision: 'follow_up' },
    { turn_index: 3, question: 'GC 分代？', scores: null, decision: null },
  ],
  comments: '基础扎实。',
  suggestions: [{ text: '补充停顿时间目标', turn_index: 3 }],
  missing_turns: [2, 4],
  coverage: { asked: 3, exhausted: false },
  tokens: { input: 100, output: 50, estimated_turns: [2] },
}

function jsonResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => 'application/json' },
    json: async () => body,
  }
}

async function mountReport() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/report/:id?', component: { template: '<div />' } }],
  })
  await router.push('/report/3')
  await router.isReady()
  return mount(ReportView, { global: { plugins: [router] } })
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) =>
      String(input).endsWith('/meta') ? jsonResponse(meta) : jsonResponse(report),
    ),
  )
})

describe('ReportView', () => {
  it('渲染缺失轮提示与逐轮摘要，不把缺失轮伪装成 0 分', async () => {
    const wrapper = await mountReport()
    await flushPromises()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('第 2、4 轮评估缺失，未计入均分')
    expect(text).toContain('JVM 内存结构？')
    expect(text).toContain('GC 分代？')
    expect(text).toContain('第 3 轮')
    expect(text).toContain('3.75')
    expect(echarts.chart.setOption).toHaveBeenCalled()

    wrapper.unmount()
    expect(echarts.chart.dispose).toHaveBeenCalled()
  })

  it('报告接口失败时显示错误而不是空报告', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) =>
        String(input).endsWith('/meta')
          ? jsonResponse(meta)
          : jsonResponse({ detail: '会话不存在' }, 404),
      ),
    )
    const wrapper = await mountReport()
    await flushPromises()

    expect(wrapper.find('.notice.error').text()).toBe('会话不存在')
    expect(wrapper.text()).not.toContain('数据缺失')
  })
})
