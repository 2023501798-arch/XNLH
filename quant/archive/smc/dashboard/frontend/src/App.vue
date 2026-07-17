<template>
  <el-container class="app-container">
    <!-- 侧边栏 -->
    <el-aside :width="isCollapse ? '64px' : '200px'" class="app-aside">
      <div class="logo" @click="isCollapse = !isCollapse">
        <el-icon :size="24"><TrendCharts /></el-icon>
        <span v-show="!isCollapse" class="logo-text">XNLH</span>
      </div>

      <el-menu
        :default-active="route.path"
        :collapse="isCollapse"
        router
        background-color="#1e1e2d"
        text-color="#a2a3b7"
        active-text-color="#0bb783"
      >
        <el-menu-item index="/">
          <el-icon><Odometer /></el-icon>
          <template #title>总览</template>
        </el-menu-item>
        <el-menu-item index="/positions">
          <el-icon><List /></el-icon>
          <template #title>持仓</template>
        </el-menu-item>
        <el-menu-item index="/signals">
          <el-icon><Bell /></el-icon>
          <template #title>信号</template>
        </el-menu-item>
        <el-menu-item index="/trades">
          <el-icon><Tickets /></el-icon>
          <template #title>交易</template>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <!-- 主内容 -->
    <el-container>
      <!-- 顶栏 -->
      <el-header class="app-header">
        <div class="header-left">
          <span class="system-title">SMC 量化交易系统</span>
          <el-tag :type="status.api_connected ? 'success' : 'danger'" size="small">
            {{ status.api_connected ? 'API 已连接' : 'API 未连接' }}
          </el-tag>
        </div>
        <div class="header-right">
          <el-tag type="info" size="small">{{ status.symbol || 'BTC-USDT-SWAP' }}</el-tag>
          <el-tag type="warning" size="small">{{ status.leverage || 4 }}x 杠杆</el-tag>
          <el-button :icon="Refresh" circle size="small" @click="refreshData" />
        </div>
      </el-header>

      <!-- 页面内容 -->
      <el-main class="app-main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { Refresh } from '@element-plus/icons-vue'
import axios from 'axios'

const route = useRoute()
const isCollapse = ref(false)
const status = ref({
  api_connected: false,
  symbol: 'BTC-USDT-SWAP',
  leverage: 4,
})

const refreshData = async () => {
  try {
    const res = await axios.get('/api/status')
    if (res.data.success) {
      status.value = res.data.data
    }
  } catch (e) {
    console.error('获取状态失败:', e)
  }
}

onMounted(() => {
  refreshData()
  // 每 30 秒刷新状态
  setInterval(refreshData, 30000)
})
</script>

<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  background-color: #17171d;
  color: #e0e0e0;
}

.app-container {
  height: 100vh;
}

.app-aside {
  background-color: #1e1e2d;
  transition: width 0.3s;
  overflow: hidden;
}

.logo {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  cursor: pointer;
  color: #0bb783;
  font-size: 20px;
  font-weight: bold;
  border-bottom: 1px solid #2d2d3f;
}

.logo-text {
  white-space: nowrap;
}

.el-menu {
  border-right: none !important;
}

.app-header {
  background-color: #1e1e2d;
  border-bottom: 1px solid #2d2d3f;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
}

.system-title {
  font-size: 16px;
  font-weight: 600;
  color: #e0e0e0;
  margin-right: 12px;
}

.header-left, .header-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.app-main {
  background-color: #17171d;
  padding: 20px;
  overflow-y: auto;
}
</style>
