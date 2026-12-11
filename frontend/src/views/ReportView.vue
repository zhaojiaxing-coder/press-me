<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import * as echarts from 'echarts/core'
import { RadarChart } from 'echarts/charts'
import { CanvasRenderer } from 'echarts/renderers'
import type { ECharts } from 'echarts/core'

import { ApiError, api } from '../api/client'
import { useResource } from '../composables/useResource'
import EmptyState from '../components/EmptyState.vue'
import type { MetaView, ReportView } from '../api/types'

const route = useRoute()
const fromRoute = Number(route.params.id)
const sessionId = ref<number | null>(Number.isFinite(fromRoute) && fromRoute > 0 ? fromRoute : null)
const manualId = ref(sessionId.value ? String(sessionId.value) : '')
const chartEl = ref<HTMLElement | null>(null)
echarts.use([RadarChart, CanvasRenderer])

let chart: ECharts | null = null

// 分制由后端下发（rubric 可配置），前端只做兜底，不硬编码 5
const scaleMax = ref(5)
void api<MetaView>('/meta')
  .then((meta) => {
    scaleMax.value = meta.rubric.scale_max
  })
  .catch(() => {
    /* meta 不可用时仅影响雷达外圈刻度，不影响分数本身 */
  })

const { data: report, loading, error, status, refresh } = useResource<ReportView>(() => {
  const id = sessionId.value
  if (!id) return Promise.reject(new Error('缺少会话 id：填入会话编号后加载'))
  return api<ReportView & { state?: string }>(`/sessions/${id}/report`).then((data) => {
    // 202 是「生成中」而不是报告正文：转成 ApiError，交给 useResource 的 status 分支
    if (data.state === 'generating') throw new ApiError(202, '报告生成中')
    return data as ReportView
  })
})

async function draw(view: ReportView): Promise<void> {
  if (view.dimensions.length === 0) return
  await nextTick()
  if (!chartEl.value) return

  chart ??= echarts.init(chartEl.value)
  chart.setOption({
    radar: {
      indicator: view.dimensions.map((dim) => ({ name: dim.display, max: scaleMax.value })),
      radius: '64%',
      axisName: { color: '#6b6862', fontSize: 11 },
      splitLine: { lineStyle: { color: '#e3e0d8' } },
      axisLine: { lineStyle: { color: '#e3e0d8' } },
      splitArea: { areaStyle: { color: ['#ffffff', '#faf9f6'] } },
    },
    series: [
      {
        type: 'radar',
        symbolSize: 4,
        data: [{ value: view.dimensions.map((dim) => dim.mean) }],
        lineStyle: { color: '#993c1d', width: 1.5 },
        itemStyle: { color: '#993c1d' },
        areaStyle: { color: 'rgba(153, 60, 29, 0.14)' },
      },
    ],
  })
  chart.resize()
}

watch(report, (value) => {
  if (value) void draw(value)
})

// meta 可能晚于报告到达：分制变化必须触发重绘，否则雷达仍按旧上限画
watch(scaleMax, () => {
  const view = report.value
  if (view) void draw(view)
})

function load(): void {
  const parsed = Number(manualId.value)
  sessionId.value = Number.isFinite(parsed) && parsed > 0 ? parsed : null
  void refresh()
}

// 从会话列表或深链进入时必须直接拉取，不能等用户再点一次「加载报告」
onMounted(() => {
  if (sessionId.value) void refresh()
})

onBeforeUnmount(() => {
  chart?.dispose()
  chart = null
})
</script>

