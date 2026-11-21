import type { EducationView, ProfilePatch, ProfileView, ProjectItem } from '../api/types'

export type ProfileParseResult =
  | { ok: true; value: ProfilePatch }
  | { ok: false; error: string }

class SchemaError extends Error {}

/** 把当前画像裁成可编辑字段，raw_text/id 等只读字段不进入编辑器。 */
export function editableProfile(profile: ProfileView): string {
  return JSON.stringify(
    {
      skills: profile.skills,
      projects: profile.projects,
      education: profile.education,
    },
    null,
    2,
  )
}

/** JSON 语法 + ProfilePatch schema 校验；错误路径与后端字段保持一致。 */
export function parseProfilePatch(text: string): ProfileParseResult {
  let raw: unknown
  try {
    raw = JSON.parse(text) as unknown
  } catch (error) {
    return { ok: false, error: `JSON 格式错误：${errorMessage(error)}` }
  }

  try {
    return { ok: true, value: validatePatch(raw) }
  } catch (error) {
    return { ok: false, error: errorMessage(error) }
  }
}

function validatePatch(raw: unknown): ProfilePatch {
  const root = record(raw, '根节点')
  assertKeys(root, ['skills', 'projects', 'education'], '根节点')
  if (!['skills', 'projects', 'education'].some((key) => key in root)) {
    throw new SchemaError('根节点 至少需要 skills、projects、education 之一')
  }

  const patch: ProfilePatch = {}
  if ('skills' in root) patch.skills = stringList(root.skills, 'skills', true)
  if ('projects' in root) {
    if (!Array.isArray(root.projects)) throw new SchemaError('projects 必须是数组')
    patch.projects = root.projects.map((item, index) => project(item, `projects[${index}]`))
  }
  if ('education' in root) patch.education = education(root.education, 'education')
  return patch
}

function project(raw: unknown, path: string): ProjectItem {
  const value = record(raw, path)
  assertKeys(value, ['name', 'description', 'tech_stack', 'highlights'], path)
  if (typeof value.name !== 'string' || !value.name.trim()) {
    throw new SchemaError(`${path}.name 必须是非空字符串`)
  }
  return {
    name: value.name.trim(),
    description: optionalString(value.description, `${path}.description`),
    tech_stack:
      'tech_stack' in value ? stringList(value.tech_stack, `${path}.tech_stack`, true) : [],
    highlights:
      'highlights' in value ? stringList(value.highlights, `${path}.highlights`, true) : [],
  }
}

function education(raw: unknown, path: string): EducationView {
  const value = record(raw, path)
  const keys = ['school', 'major', 'degree', 'graduation']
  assertKeys(value, keys, path)
  return Object.fromEntries(
    keys
      .filter((key) => key in value)
      .map((key) => [key, optionalString(value[key], `${path}.${key}`)]),
  )
}

function stringList(raw: unknown, path: string, nonEmpty: boolean): string[] {
  if (!Array.isArray(raw)) throw new SchemaError(`${path} 必须是字符串数组`)
  return raw.map((item, index) => {
    if (typeof item !== 'string' || (nonEmpty && !item.trim())) {
      const requirement = nonEmpty ? '非空字符串' : '字符串'
      throw new SchemaError(`${path}[${index}] 必须是${requirement}`)
    }
    return item.trim()
  })
}

function optionalString(raw: unknown, path: string): string {
  if (raw === undefined) return ''
  if (typeof raw !== 'string') throw new SchemaError(`${path} 必须是字符串`)
  return raw.trim()
}

function record(raw: unknown, path: string): Record<string, unknown> {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) {
    throw new SchemaError(`${path} 必须是对象`)
  }
  return raw as Record<string, unknown>
}

function assertKeys(value: Record<string, unknown>, allowed: string[], path: string): void {
  const unknown = Object.keys(value).find((key) => !allowed.includes(key))
  if (unknown) {
    const prefix = path === '根节点' ? '' : `${path}.`
    throw new SchemaError(`${prefix}${unknown} 不是可编辑字段`)
  }
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
