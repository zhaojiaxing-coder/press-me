<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { ApiError, api } from '../api/client'
import { useResource } from '../composables/useResource'
import EmptyState from '../components/EmptyState.vue'
import type { BankStats, ImportResult, QuestionView } from '../api/types'

const { data: stats, error: statsError, refresh: refreshStats } = useResource<BankStats>(() =>
  api<BankStats>('/bank/stats'),
)
const { data: questions, error: listError, refresh: refreshList } = useResource<QuestionView[]>(() =>
  api<QuestionView[]>('/questions?limit=20'),
)

const channel = ref<'file' | 'url' | 'feishu'>('file')
const target = ref('')
const submitting = ref(false)
const importError = ref<string | null>(null)
const result = ref<ImportResult | null>(null)

const channelHint: Record<string, string> = {
  file: '本地 md / xml 路径',
  url: '题库页面地址（一次性抓取）',
  feishu: '飞书文件夹 token',
}

async function runImport(): Promise<void> {
  if (!target.value.trim() || submitting.value) return

  submitting.value = true
  importError.value = null
  result.value = null

  try {
    result.value = await api<ImportResult>('/bank/import', {
      method: 'POST',
      body: JSON.stringify({ channel: channel.value, target: target.value.trim() }),
    })
    await Promise.all([refreshStats(), refreshList()])
  } catch (err) {
    importError.value = err instanceof ApiError ? err.message : String(err)
  } finally {
    submitting.value = false
  }
}

async function toggleExcluded(item: QuestionView): Promise<void> {
  try {
    const updated = await api<QuestionView>(`/questions/${item.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ excluded: !item.excluded }),
    })
    item.excluded = updated.excluded
    await refreshStats()
  } catch (err) {
    importError.value = err instanceof ApiError ? err.message : String(err)
  }
}

onMounted(() => {
  void refreshStats()
  void refreshList()
})
</script>

<template>
  <div class="page">
    <div class="page-head">
      <span class="title">题库</span>
      <span class="subtitle">三通道导入、排除标记与统计</span>
    </div>

    <div v-if="statsError" class="notice error">{{ statsError }}</div>

    <div class="grid">
      <div class="stat">
        <div class="stat-value">{{ stats?.total ?? '—' }}</div>
        <div class="stat-label">题目总数</div>
      </div>
      <div class="stat">
        <div class="stat-value">{{ stats?.embedded ?? '—' }}</div>
        <div class="stat-label">已嵌入</div>
      </div>
      <div class="stat">
        <div class="stat-value">{{ stats?.excluded ?? '—' }}</div>
        <div class="stat-label">已排除</div>
      </div>
      <div class="stat">
        <div class="stat-value">{{ stats?.by_topic.length ?? '—' }}</div>
        <div class="stat-label">专题数</div>
      </div>
    </div>

    <div class="card">
      <div class="card-title">导入</div>
      <div class="row">
        <select
          v-model="channel"
          style="padding: 7px 10px; border: 1px solid var(--line); border-radius: 8px; background: #fff"
        >
          <option value="file">本地文件</option>
          <option value="url">外部 URL</option>
          <option value="feishu">飞书文件夹</option>
        </select>
        <input
          v-model="target"
          :placeholder="channelHint[channel]"
          style="flex: 1; min-width: 260px; padding: 7px 10px; border: 1px solid var(--line); border-radius: 8px"
          @keydown.enter="runImport"
        />
        <button class="btn primary" :disabled="submitting || !target.trim()" @click="runImport">
          {{ submitting ? '导入中…' : '开始导入' }}
        </button>
      </div>

      <p class="muted" style="margin-top: 10px; font-size: 12px">
        单条失败不阻塞整批：成功条目入库，失败原因逐条返回（question-bank 规格「HTTP 接口」）。
      </p>

      <div v-if="importError" class="notice error" style="margin-top: 10px">{{ importError }}</div>
      <div v-if="result" class="notice info" style="margin-top: 10px">
        新增 {{ result.added }} · 跳过 {{ result.skipped }} · 失败 {{ result.failed.length }}
        <ul v-if="result.failed.length" style="margin: 6px 0 0 18px">
          <li v-for="item in result.failed" :key="item.target">
            <span class="mono">{{ item.target }}</span>：{{ item.reason }}
          </li>
        </ul>
      </div>
    </div>

    <div v-if="listError" class="notice error" style="margin-top: 14px">{{ listError }}</div>

    <EmptyState
      v-if="!questions || questions.length === 0"
      title="题库还没有题目"
      hint="执行 make setup 会灌入 20 条示例题；接入真实语料后，这里按专题与来源列出题目，并可切换排除标记。"
    />

    <div v-else class="card">
      <div class="card-title">最近题目（{{ questions.length }}）</div>
      <table class="table">
        <thead>
          <tr>
            <th>标题</th>
            <th>专题</th>
            <th>难度</th>
            <th>来源</th>
            <th>状态</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in questions" :key="item.id">
            <td>{{ item.title }}</td>
            <td>{{ item.topic }}</td>
            <td>{{ item.difficulty }}</td>
            <td class="mono muted">{{ item.source }}</td>
            <td>
              <span v-if="item.excluded" class="tag bad">已排除</span>
              <span v-else-if="item.embedded" class="tag strong">已嵌入</span>
              <span v-else class="tag">仅 BM25</span>
            </td>
            <td style="text-align: right">
              <button class="btn ghost" @click="toggleExcluded(item)">
                {{ item.excluded ? '恢复' : '排除' }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
