import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/',
    name: 'Dashboard',
    component: () => import('./views/Dashboard.vue'),
  },
  {
    path: '/positions',
    name: 'Positions',
    component: () => import('./views/Positions.vue'),
  },
  {
    path: '/signals',
    name: 'Signals',
    component: () => import('./views/Signals.vue'),
  },
  {
    path: '/trades',
    name: 'Trades',
    component: () => import('./views/Trades.vue'),
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
