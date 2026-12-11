<script setup lang="ts">
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'

import { api } from '../api/client'
import { useResource } from '../composables/useResource'
import EmptyState from '../components/EmptyState.vue'
import type { SessionSummary } from '../api/types'

const router = useRouter()
const { data: sessions, loading, error, refresh } = useResource<SessionSummary[]>(() =>
  api<SessionSummary[]>('/sessions'),
)

const stateLabel: Record<string, string> = {
  created: '待开始',
  questioning: '面试中',
  finished: '已结束',
  reported: '已出报告',
}

onMounted(() => void refresh())
</script>

<template>
  <div class="page">
    <div class="page-head">
      <span class="title">会话</span>
      <span class="subtitle">历史面试与恢复入口</span>
      <span class="spacer" />
      <button class="btn" :disabled="loading" @click="refresh()">
        {{ loading ? '刷新中…' : '刷新' }}
      </button>
    </div>

    <div v-if="error" class="notice error">{{ error }}</div>

    <EmptyState
      v-if="!sessions || sessions.length === 0"
      title="尚无面试记录"
      hint="启动一场面试后，这里会列出会话编号、状态与主问题数，可跳转报告或恢复未完成的会话。"
    >
      <button class="btn primary" @click="router.push('/')">去面试</button>
    </EmptyState>

    <div v-else class="card">
      <table class="table">
        <thead>
          <tr>
            <th>会话</th>
            <th>状态</th>
            <th>类型</th>
            <th>主问题</th>
            <th>创建时间</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in sessions" :key="item.id">
            <td class="mono">#{{ item.id }}</td>
            <td>
              {{ stateLabel[item.state] ?? item.state }}
              <span v-if="item.stale" class="tag">已搁置</span>
            </td>
            <td>{{ item.interview_type }}</td>
            <td class="mono">{{ item.main_question_count }}</td>
            <td class="muted">{{ item.created_at }}</td>
            <td style="text-align: right">
              <button
                v-if="item.state === 'questioning'"
                class="btn ghost"
                @click="router.push({ path: '/', query: { session: item.id } })"
              >
                继续
              </button>
              <button class="btn ghost" @click="router.push(`/report/${item.id}`)">报告</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
