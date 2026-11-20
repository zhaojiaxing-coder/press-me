<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

type Health = 'checking' | 'ok' | 'down'

const health = ref<Health>('checking')
const route = useRoute()

const nav = [
  { to: '/', label: '面试' },
  { to: '/sessions', label: '会话' },
  { to: '/report', label: '报告' },
  { to: '/bank', label: '题库' },
  { to: '/profile', label: '画像' },
]

const healthText: Record<Health, string> = {
  checking: '检查后端…',
  ok: '后端已连接',
  down: '后端未连接',
}

onMounted(async () => {
  try {
    const res = await fetch('/api/health')
    health.value = res.ok ? 'ok' : 'down'
  } catch {
    health.value = 'down'
  }
})
</script>

<template>
  <div class="app">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-name">press-me</span>
        <span class="brand-sub">AI 模拟面试官</span>
      </div>

      <nav class="nav">
        <RouterLink v-for="item in nav" :key="item.to" :to="item.to">{{ item.label }}</RouterLink>
      </nav>

      <div class="sidebar-foot">
        <span class="status">
          <span class="dot" :class="health" />
          {{ healthText[health] }}
        </span>
        <span>规格阶段 · v0.1.0</span>
      </div>
    </aside>

    <main class="main">
      <RouterView :key="route.path" />
    </main>
  </div>
</template>
