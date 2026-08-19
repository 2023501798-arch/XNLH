(function() {
  var style = getComputedStyle(document.documentElement);
  var accent = style.getPropertyValue('--accent').trim();
  var accent2 = style.getPropertyValue('--accent2').trim();
  var ink = style.getPropertyValue('--ink').trim();
  var muted = style.getPropertyValue('--muted').trim();
  var rule = style.getPropertyValue('--rule').trim();
  var bg2 = style.getPropertyValue('--bg2').trim();

  // --- Chart 1: quant 各子模块活跃 Python 文件数 ---
  var elModules = document.getElementById('chart-modules');
  if (elModules) {
    var chartModules = echarts.init(elModules, null, { renderer: 'svg' });
    chartModules.setOption({
      animation: false,
      grid: { left: 8, right: 24, top: 24, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        appendToBody: true,
        backgroundColor: bg2,
        borderColor: rule,
        textStyle: { color: ink, fontSize: 12 },
        formatter: function(p) {
          return p[0].name + ' — ' + p[0].value + ' 个文件';
        }
      },
      xAxis: {
        type: 'value',
        minInterval: 1,
        axisLabel: { color: muted, fontSize: 11 },
        splitLine: { lineStyle: { color: rule, type: 'dashed' } },
        axisLine: { show: false }
      },
      yAxis: {
        type: 'category',
        data: ['tests', 'research', 'dashboard', 'backtest', 'scripts', 'selection', 'trading'],
        axisLabel: { color: ink, fontSize: 12, fontFamily: 'JetBrains Mono, monospace' },
        axisLine: { lineStyle: { color: rule } },
        axisTick: { show: false }
      },
      series: [{
        type: 'bar',
        data: [
          { value: 2, itemStyle: { color: muted } },
          { value: 2, itemStyle: { color: muted } },
          { value: 1, itemStyle: { color: muted } },
          { value: 7, itemStyle: { color: accent } },
          { value: 7, itemStyle: { color: accent } },
          { value: 8, itemStyle: { color: accent } },
          { value: 10, itemStyle: { color: accent2 } }
        ],
        barWidth: '55%',
        label: {
          show: true,
          position: 'right',
          color: muted,
          fontSize: 11,
          fontFamily: 'JetBrains Mono, monospace'
        },
        itemStyle: { borderRadius: [0, 3, 3, 0] }
      }]
    });
    window.addEventListener('resize', function() { chartModules.resize(); });
  }

  // --- Chart 2: data/ 数据库文件大小 ---
  var elDb = document.getElementById('chart-dbsize');
  if (elDb) {
    var chartDb = echarts.init(elDb, null, { renderer: 'svg' });
    chartDb.setOption({
      animation: false,
      grid: { left: 8, right: 48, top: 24, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        appendToBody: true,
        backgroundColor: bg2,
        borderColor: rule,
        textStyle: { color: ink, fontSize: 12 },
        valueFormatter: function(v) { return v + ' MB'; }
      },
      xAxis: {
        type: 'value',
        name: 'MB',
        nameTextStyle: { color: muted, fontSize: 11 },
        axisLabel: { color: muted, fontSize: 11 },
        splitLine: { lineStyle: { color: rule, type: 'dashed' } },
        axisLine: { show: false }
      },
      yAxis: {
        type: 'category',
        data: ['shadow_ledger.db', 'trading_log.db', 'semiconductor_data.db',
               'us_cash_market_2y.db', 'market_universe_4m.db', 'us_tech_15m.db',
               'alpha_os_cloud.db', 'us_market_100_universe.db', 'alpha_os.db'],
        axisLabel: { color: ink, fontSize: 11, fontFamily: 'JetBrains Mono, monospace' },
        axisLine: { lineStyle: { color: rule } },
        axisTick: { show: false }
      },
      series: [{
        type: 'bar',
        data: [
          { value: 0.02, itemStyle: { color: muted } },
          { value: 0.12, itemStyle: { color: muted } },
          { value: 1.78, itemStyle: { color: muted } },
          { value: 11.74, itemStyle: { color: accent + '99' } },
          { value: 17.52, itemStyle: { color: accent + '99' } },
          { value: 19.35, itemStyle: { color: accent + '99' } },
          { value: 41.17, itemStyle: { color: accent } },
          { value: 56.43, itemStyle: { color: accent } },
          { value: 65.27, itemStyle: { color: accent2 } }
        ],
        barWidth: '60%',
        label: {
          show: true,
          position: 'right',
          color: muted,
          fontSize: 10,
          fontFamily: 'JetBrains Mono, monospace',
          formatter: function(p) { return p.value >= 1 ? p.value.toFixed(1) : p.value.toFixed(2); }
        },
        itemStyle: { borderRadius: [0, 3, 3, 0] }
      }]
    });
    window.addEventListener('resize', function() { chartDb.resize(); });
  }
})();
