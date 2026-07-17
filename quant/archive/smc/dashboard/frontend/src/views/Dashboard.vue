<template>
  <div class="dashboard">
    <!-- 统计卡片 -->
    <el-row :gutter="16" class="stat-cards">
      <el-col :span="6">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-label">账户权益</div>
          <div class="stat-value">${{ balance.equity.toFixed(2) }}</div>
          <div class="stat-sub">可用: ${{ balance.available.toFixed(2) }}</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-label">持仓数量</div>
          <div class="stat-value">{{ positions.length }}</div>
          <div class="stat-sub">活跃持仓</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-label">未实现盈亏</div>
          <div class="stat-value" :class="totalPnl >= 0 ? 'profit' : 'loss'">
            {{ totalPnl >= 0 ? '+' : '' }}${{ totalPnl.toFixed(2) }}
          </div>
          <div class="stat-sub">所有持仓</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-label">系统状态</div>
          <div class="stat-value">
            <el-tag :type="status.api_connected ? 'success' : 'danger'" size="large">
              {{ status.api_connected ? '运行中' : '离线' }}
            </el-tag>
          </div>
          <div class="stat-sub">{{ status.symbol }}</div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="16" style="margin-top: 16px;">
      <el-col :span="16">
        <el-card shadow="hover">
          <template #header>
            <span>权益曲线</span>
          </template>
          <div ref="equityChart" style="height: 350px;"></div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="hover">
          <template #header>
            <span>最新信号</span>
          </template>
          <div class="signal-list">
            <div v-for="s in signals.slice(0, 5)" :key="s.timestamp" class="signal-item">
              <el-tag :type="s.direction === 'buy' ? 'success' : 'danger'" size="small">
                {{ s.direction === 'buy' ? '做多' : '做空' }}
              </el-tag>
              <span class="signal-symbol">{{ s.symbol }}</span>
              <span class="signal-confidence">{{ s.confidence }}%</span>
            </div>
            <el-empty v-if="signals.length === 0" description="暂无信号" :image-size="60" />
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 持仓表格 -->
    <el-card shadow="hover" style="margin-top: 16px;">
      <template #header>
        <span>当前持仓</span>
      </template>
      <el-table :data="positions" stripe style="width: 100%;">
        <el-table-column prop="symbol" label="标的" width="120" />
        <el-table-column prop="side" label="方向" width="80">
          <template #default="{ row }">
            <el-tag :type="row.side === 'long' ? 'success' : 'danger'" size="small">
              {{ row.side === 'long' ? '多' : '空' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="size" label="数量" width="100" />
        <el-table-column prop="avg_price" label="均价" width="120">
          <template #default="{ row }">${{ row.avg_price.toFixed(2) }}</template>
        </el-table-column>
        <el-table-column prop="leverage" label="杠杆" width="80">
          <template #default="{ row }">{{ row.leverage }}x</template>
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
import { ref, onMounted, computed, nextTick } from 'vue'
import axios from 'axios'
import * as echarts from 'echarts'

const balance = ref({ equity: 0, available: 0, frozen: 0 })
const positions = ref([])
const signals = ref([])
const equityData = ref([])
const status = ref({ api_connected: false, symbol: 'BTC-USDT-SWAP' })
const equityChart = ref(null)

const totalPnl = computed(() => {
  return positions.value.reduce((sum, p) => sum + (p.unrealized_pnl || 0), 0)
})

const fetchData = async () => {
  try {
    const [balRes, posRes, sigRes, eqRes, statusRes] = await Promise.all([
      axios.get('/api/balance'),
      axios.get('/api/positions'),
      axios.get('/api/signals?limit=10'),
      axios.get('/api/equity?limit=100'),
      axios.get('/api/status'),
    ])

    if (balRes.data.success) balance.value = balRes.data.data
    if (posRes.data.success) positions.value = posRes.data.data
    if (sigRes.data.success) signals.value = sigRes.data.data
    if (eqRes.data.success) equityData.value = eqRes.data.data.reverse()
    if (statusRes.data.success) status.value = statusRes.data.data

    nextTick(() => renderChart())
  } catch (e) {
    console.error('获取数据失败:', e)
  }
}

const renderChart = () => {
  if (!equityChart.value || equityData.value.length === 0) return

  const chart = echarts.init(equityChart.value)
  const option = {
    backgroundColor: 'transparent',
    grid: { top: 20, right: 20, bottom: 30, left: 60 },
    xAxis: {
      type: 'category',
      data: equityData.value.map(d => d.timestamp),
      axisLabel: { color: '#a2a3b7', fontSize: 10 },
      axisLine: { lineStyle: { color: '#2d2d3f' } },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: '#a2a3b7', formatter: '${value}' },
      splitLine: { lineStyle: { color: '#2d2d3f' } },
    },
    series: [{
      data: equityData.value.map(d => d.equity),
      type: 'line',
      smooth: true,
      lineStyle: { color: '#0bb783', width: 2 },
      areaStyle: {
        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: 'rgba(11, 183, 131, 0.3)' },
          { offset: 1, color: 'rgba(11, 183, 131, 0.01)' },
        ])
      },
      itemStyle: { color: '#0bb783' },
    }],
    tooltip: {
      trigger: 'axis',
      formatter: '{b}<br/>权益: ${c}',
    },
  }
  chart.setOption(option)
}

onMounted(() => {
  fetchData()
  // 每 10 秒刷新
  setInterval(fetchData, 10000)
})
</script>

<style scoped>
.stat-card {
  background-color: #1e1e2d;
  border: 1px solid #2d2d3f;
}

.stat-label {
  font-size: 13px;
  color: #a2a3b7;
  margin-bottom: 8px;
}

.stat-value {
  font-size: 24px;
  font-weight: 700;
  color: #e0e0e0;
}

.stat-sub {
  font-size: 12px;
  color: #6c6c8a;
  margin-top: 4px;
}

.profit { color: #0bb783; }
.loss { color: #f64e60; }

.signal-list {
  max-height: 350px;
  overflow-y: auto;
}

.signal-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid #2d2d3f;
}

.signal-symbol {
  flex: 1;
  font-size: 13px;
}

.signal-confidence {
  color: #a2a3b7;
  font-size: 12px;
}
</style>
