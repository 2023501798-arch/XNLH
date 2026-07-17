<template>
  <div class="positions-page">
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span>当前持仓</span>
          <el-button type="primary" size="small" @click="refresh">刷新</el-button>
        </div>
      </template>

      <el-table :data="positions" stripe style="width: 100%;">
        <el-table-column prop="inst_id" label="合约" width="160" />
        <el-table-column prop="side" label="方向" width="80">
          <template #default="{ row }">
            <el-tag :type="row.side === 'long' ? 'success' : 'danger'" size="small">
              {{ row.side === 'long' ? '多' : '空' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="size" label="张数" width="100" />
        <el-table-column prop="avg_price" label="开仓均价" width="120">
          <template #default="{ row }">${{ row.avg_price.toFixed(2) }}</template>
        </el-table-column>
        <el-table-column prop="leverage" label="杠杆" width="80">
          <template #default="{ row }">{{ row.leverage }}x</template>
        </el-table-column>
        <el-table-column prop="margin" label="保证金" width="120">
          <template #default="{ row }">${{ row.margin.toFixed(2) }}</template>
        </el-table-column>
        <el-table-column prop="unrealized_pnl" label="未实现盈亏" width="120">
          <template #default="{ row }">
            <span :class="row.unrealized_pnl >= 0 ? 'profit' : 'loss'">
              {{ row.unrealized_pnl >= 0 ? '+' : '' }}${{ row.unrealized_pnl.toFixed(2) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="liq_price" label="强平价" width="120">
          <template #default="{ row }">${{ row.liq_price.toFixed(2) }}</template>
        </el-table-column>
      </el-table>

      <el-empty v-if="positions.length === 0" description="暂无持仓" />
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import axios from 'axios'

const positions = ref([])

const refresh = async () => {
  try {
    const res = await axios.get('/api/positions')
    if (res.data.success) {
      positions.value = res.data.data
    }
  } catch (e) {
    console.error('获取持仓失败:', e)
  }
}

onMounted(() => {
  refresh()
  setInterval(refresh, 15000)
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