<template>
  <div class="page">
    <div class="page-head">
      <span class="title">报告</span>
      <span class="subtitle">维度均分、专题强弱项、逐轮回看</span>
    </div>

    <div class="card">
      <div class="row">
        <label class="muted" for="session-id">会话编号</label>
        <input
          id="session-id"
          v-model="manualId"
          class="mono"
          style="width: 110px; padding: 6px 9px; border: 1px solid var(--line); border-radius: 7px"
          placeholder="如 1"
          @keydown.enter="load"
        />
        <button class="btn" :disabled="loading" @click="load">
          {{ loading ? '加载中…' : '加载报告' }}
        </button>
      </div>
    </div>

    <div v-if="status === 202" class="notice" style="margin-top: 14px">
      报告生成中，请稍候刷新。
    </div>
    <div v-else-if="status === 404" class="notice" style="margin-top: 14px">
      报告尚未生成：完成一场面试后自动生成。
    </div>
    <div
      v-else-if="error"
      class="notice error"
      style="margin-top: 14px"
    >{{ error }}</div>

    <EmptyState
      v-if="!report"
      title="暂无报告"
      hint="报告在会话结束后自动生成（见 report 规格）。均分不含评估失败轮，前端不重算任何口径。"
    />

    <template v-else>
      <div class="grid" style="margin-top: 14px">
        <div class="stat">
          <div class="stat-value">{{ report.total.toFixed(2) }}</div>
          <div class="stat-label">总分（维度加权平均）</div>
        </div>
        <div v-for="dim in report.dimensions" :key="dim.key" class="stat">
          <div class="stat-value">{{ dim.mean.toFixed(2) }}</div>
          <div class="stat-label">{{ dim.display }} · 权重 {{ dim.weight }}</div>
        </div>
        <div class="stat">
          <div class="stat-value">{{ report.coverage.asked }}</div>
          <div class="stat-label">
            覆盖主问题{{ report.coverage.exhausted ? '（题库覆盖不足）' : '' }}
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-title">维度雷达</div>
        <div ref="chartEl" class="chart" />
      </div>

      <div class="card">
        <div class="card-title">专题强弱项</div>
        <table class="table">
          <thead>
            <tr>
              <th>专题</th>
              <th>有效轮次</th>
              <th>各维度均分</th>
              <th>弱项 / 样本不足</th>
              <th>强项</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="topic in report.topics" :key="topic.topic">
              <td>{{ topic.topic }}</td>
              <td class="mono">{{ topic.samples }}</td>
              <td class="mono">
                {{ Object.entries(topic.dimensions).map(([k, v]) => `${k} ${v}`).join(' · ') }}
              </td>
              <td>
                <span v-for="item in topic.weak" :key="item" class="tag weak" style="margin-right: 4px">
                  {{ item }}
                </span>
                <span v-if="topic.insufficient.length" class="muted" style="font-size: 12px">
                  样本不足：{{ topic.insufficient.join('、') }}
                </span>
              </td>
              <td>
                <span v-for="item in topic.strong" :key="item" class="tag strong" style="margin-right: 4px">
                  {{ item }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <div class="card-title">逐轮摘要</div>
        <table class="table">
          <thead>
            <tr>
              <th>轮次</th>
              <th>题目</th>
              <th>决策</th>
              <th>分数</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="turn in report.turns" :key="turn.turn_index">
              <td class="mono">{{ turn.turn_index }}</td>
              <td>{{ turn.question }}</td>
              <td>{{ turn.decision ?? '—' }}</td>
              <td class="mono">
                {{ turn.scores ? Object.entries(turn.scores).map(([k, v]) => `${k} ${v}`).join(' · ') : '—' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <div class="card-title">面试官综合评语</div>
        <p v-if="report.comments" style="white-space: pre-wrap">{{ report.comments }}</p>
        <p v-else class="muted">无</p>
        <p class="muted" style="margin-top: 10px; font-size: 12px">
          均分不含评估失败轮；打分上限 {{ scaleMax }} 分，权重与阈值取自后端 rubric 配置。
        </p>
      </div>

      <div class="card">
        <div class="card-title">改进建议</div>
        <div v-if="report.suggestions.length === 0" class="muted">无</div>
        <ol v-else style="padding-left: 20px">
          <li v-for="(item, index) in report.suggestions" :key="index">
            {{ item.text }}
            <span v-if="item.turn_index" class="muted">（第 {{ item.turn_index }} 轮）</span>
          </li>
        </ol>
      </div>

      <div v-if="report.missing_turns.length" class="card">
        <div class="card-title">数据缺失</div>
        <p class="muted">第 {{ report.missing_turns.join('、') }} 轮评估缺失，未计入均分。</p>
      </div>

      <p v-if="report.tokens" class="muted" style="margin-top: 12px; font-size: 12px">
        本场 token：输入 {{ report.tokens.input }} · 输出 {{ report.tokens.output }}
        <span v-if="report.tokens.estimated_turns.length">
          （第 {{ report.tokens.estimated_turns.join('、') }} 轮为估算）
        </span>
      </p>
    </template>
  </div>
</template>
