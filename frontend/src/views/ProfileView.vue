<script setup lang="ts">
import { onMounted } from 'vue'

import { api } from '../api/client'
import { useResource } from '../composables/useResource'
import EmptyState from '../components/EmptyState.vue'
import type { ProfileView } from '../api/types'

const { data: profile, loading, error, refresh } = useResource<ProfileView | undefined>(() =>
  api<ProfileView | undefined>('/profiles/current'),
)

onMounted(() => void refresh())
</script>

<template>
  <div class="page">
    <div class="page-head">
      <span class="title">画像</span>
      <span class="subtitle">简历解析结果与人工校正</span>
      <span class="spacer" />
      <button class="btn" :disabled="loading" @click="refresh()">
        {{ loading ? '刷新中…' : '刷新' }}
      </button>
    </div>

    <div v-if="error" class="notice error">{{ error }}</div>

    <EmptyState
      v-if="!profile"
      title="没有画像：通用题库模式"
      hint="未导入简历时，面试只出题库题、不生成项目深挖题（resume-profile 规格「画像缺失时的降级」）。导入 PDF 后此处显示技能与项目结构，可人工校正。"
    />

    <template v-else>
      <div class="card">
        <div class="row">
          <span class="card-title" style="margin: 0">技能</span>
          <span v-if="profile.manually_edited" class="tag">已人工校正</span>
          <span class="spacer" />
          <span class="muted mono">#{{ profile.id }}</span>
        </div>
        <div class="row" style="margin-top: 10px">
          <span v-for="skill in profile.skills" :key="skill" class="tag">{{ skill }}</span>
          <span v-if="profile.skills.length === 0" class="muted">未解析出技能</span>
        </div>
      </div>

      <div v-for="project in profile.projects" :key="project.name" class="card">
        <div class="card-title">{{ project.name }}</div>
        <p>{{ project.description }}</p>
        <div class="row" style="margin-top: 10px">
          <span v-for="tech in project.tech_stack" :key="tech" class="tag">{{ tech }}</span>
        </div>
        <ul v-if="project.highlights.length" style="margin: 10px 0 0 18px">
          <li v-for="item in project.highlights" :key="item">{{ item }}</li>
        </ul>
      </div>

      <div class="card">
        <div class="card-title">教育</div>
        <p class="muted">
          {{ profile.education.school ?? '—' }} · {{ profile.education.major ?? '—' }} ·
          {{ profile.education.degree ?? '—' }} · {{ profile.education.graduation ?? '—' }}
        </p>
      </div>

      <p class="muted" style="margin-top: 12px; font-size: 12px">
        简历原文只留本地库，不出现在任何接口响应里；校正为原地覆盖，历史报告因持有生成时快照而不受影响。
      </p>
    </template>
  </div>
</template>
