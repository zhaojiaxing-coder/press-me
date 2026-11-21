// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import type { ProfileView as ProfileData } from '../api/types'
import ProfileView from './ProfileView.vue'

const imported: ProfileData = {
  id: 1,
  skills: ['Java', 'Redis'],
  projects: [
    { name: '校园跑腿', description: '任务平台', tech_stack: ['Java'], highlights: ['派单'] },
  ],
  education: { school: '示例大学', major: '软件工程', degree: '本科', graduation: '2026' },
  manually_edited: false,
  created_at: '2026-11-21T10:00:00',
}

function jsonResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => 'application/json' },
    json: async () => body,
  }
}

describe('ProfileView', () => {
  it('导入 PDF 后可校正 JSON：先定位错误，再 PATCH 并显示人工标记', async () => {
    let saved = imported
    const fetchMock = vi.fn(async (input: string, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/profiles/current')) {
        return jsonResponse(null, 204)
      }
      if (url.endsWith('/profiles') && init?.method === 'POST') {
        return jsonResponse(imported)
      }
      if (url.endsWith('/profiles/1') && init?.method === 'PATCH') {
        const patch = JSON.parse(String(init.body)) as { skills: string[] }
        saved = { ...imported, skills: patch.skills, manually_edited: true }
        return jsonResponse(saved)
      }
      throw new Error(`未预期的请求：${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    const wrapper = mount(ProfileView)
    await flushPromises()
    expect(wrapper.text()).toContain('通用题库模式')

    await wrapper.find('input[aria-label="PDF 本机路径"]').setValue('/tmp/resume.pdf')
    await buttonByText(wrapper, '导入并解析').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('画像 #1 已导入')
    expect(wrapper.text()).toContain('校园跑腿')

    await buttonByText(wrapper, '校正 JSON').trigger('click')
    const editor = wrapper.find('textarea[aria-label="画像 JSON"]')
    await editor.setValue('{"skills": [}')
    await buttonByText(wrapper, '校验并保存').trigger('click')

    expect(wrapper.find('[role="alert"]').text()).toContain('JSON 格式错误')
    expect(fetchMock).not.toHaveBeenCalledWith(
      expect.stringContaining('/profiles/1'),
      expect.objectContaining({ method: 'PATCH' }),
    )

    await editor.setValue('{"skills":["Java","Redis","Kafka"]}')
    await buttonByText(wrapper, '校验并保存').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('已人工校正')
    expect(wrapper.text()).toContain('Kafka')
    expect(wrapper.text()).toContain('历史报告快照不受影响')
    const patchCall = fetchMock.mock.calls.find(
      ([url, init]) => String(url).endsWith('/profiles/1') && init?.method === 'PATCH',
    )
    expect(patchCall).toBeDefined()
    expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({
      skills: ['Java', 'Redis', 'Kafka'],
    })
  })
})

function buttonByText(wrapper: ReturnType<typeof mount>, text: string) {
  const button = wrapper.findAll('button').find((item) => item.text().includes(text))
  if (!button) throw new Error(`未找到按钮：${text}`)
  return button
}
