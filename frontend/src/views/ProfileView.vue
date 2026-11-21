<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { ApiError, api } from '../api/client'
import { useResource } from '../composables/useResource'
import EmptyState from '../components/EmptyState.vue'
import type { ProfileView } from '../api/types'
import { editableProfile, parseProfilePatch } from '../utils/profile'

const { data: profile, loading, error, refresh } = useResource<ProfileView | undefined>(() =>
  api<ProfileView | undefined>('/profiles/current'),
)

const importPath = ref('')
const importBusy = ref(false)
const saveBusy = ref(false)
const editing = ref(false)
const editorText = ref('')
const actionError = ref<string | null>(null)
const editError = ref<string | null>(null)
const notice = ref<string | null>(null)

onMounted(() => void refresh())

async function importProfile(): Promise<void> {
  const path = importPath.value.trim()
  if (!path || importBusy.value) return

  importBusy.value = true
  actionError.value = null
  notice.value = null
  try {
    const imported = await api<ProfileView>('/profiles', {
      method: 'POST',
      body: JSON.stringify({ path }),
    })
    profile.value = imported
    editing.value = false
    notice.value = `画像 #${imported.id} 已导入，请核对技能与项目；解析不准时可校正 JSON。`
  } catch (err) {
    actionError.value = messageOf(err)
  } finally {
    importBusy.value = false
  }
}

function startEdit(): void {
  if (!profile.value) return
  editorText.value = editableProfile(profile.value)
  editError.value = null
  actionError.value = null
  notice.value = null
  editing.value = true
}

function cancelEdit(): void {
  editing.value = false
  editError.value = null
}

async function saveEdit(): Promise<void> {
  const current = profile.value
  if (!current || saveBusy.value) return

  const parsed = parseProfilePatch(editorText.value)
  if (!parsed.ok) {
    editError.value = parsed.error
    return
  }

  saveBusy.value = true
  editError.value = null
  actionError.value = null
  try {
    const saved = await api<ProfileView>(`/profiles/${current.id}`, {
      method: 'PATCH',
      body: JSON.stringify(parsed.value),
    })
    profile.value = saved
    editing.value = false
    notice.value = `画像 #${saved.id} 已原地校正；历史报告快照不受影响。`
  } catch (err) {
    actionError.value = messageOf(err)
  } finally {
    saveBusy.value = false
  }
}

function messageOf(err: unknown): string {
  return err instanceof ApiError || err instanceof Error ? err.message : String(err)
}
</script>

<template>
  <div class="page">
    <div class="page-head">
      <span class="title">画像</span>
      <span class="subtitle">本地简历解析与人工校正</span>
      <span class="spacer" />
      <button class="btn" :disabled="loading" @click="refresh()">
        {{ loading ? '刷新中…' : '刷新' }}
      </button>
    </div>

    <div v-if="error" class="notice error">{{ error }}</div>
    <div v-if="actionError" class="notice error" role="alert">{{ actionError }}</div>
    <div v-if="notice" class="notice info" role="status">{{ notice }}</div>

    <div class="card">
      <div class="card-title">导入 PDF 简历</div>
      <div class="row">
        <input
          v-model="importPath"
          class="field-input"
          type="text"
          aria-label="PDF 本机路径"
          placeholder="/absolute/path/resume.pdf"
          :disabled="importBusy"
          @keydown.enter="importProfile"
        />
        <button
          class="btn primary"
          :disabled="importBusy || !importPath.trim()"
          @click="importProfile"
        >
          {{ importBusy ? '解析中…' : '导入并解析' }}
        </button>
      </div>
      <p class="muted field-hint">
        填写运行 press-me 的本机文件路径。PDF 只在本地提取文本，不发送给 LLM 或嵌入服务；扫描件会明确报 422。
      </p>
    </div>

    <EmptyState
      v-if="!profile && !loading"
      title="没有画像：通用题库模式"
      hint="未导入简历时，面试只出题库题、不生成项目深挖题。导入 PDF 后此处显示技能与项目结构，可人工校正。"
    />

    <template v-if="profile">
      <div class="card">
        <div class="row">
          <span class="card-title" style="margin: 0">技能</span>
          <span v-if="profile.manually_edited" class="tag strong">已人工校正</span>
          <span class="spacer" />
          <span class="muted mono">#{{ profile.id }}</span>
          <button v-if="!editing" class="btn ghost" @click="startEdit">校正 JSON</button>
        </div>
        <div class="row" style="margin-top: 10px">
          <span v-for="skill in profile.skills" :key="skill" class="tag">{{ skill }}</span>
          <span v-if="profile.skills.length === 0" class="muted">未解析出技能</span>
        </div>
      </div>

      <div v-if="editing" class="card">
        <div class="card-title">JSON 原地校正</div>
        <textarea
          v-model="editorText"
          class="json-editor"
          aria-label="画像 JSON"
          rows="20"
          spellcheck="false"
          :disabled="saveBusy"
          @input="editError = null"
        />
        <div v-if="editError" class="notice error json-error" role="alert">
          {{ editError }}
        </div>
        <div class="row">
          <button class="btn primary" :disabled="saveBusy" @click="saveEdit">
            {{ saveBusy ? '保存中…' : '校验并保存' }}
          </button>
          <button class="btn" :disabled="saveBusy" @click="cancelEdit">取消</button>
          <span class="muted field-hint">只允许 skills、projects、education；错误会定位到具体字段。</span>
        </div>
      </div>

      <template v-else>
        <div v-for="(project, index) in profile.projects" :key="`${index}-${project.name}`" class="card">
          <div class="card-title">{{ project.name }}</div>
          <p>{{ project.description || '—' }}</p>
          <div class="row" style="margin-top: 10px">
            <span v-for="tech in project.tech_stack" :key="tech" class="tag">{{ tech }}</span>
          </div>
          <ul v-if="project.highlights.length" style="margin: 10px 0 0 18px">
            <li v-for="(item, itemIndex) in project.highlights" :key="itemIndex">{{ item }}</li>
          </ul>
        </div>

        <div class="card">
          <div class="card-title">教育</div>
          <p class="muted">
            {{ profile.education.school || '—' }} · {{ profile.education.major || '—' }} ·
            {{ profile.education.degree || '—' }} · {{ profile.education.graduation || '—' }}
          </p>
        </div>
      </template>

      <p class="muted" style="margin-top: 12px; font-size: 12px">
        简历原文只留本地库，不出现在任何接口响应里；校正为原地覆盖，历史报告因持有生成时快照而不受影响。
      </p>
    </template>
  </div>
</template>
