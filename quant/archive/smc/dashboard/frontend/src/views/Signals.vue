<template>
  <div class="signals-page">
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span>信号历史</span>
          <el-button type="primary" size="small" @click="refresh">刷新</el-button>
        </div>
      </template>

      <el-table :data="signals" stripe style="width: 100%;">
        <el-table-column prop="timestamp" label="时间" width="180">
          <template #default="{ row }">{{ formatTime(row.timestamp) }}</template>
        </el-table-column>
        <el-table-column prop="symbol" label="标的" width="140" />
        <el-table-column prop="direction" label="方向" width="80">
          <template #default="{ row }">
            <el-tag :type="row.direction === 'buy' ? 'success' : 'danger'" size="small">
              {{ row.direction === 'buy' ? '做多' : '做空' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="confidence" label="置信度" width="100">
          <template #default="{ row }">
            <el-progress
              :percentage="row.confidence"
              :color="row.confidence >= 70 ? '#0bb783' : '#f64e60'"
              :stroke-width="8"
              :show-text="false"
            />
            <span style="margin-left: 8px;">{{ row.confidence }}%</span>
          </template>
        </el-table-column>
        <el-table-column prop="price" label="价格" width="120">
          <template #default="{ row }">${{ row.price?.toFixed(2) || '-' }}</template>
        </el-table-column>
        <el-table-column prop="reason" label="原因" />
      </el-table>

      <el-empty v-if="signals.length === 0" description="暂无信号" />
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import axios from 'axios'

const signals = ref([])

const formatTime = (ts) => {
  if (!ts) return '-'
  return new Date(ts).toLocaleString('zh-CN')
}

const refresh = async () => {
  try {
    const res = await axios.get('/api/signals?limit=100')
    if (res.data.success) {
      signals.value = res.data.data
    }
  } catch (e) {
    console.error('获取信号失败:', e)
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
</style>
