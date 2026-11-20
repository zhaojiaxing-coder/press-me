import { createRouter, createWebHistory } from 'vue-router'

import InterviewView from './views/InterviewView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'interview', component: InterviewView },
    { path: '/sessions', name: 'sessions', component: () => import('./views/SessionsView.vue') },
    { path: '/report/:id?', name: 'report', component: () => import('./views/ReportView.vue') },
    { path: '/bank', name: 'bank', component: () => import('./views/BankView.vue') },
    { path: '/profile', name: 'profile', component: () => import('./views/ProfileView.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

export default router
