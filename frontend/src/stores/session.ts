import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { ApiError, api, streamAnswer } from '../api/client'
import type { SessionView } from '../api/types'

export interface Notice {
  kind: 'info' | 'error'
  text: string
}

export const useSessionStore = defineStore('session', () => {
  const view = ref<SessionView | null>(null)
  const streaming = ref('')
  const busy = ref(false)
  const notice = ref<Notice | null>(null)
  const unsupported = ref(false)

  const turns = computed(() => view.value?.turns ?? [])
  const mainCount = computed(() => turns.value.filter((turn) => turn.parent_turn_id == null).length)
  const canSend = computed(() => view.value?.state === 'questioning' && !busy.value)

  function handle(err: unknown): void {
    if (err instanceof ApiError) {
      unsupported.value = err.status === 501
      notice.value = {
        kind: 'error',
        text: err.status === 501 ? `该能力待实现（规格已就绪）：${err.message}` : err.message,
      }
      return
    }
    notice.value = { kind: 'error', text: err instanceof Error ? err.message : String(err) }
  }

  async function load(id: number): Promise<void> {
    try {
      view.value = await api<SessionView>(`/sessions/${id}`)
    } catch (err) {
      handle(err)
    }
  }

  async function start(): Promise<void> {
    busy.value = true
    notice.value = null
    try {
      view.value = await api<SessionView>('/sessions', {
        method: 'POST',
        body: JSON.stringify({ interview_type: 'technical', strategy: 'skill_first' }),
      })
    } catch (err) {
      handle(err)
    } finally {
      busy.value = false
    }
  }

  async function submit(answer: string): Promise<void> {
    const current = view.value
    if (!current || !canSend.value) return

    busy.value = true
    streaming.value = ''
    notice.value = null

    try {
      const result = await streamAnswer(current.id, answer, {
        onFeedback: (_delta, full) => {
          streaming.value = full
        },
        onError: (payload) => {
          notice.value = { kind: 'error', text: `${payload.code}：${payload.message}` }
        },
      })

      if (!result.done) {
        notice.value = { kind: 'error', text: '流已结束但未收到 done，请点击「重连」拉取最新状态' }
      }
      // 不在前端自行拼接会话状态：done 之后统一拉全量，口径只由后端决定
      await load(current.id)
    } catch (err) {
      handle(err)
    } finally {
      busy.value = false
      streaming.value = ''
    }
  }

  function reset(): void {
    view.value = null
    streaming.value = ''
    busy.value = false
    notice.value = null
    unsupported.value = false
  }

  return {
    view,
    turns,
    streaming,
    busy,
    notice,
    unsupported,
    mainCount,
    canSend,
    load,
    start,
    submit,
    reset,
  }
})
