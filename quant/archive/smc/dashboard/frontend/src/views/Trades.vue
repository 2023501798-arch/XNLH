<template>
  <div class="trades-page">
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span>交易记录</span>
          <el-button type="primary" size="small" @click="refresh">刷新</el-button>
        </div>
      </template>

      <el-table :data="trades" stripe style="width: 100%;">
        <el-table-column prop="timestamp" label="时间" width="180">
          <template #default="{ row }">{{ formatTime(row.timestamp) }}</template>
        </el-table-column>
        <el-table-column prop="symbol" label="标的" width="140" />
        <el-table-column prop="direction" label="方向" width="80">
          <template #default="{ row }">
            <el-tag :type="row.direction === 'buy' ? 'success' : 'danger'" size="small">
              {{ row.direction === 'buy' ? '开多' : '开空' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="size" label="张数" width="100" />
        <el-table-column prop="price" label="成交价" width="120">
          <template #default="{ row }">${{ row.price?.toFixed(2) || '-' }}</template>
        </el-table-column>
        <el-table-column prop="pnl" label="盈亏" width="120">
          <template #default="{ row }">
            <span :class="(row.pnl || 0) >= 0 ? 'profit' : 'loss'">
              {{ (row.pnl || 0) >= 0 ? '+' : '' }}${{ (row.pnl || 0).toFixed(2) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">
              {{ statusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-if="trades.length === 0" description="暂无交易记录" />
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import axios from 'axios'

const trades = ref([])

const formatTime = (ts) => {
  if (!ts) return '-'
  return new Date(ts).toLocaleString('zh-CN')
}

const statusType = (status) => {
  const map = { filled: 'success', canceled: 'info', live: 'warning', failed: 'danger' }
  return map[status] || 'info'
}

const statusText = (status) => {
  const map = { filled: '已成交', canceled: '已撤销', live: '待成交', failed: '失败' }
  return map[status] || status
}

const refresh = async () => {
  try {
    const res = await axios.get('/api/trades?limit=100')
    if (res.data.success) {
      trades.value = res.data.data
    }
  } catch (e) {
    console.error('获取交易失败:', e)
  }
}

onMounted(() => {
  refresh()
  setInterval(refresh, 30000)
})
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.profit { color: #0bb783; font-weight: 600; }
.loss { color: #f64e60; font-weight: 600; }
</style>
