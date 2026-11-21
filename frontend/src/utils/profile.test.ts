import { describe, expect, it } from 'vitest'

import type { ProfileView } from '../api/types'
import { editableProfile, parseProfilePatch } from './profile'

const profile: ProfileView = {
  id: 7,
  skills: ['Java'],
  projects: [{ name: '跑腿', description: '校园项目', tech_stack: ['Java'], highlights: [] }],
  education: { school: '示例大学', major: '软件工程', degree: '本科', graduation: '2026' },
  manually_edited: false,
  created_at: '2026-11-21T00:00:00',
}

describe('editableProfile', () => {
  it('只暴露三个可编辑字段', () => {
    const value = JSON.parse(editableProfile(profile)) as Record<string, unknown>

    expect(Object.keys(value)).toEqual(['skills', 'projects', 'education'])
    expect(value).not.toHaveProperty('id')
    expect(value).not.toHaveProperty('raw_text')
    expect(value).not.toHaveProperty('manually_edited')
  })
})

describe('parseProfilePatch', () => {
  it('接受合法 PATCH 并补齐项目可选字段', () => {
    const result = parseProfilePatch('{"projects":[{"name":"CLI"}]}')

    expect(result).toEqual({
      ok: true,
      value: { projects: [{ name: 'CLI', description: '', tech_stack: [], highlights: [] }] },
    })
  })

  it('报告 JSON 语法错误', () => {
    const result = parseProfilePatch('{"skills": [')

    expect(result.ok).toBe(false)
    if (!result.ok) expect(result.error).toContain('JSON 格式错误')
  })

  it('拒绝数组根节点与空 PATCH', () => {
    const array = parseProfilePatch('[]')
    const empty = parseProfilePatch('{}')

    expect(array).toEqual({ ok: false, error: '根节点 必须是对象' })
    expect(empty).toEqual({
      ok: false,
      error: '根节点 至少需要 skills、projects、education 之一',
    })
  })

  it('拒绝把只读或隐私字段混入 PATCH', () => {
    const result = parseProfilePatch('{"raw_text":"简历原文"}')

    expect(result).toEqual({ ok: false, error: 'raw_text 不是可编辑字段' })
  })

  it('定位项目名与数组元素错误', () => {
    const name = parseProfilePatch('{"projects":[{"name":""}]}')
    const skill = parseProfilePatch('{"skills":["Java", 3]}')

    expect(name).toEqual({ ok: false, error: 'projects[0].name 必须是非空字符串' })
    expect(skill).toEqual({ ok: false, error: 'skills[1] 必须是非空字符串' })
  })

  it('定位教育字段并拒绝显式 null', () => {
    const education = parseProfilePatch('{"education":{"school":3}}')
    const unknown = parseProfilePatch('{"education":{"raw":"x"}}')
    const nullValue = parseProfilePatch('{"skills":null}')

    expect(education).toEqual({ ok: false, error: 'education.school 必须是字符串' })
    expect(unknown).toEqual({ ok: false, error: 'education.raw 不是可编辑字段' })
    expect(nullValue).toEqual({ ok: false, error: 'skills 必须是字符串数组' })
  })
})
