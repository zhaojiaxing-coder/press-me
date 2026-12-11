<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import Bubble from '../components/Bubble.vue'
import EmptyState from '../components/EmptyState.vue'
import { api } from '../api/client'
import type { MetaView } from '../api/types'
import { useSessionStore } from '../stores/session'
import { isSendEnabled, shouldSubmitOnEnter } from '../utils/composer'

/** 单条回答上限由后端下发（/api/meta），前端不硬编码。 */
const maxAnswerChars = ref(8000)

const store = useSessionStore()
const route = useRoute()
const answer = ref('')
const composing = ref(false)
const scroller = ref<HTMLElement | null>(null)
const textarea = ref<HTMLTextAreaElement | null>(null)
const pinned = ref(true)

const remaining = computed(() => maxAnswerChars.value - answer.value.length)
const canSubmit = computed(() =>
  isSendEnabled({
    text: answer.value,
    busy: store.busy,
    sessionState: store.view?.state ?? 'created',
    remaining: remaining.value,
  }),
)

const stateLabel = computed(
  () =>
    ({ created: '待开始', questioning: '面试中', finished: '已结束', reported: '已出报告' })[
      store.view?.state ?? 'created'
    ],
)

const decisionLabel: Record<string, string> = {
  follow_up: '追问',
  next_question: '换题',
  finish: '收尾',
}

function onKeydown(event: KeyboardEvent): void {
  // 判定逻辑抽在 utils/composer（含 Safari 的 keyCode=229 时序），此处只做绑定
  const submit = shouldSubmitOnEnter(
    {
      key: event.key,
      shiftKey: event.shiftKey,
      isComposing: event.isComposing,
      keyCode: event.keyCode,
    },
    composing.value,
  )
  if (!submit) return
  event.preventDefault()
  void send()
}

async function send(): Promise<void> {
  if (!canSubmit.value) return
  const text = answer.value.trim()
  answer.value = ''
  await store.submit(text)
  await scrollToBottom(true)
}

function onScroll(): void {
  const el = scroller.value
  if (!el) return
  pinned.value = el.scrollHeight - el.scrollTop - el.clientHeight < 80
}

async function scrollToBottom(force = false): Promise<void> {
  if (!force && !pinned.value) return
  await nextTick()
  const el = scroller.value
  if (!el) return
  el.scrollTop = el.scrollHeight
  pinned.value = true
}

function reconnect(): void {
  const id = store.view?.id
  if (id) void store.load(id)
}

watch(
  () => [store.turns.length, store.streaming],
  () => void scrollToBottom(),
)

onMounted(() => {
  void scrollToBottom(true)
  textarea.value?.focus()

  // 会话列表「继续」入口：按 query 恢复未完成的面试
  const fromQuery = Number(route.query.session)
  if (Number.isFinite(fromQuery) && fromQuery > 0) void store.load(fromQuery)

  void api<MetaView>('/meta')
    .then((meta) => {
      maxAnswerChars.value = meta.max_answer_chars
    })
    .catch(() => {
      /* meta 不可用时保留 8000 默认值，后端仍会校验 */
    })
})
</script>

<template>
  <div ref="scroller" class="page" @scroll="onScroll">
    <div class="page-head">
      <span class="title">面试</span>
      <span v-if="store.view" class="subtitle">
        会话 #{{ store.view.id }} · {{ stateLabel }} · 主问题 {{ store.mainCount }}
      </span>
      <span class="spacer" />
      <button v-if="store.view" class="btn ghost" :disabled="store.busy" @click="reconnect">重连</button>
      <button v-if="store.view" class="btn ghost" @click="store.reset()">重置</button>
    </div>

    <div v-if="store.notice" class="notice" :class="store.notice.kind">{{ store.notice.text }}</div>

    <EmptyState
      v-if="!store.view"
      title="还没有进行中的面试"
      hint="启动一场技术面：出题锚定题库与画像，回答后按 rubric 评估并决定追问或换题。"
    >
      <button class="btn primary" :disabled="store.busy" @click="store.start()">
        {{ store.busy ? '启动中…' : '开始面试' }}
      </button>
    </EmptyState>

    <template v-else>
      <div class="thread">
        <template v-for="turn in store.turns" :key="turn.turn_index">
          <Bubble
            role="interviewer"
            :followup="turn.parent_turn_id != null"
            :meta="`第 ${turn.turn_index} 轮`"
          >
            <template #tags>
              <span v-if="turn.parent_turn_id != null" class="tag">追问</span>
              <span v-if="turn.decision" class="tag">{{ decisionLabel[turn.decision] ?? turn.decision }}</span>
              <span v-if="turn.evaluation_failed" class="tag bad">评估缺失</span>
            </template>
            {{ turn.question_text }}
          </Bubble>

          <Bubble v-if="turn.answer_text" role="candidate">{{ turn.answer_text }}</Bubble>

          <Bubble v-if="turn.feedback" role="interviewer" meta="当轮反馈">{{ turn.feedback }}</Bubble>
        </template>

        <Bubble v-if="store.streaming" role="interviewer" meta="评估中">
          {{ store.streaming }}<span class="caret" />
        </Bubble>
        <Bubble v-else-if="store.busy" role="interviewer" meta="评估中">
          <span class="muted">面试官正在评估这一轮…</span>
        </Bubble>
      </div>

      <button
        v-if="!pinned"
        class="btn"
        style="position: sticky; bottom: 12px; margin-left: auto; display: block"
        @click="scrollToBottom(true)"
      >
        回到最新
      </button>
    </template>
  </div>

  <div v-if="store.view" class="composer">
    <div class="composer-inner">
      <textarea
        ref="textarea"
        v-model="answer"
        :maxlength="maxAnswerChars"
        :disabled="!store.canSend"
        placeholder="Enter 发送 · Shift+Enter 换行（输入法选字时的回车不会误发）"
        @keydown="onKeydown"
        @compositionstart="composing = true"
        @compositionend="composing = false"
      />
      <button class="btn primary" :disabled="!canSubmit" @click="send">
        {{ store.busy ? '评估中…' : '发送' }}
      </button>
    </div>
    <div class="composer-meta">
      <span>剩余 {{ remaining }} 字</span>
      <span v-if="store.view.state !== 'questioning'">会话已结束，无法继续作答</span>
      <span v-else>Enter 发送 · Shift+Enter 换行</span>
    </div>
  </div>
</template>
