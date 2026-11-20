<script setup lang="ts">
withDefaults(
  defineProps<{
    role: 'interviewer' | 'candidate'
    meta?: string
    followup?: boolean
  }>(),
  { meta: '', followup: false },
)
</script>

<template>
  <div class="bubble" :class="{ candidate: role === 'candidate', followup }">
    <div class="bubble-head">
      <span>{{ role === 'candidate' ? '你' : '面试官' }}</span>
      <span v-if="meta">{{ meta }}</span>
      <slot name="tags" />
    </div>
    <div class="bubble-text"><slot /></div>
  </div>
</template>
