// XNLH Panel logic — extracted from terminal_v6.html 2026-08-29 (mechanical split, zero logic change)
// =====================
// DATA — live from server APIs
// =====================
let DATA = {
  equity: null, baseCapital: null, equityHistory: [], positionValid: false,
  prices: {}, positions: {}, factors: [],
  trades: [], signals: [], decisions: [],
  risk: {}, freshness: [],
  priceHistory: {},
  stats: {}, system: {}, dataCenter: [],
};

// 状态缓存 (涨跌动画与局部 diff)
let prevPrices = {};
let prevEquity = null;
let prevPnl = {};

// 标的中文全称与友好别名
const ASSET_NAMES = {
  NVDA: '英伟达',
  SMSN: '三星电子',
  SAMSUNG: '三星电子',
  MRVL: '美满电子',
  ARM: '安谋科技',
  SNDK: '闪迪',
  SPCX: 'SpaceX',
  CRDO: '默升科技',
  TSM: '台积电',
  AMD: '超威半导体',
  AVGO: '博通',
  MU: '美光科技',
  PLTR: '帕兰提尔',
  TSLA: '特斯拉',
  MSFT: '微软',
  AAPL: '苹果',
  AMZN: '亚马逊',
  GOOGL: '谷歌',
  META: 'Meta',
  COIN: 'Coinbase',
  MSTR: '微策',
  SKHYNIX: 'SK海力士',
  SKHY: 'SK海力士',
  HYUNDAI: '现代汽车',
  NAVER: 'NAVER',
  VRT: '维谛技术',
  DELL: '戴尔',
  SMCI: '超微电脑',
  ORCL: '甲骨文',
  LITE: '朗盛光电',
  COHR: '相干',
  AAOI: '应用光电',
  INTC: '英特尔',
  QCOM: '高通',
  ASML: '阿斯麦',
  RKLB: '火箭实验室',
  ASTS: 'AST太空',
  SOXL: '半导体3x多',
  SOXS: '半导体3x空',
  QQQ: '纳指100',
  SPY: '标普500',
  EWY: '韩国ETF',
};

function getAssetDisplayName(sym) {
  if (!sym) return '';
  const clean = String(sym).replace(/USDT$/, '').replace(/-PERP$/, '');
  return ASSET_NAMES[clean] || ASSET_NAMES[sym] || '';
}

// Pending requests share a promise. Queue time does not spend the active 8s timeout.
const _inflight = {};
const _apiStatus = {};
const _requestQueue = [];
let _activeRequests = 0;
function drainRequests() {
  while (_activeRequests < 4 && _requestQueue.length) {
    _activeRequests++;
    _requestQueue.shift()();
  }
}
function api(url) {
  if (_inflight[url]) return _inflight[url];
  const task = new Promise(resolve => {
    const enqueue = url.startsWith('/api/fast_poll') ? 'unshift' : 'push';
    _requestQueue[enqueue](async () => {
      let timer = null;
      try {
        const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
        const timeout = new Promise((_, reject) => {
          timer = setTimeout(() => {
            if (controller) controller.abort();
            reject(new Error('request timeout'));
          }, 8000);
        });
        const request = (async () => {
          const response = await fetch(url, controller ? {signal: controller.signal} : {});
          _apiStatus[url] = response.status || (response.ok ? 200 : 500);
          if (!response.ok) return null;
          return await response.json();
        })();
        resolve(await Promise.race([request, timeout]));
      } catch (error) {
        // A reply that cannot be parsed is still a reply. Only a lost request may be held over.
        if (!error || error.name !== 'SyntaxError') _apiStatus[url] = 0;
        resolve(null);
      } finally {
        clearTimeout(timer);
        delete _inflight[url];
        _activeRequests--;
        drainRequests();
      }
    });
  });
  _inflight[url] = task;
  drainRequests();
  return task;
}

// Keep DOM nodes, selection and scroll position when the displayed data is unchanged.
function setHTMLIfChanged(node, html) {
  if (node && node._panelHTML !== html) {
    node.innerHTML = html;
    node._panelHTML = html;
  }
}
function auditTabVisible(name) {
  const tab = document.getElementById('audit-tab-' + name);
  return !tab || typeof getComputedStyle !== 'function' || getComputedStyle(tab).display !== 'none';
}

// v6.4 复审: HTML 转义 helper — innerHTML 注入面统一收口的第一步
function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// =====================
// FETCH FUNCTIONS
// =====================

// A request that never came back says nothing about the data, so the last answer stays up for a
// while, shown as old. A server that answers "unavailable" is believed at once.
const _answeredAt = {};
function noteAnswered(name) { _answeredAt[name] = Date.now(); }
function holdLastAnswer(name, url) {
  const lost = [0, 502, 504].includes(_apiStatus[url]);
  return lost && Boolean(_answeredAt[name]) && Date.now() - _answeredAt[name] <= ACCOUNT_MAX_AGE_MS;
}

// A partial aggregate response never proves a flat account or refreshes equity.
function acceptPositionMonitor(d) {
  const valid = !!(d && d.valid === true && Number.isFinite(d.equity)
    && Number.isFinite(d.base_capital) && d.details && typeof d.details === 'object'
    && !Array.isArray(d.details) && Number.isInteger(d.position_count)
    && d.position_count === Object.keys(d.details).length
    && Object.values(d.details).every(p => p && ['long', 'short'].includes(p.side)
      && ['quantity', 'entry_price', 'current_price'].every(k => Number.isFinite(p[k]) && p[k] > 0)
      && ['pnl', 'pnl_pct'].every(k => Number.isFinite(p[k]))));
  DATA.positionValid = valid;
  if (!valid) {
    DATA.equity = null;
    DATA.baseCapital = null;
    DATA.positions = {};
    DATA.price_age_s = null;
    const indicator = document.getElementById('updated-ago');
    if (indicator) indicator.textContent = '账户数据未知 / 未同步';
  }
  return valid;
}

// A failed request or a half-written batch says nothing about the account. Keep the last values
// and show their age; tickUpdatedAgo turns them to unknown once they are too old to trust.
function noteAccountPollFailed() {
  DATA.accountPollFailed = true;
  if (!lastOkTs || Date.now() - lastOkTs > ACCOUNT_MAX_AGE_MS) acceptPositionMonitor(null);
}

function ledgerMoney(value) {
  if (value == null) return '—';
  if (typeof value !== 'number' || !Number.isFinite(value)) return '记录异常';
  return (value < 0 ? '-$' : '$') + Math.abs(value).toLocaleString('en-US', {minimumFractionDigits:2,maximumFractionDigits:2});
}

function ledgerTotalMoney(value) {
  if (typeof value !== 'string' || !/^-?\d+(?:\.\d+)?$/.test(value)) return '记录不全';
  const negative=value.startsWith('-');
  const [whole,fraction='']=(negative ? value.slice(1) : value).split('.');
  let cents=BigInt(whole)*100n+BigInt((fraction+'00').slice(0,2));
  if ((fraction[2] || '0') >= '5') cents+=1n;
  const dollars=(cents/100n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return (negative && cents>0n ? '-$' : '$')+dollars+'.'+(cents%100n).toString().padStart(2,'0');
}

async function fetchPositionMonitor() {
  const d = await api('/api/position_monitor');
  if (!acceptPositionMonitor(d)) return false; // P7 修复 (2026-08-22 回炉): 失败返回 false, 供新鲜度指示聚合判断
  DATA.equity = (d.equity != null) ? d.equity : DATA.equity;
  DATA.baseCapital = (d.base_capital != null) ? d.base_capital : DATA.baseCapital;
  DATA.prices = d.prices || {};
  DATA.positions = d.details || {};
  DATA.price_age_s = d.price_age_s;
  for (const k of freshLivePriceKeys()) {
    if (!DATA.prices[k]) DATA.prices[k] = { last: 0, change_24h: 0 };
    DATA.prices[k].last = LIVE_WS_PRICES[k].last;
    DATA.prices[k].source = 'live_ws';
    DATA.prices[k].stale = false;
    if (DATA.positions && DATA.positions[k]) {
      DATA.positions[k].current_price = LIVE_WS_PRICES[k].last;
    }
  }
  checkPositionChanges(DATA.positions);
  return true; // P7 修复 (2026-08-22 回炉): 成功返回 true
}

async function fetchEquityHistory() {
  const d = await api('/api/equity?limit=2000');
  if (!d || !Array.isArray(d)) return;
  DATA.equityHistory = d.map(e => e.equity || e.value || 0);
}

async function fetchFactors() {
  const d = await api('/api/factors');
  // P7 修复 (2026-08-22 回炉): 返回成功标志供新鲜度聚合判断
  if (d && Array.isArray(d)) { DATA.factors = d; noteAnswered('factors'); return true; }
  if (!holdLastAnswer('factors', '/api/factors')) DATA.factors = [];
  return false;
}

async function fetchSignals() {
  const d = await api('/api/signals');
  const count = document.getElementById('siglog-count');
  if (d && Array.isArray(d)) {
    if (count) count.textContent = d.length + ' 条';
    DATA.signals = d;
    DATA.signalsValid = true;
    DATA.signalsStatus = 'ready';
    noteAnswered('signals');
    return true;
  }
  if (holdLastAnswer('signals', '/api/signals')) return false;
  if (count) count.textContent = '读取失败';
  DATA.signals = [];
  DATA.signalsValid = false;
  DATA.signalsStatus = 'error';
  return false;
}

async function fetchTrades() {
  const d = await api('/api/trades');
  const valid = Array.isArray(d) && d.every(row => row && typeof row === 'object' &&
    !Array.isArray(row) && !Object.prototype.hasOwnProperty.call(row, 'error'));
  if (valid) { DATA.trades = d; noteAnswered('trades'); }
  else if (holdLastAnswer('trades', '/api/trades')) return;
  DATA.tradesStatus = valid ? 'ready' : 'error';
  if (DATA.tradesStatus === 'error') DATA.trades = [];
}

async function fetchStats() {
  const d = await api('/api/trade_stats');
  if (d && d.valid !== false && !d.error) { DATA.stats = d; noteAnswered('stats'); }
  else if (!holdLastAnswer('stats', '/api/trade_stats')) DATA.stats = {};
}

async function fetchRisk() {
  const d = await api('/api/risk_status');
  if (d && d.valid === true) { DATA.risk = d; noteAnswered('risk'); }
  else if (!holdLastAnswer('risk', '/api/risk_status')) DATA.risk = { valid: false, error: (d && d.error) || '风险数据不可用或已过期' };
}

// v6.1 (2026-08-23): 选股桥接/轮换/双库新鲜度
let _poolRequestGeneration = 0;
async function fetchPool() {
  const generation = ++_poolRequestGeneration;
  const poolUrl = auditTabVisible('pool') ? '/api/pool' : '/api/pool?details=0';
  const d = await api(poolUrl);
  // A late compact response must not overwrite a newer full-tab response.
  if (generation !== _poolRequestGeneration) return false;
  if (d && !d.error && Array.isArray(d.pool) && d.pool.length) { DATA.pool = d; noteAnswered('pool'); }
  else if (!holdLastAnswer('pool', poolUrl)) DATA.pool = null;
  const count = document.getElementById('audit-pool-count');
  if (count) count.textContent = DATA.pool ? DATA.pool.pool.length : '--';
  freshLivePriceKeys();
}

let _hlWebDataSubscribed = false;

function isValidAccountAddress(addr) {
  if (typeof addr !== 'string') return false;
  const a = addr.trim().toLowerCase();
  if (!/^0x[0-9a-f]{40}$/.test(a)) return false;
  if (a === '0x0000000000000000000000000000000000000000') return false;
  return true;
}

function isFinitePositiveNumber(v) {
  return typeof v === 'number' && Number.isFinite(v) && v > 0;
}

// v6.3 (2026-08-23): 引擎运行配置 — 策略参数/风控阈值随引擎装载真相
// 2026-10-19 修复: 无可信配置、请求失败或异常时即时使旧缓存失效，严禁继续显示上次配置为有效；
// 账户地址与策略参数可用性解耦，严格过滤零地址防止无效订阅
async function fetchConfig() {
  try {
    const d = await api('/api/engine_config');
    if (!d || d.error || typeof d !== 'object') {
      if (holdLastAnswer('config', '/api/engine_config')) return;
      DATA.config = null;
      renderParams();
      return;
    }
    DATA.config = d;
    noteAnswered('config');
    renderParams();

    if (isValidAccountAddress(d.account_address) && _liveWsObj && _liveWsObj.readyState === WebSocket.OPEN && !_hlWebDataSubscribed) {
      try {
        _liveWsObj.send(JSON.stringify({
          method: 'subscribe',
          subscription: { type: 'webData2', user: d.account_address.trim() }
        }));
        _hlWebDataSubscribed = true;
      } catch (e) {}
    }
  } catch (e) {
    DATA.config = null;
    renderParams();
  }
}

function renderPool() {
  const nextPool = document.getElementById('next-pool');
  if (nextPool) {
    const names = poolSyms().map(sym => getAssetDisplayName(sym) || sym);
    nextPool.textContent = names.length ? '本周池子：' + names.join('、') : '';
  }
  if (document.hidden || !auditTabVisible('pool')) return;
  const d = DATA.pool;
  if (!d) {
    document.getElementById('pool-body').innerHTML = '<tr><td colspan=8>交易池未知 / 未同步</td></tr>';
    document.getElementById('pool-meta-grid').textContent = '未取得当前交易池证据';
    return;
  }
  const score = {};
  (d.production || []).forEach(p => { score[p.sym] = p; });
  const tb = document.getElementById('pool-body');
  if (tb) {
    const rows = (d.pool || []).map(p => {
      const u = score[p.symbol] || {};
      const w = p.weight != null ? (p.weight * 100).toFixed(0) + '%' : '--';
      const exp = u.exp != null ? (u.exp >= 0 ? '+' : '') + Number(u.exp).toFixed(2) + '%' : '--';
      const expCol = u.exp != null ? (u.exp >= 0 ? 'var(--green-soft)' : 'var(--red-soft)') : '';
      return `<tr>
        <td><b style="color:var(--text)">${esc(p.symbol)}</b></td>
        <td><span style="color:var(--cyan)">${w}</span></td>
        <td>${p.step_size || '--'}</td>
        <td>${p.min_qty || '--'}</td>
        <td style="color:var(--text3)">${p.source || '--'}</td>
        <td>${u.q != null ? u.q : '--'}</td>
        <td style="color:${expCol}">${exp}</td>
        <td style="color:var(--text3)">${u.lc || '--'}</td>
      </tr>`;
    }).join('');
    tb.innerHTML = rows || '<tr><td colspan="8" style="opacity:.6">未桥接 — 引擎运行代码默认池 SNDK/SPCX</td></tr>';
  }
  startLiveWS();

  // 渲染居中规整的三联元信息卡片
  const gridEl = document.getElementById('pool-meta-grid');
  if (gridEl) {
    const first = (d.pool || [])[0] || {};
    const wSum = (d.pool || []).reduce((acc, p) => acc + (p.weight || 0), 0);
    const wOk = Math.abs(wSum - 1) < 0.001;
    const wChip = `<span style="color:${wOk ? 'var(--green-soft)' : 'var(--red-soft)'}">Σw=${(wSum * 100).toFixed(1)}% ${wOk ? '(正常)' : '⚠ 偏离'}</span>`;

    const r = d.rotation || {};
    const nextStr = r.next ? `${r.next} (还有 ${r.days_until} 天)` : '--';

    const sp = d.stock_perp || {};
    const spOk = sp.max_age_h != null && sp.max_age_h < 36;
    const states = (d.universe_states || []).map(s => s.state + ': ' + s.n).join(' · ');

    const allSame = d.alpha_freshness && d.alpha_freshness.length > 0 &&
      d.alpha_freshness.every(f => f.update_time && f.update_time !== '--' && f.update_time === d.alpha_freshness[0].update_time && f.ago_str === d.alpha_freshness[0].ago_str);

    let fresh = '';
    if (allSame) {
      const f0 = d.alpha_freshness[0];
      const ok = f0.diff_min != null ? f0.diff_min < 90 : true;
      fresh = `<span style="color:${ok ? 'var(--green-soft)' : 'var(--red-soft)'};font-weight:600">${f0.update_time} UTC 更新 (${f0.ago_str})</span> <span style="font-size:9px;color:var(--text3)">(${d.alpha_freshness.map(x => x.symbol).join('·')})</span>`;
    } else {
      fresh = (d.alpha_freshness || []).map(f => {
        const ok = f.diff_min != null ? f.diff_min < 90 : (f.age_h != null && f.age_h < 24);
        const text = f.display || (f.age_h != null ? f.age_h + 'h' : '?');
        return `<span style="color:${ok ? 'var(--green-soft)' : 'var(--red-soft)'}">${f.symbol} ${text}</span>`;
      }).join(' ');
    }

    const bridgedTime = first.bridged_at ? String(first.bridged_at).replace('T', ' ').slice(0, 19) : '--';
    const restartTime = d.engine_restarted_at ? String(d.engine_restarted_at).replace('T', ' ').slice(0, 19) : '--';

    gridEl.innerHTML = `
      <div class="pool-meta-card">
        <div class="pool-meta-card-title">14D 轮换调度</div>
        <div class="pool-meta-card-row"><span>下次轮换:</span> <span class="highlight">${nextStr}</span></div>
        <div class="pool-meta-card-row"><span>轮换周期:</span> <span>${r.interval_days || 14} 天 (${r.cron || '隔周一 00:00 UTC'})</span></div>
        <div class="pool-meta-card-row"><span>上次轮换:</span> <span>${r.last || '--'}</span></div>
      </div>
      <div class="pool-meta-card">
        <div class="pool-meta-card-title">桥接与权重完整性</div>
        <div class="pool-meta-card-row"><span>权重分配:</span> <span>${wChip}</span></div>
        <div class="pool-meta-card-row"><span>桥接写入:</span> <span>${bridgedTime}</span></div>
        <div class="pool-meta-card-row"><span>引擎装载:</span> <span>${restartTime}</span></div>
      </div>
      <div class="pool-meta-card">
        <div class="pool-meta-card-title">数据新鲜度与选股库</div>
        <div class="pool-meta-card-row"><span>alpha_os 数据:</span> <span>${fresh || '--'}</span></div>
        <div class="pool-meta-card-row"><span>选股库 (HIP-2 股票):</span> <span style="color:${spOk ? 'var(--green-soft)' : 'var(--red-soft)'}">${sp.max_age_h != null ? sp.max_age_h + 'h 前' : '--'} (${sp.symbols || '?'} 标的 / 全市场 ${sp.symbols_all || '?'})</span></div>
        <div class="pool-meta-card-row"><span>universe 状态:</span> <span style="font-size:9px;color:var(--text3)">${states || '--'}</span></div>
      </div>
    `;
  }
}

// =====================
// POOL HELPERS (v6.2: 全面板随池轮换 — 标的唯一来源 DATA.pool, 轮换后自动生效)
// =====================
const PALETTE = ['#4A7DE8', '#9166E0', '#17A77F', '#D49A12', '#E0475A', '#4E93C9', '#E57A45'];
function poolList() { // [{symbol, weight_pct, session}]
  const p = (DATA.pool && Array.isArray(DATA.pool.pool)) ? DATA.pool.pool : [];
  return p; // 与后端同回退 (未桥接)
}
function poolSyms() { return poolList().map(x => x.symbol); }
function poolWeight(sym) {
  const r = poolList().find(x => x.symbol === sym);
  return (r && r.weight_pct != null) ? r.weight_pct + '%' : '--';
}
function poolColor(sym) {
  const i = poolSyms().indexOf(sym);
  return PALETTE[i >= 0 ? i % PALETTE.length : 0];
}
function sessOf(sym) {
  const r = poolList().find(x => x.symbol === sym);
  return (r && r.session) || 'US';
}
// 会话定义 = signal_builder 动态冬夏令时:
// US 夏令时: 入场 14/15/16 时 EOD 20:00; US 冬令时: 入场 15/16/17 时 EOD 21:00; KR 入场 1/2/3 时 EOD 06:00
const SESSIONS = {
  US: { entryHours: [14, 15, 16], entryText: '14:00-16:59', eodH: 20, eodText: '20:00' },
  KR: { entryHours: [1, 2, 3],   entryText: '01:00-03:59', eodH: 6,  eodText: '06:00' },
};
function isUsDaylightSavingDate(d) {
  const y = d.getUTCFullYear();
  const m1 = new Date(Date.UTC(y, 2, 1));
  const sun1 = (7 - m1.getUTCDay()) % 7;
  const start = new Date(Date.UTC(y, 2, 1 + sun1 + 7));
  const n1 = new Date(Date.UTC(y, 10, 1));
  const sunNov = (7 - n1.getUTCDay()) % 7;
  const end = new Date(Date.UTC(y, 10, 1 + sunNov));
  return d >= start && d < end;
}
function sessionDef(market, d) {
  if (market === 'KR') {
    return { entryHours: [1, 2, 3], entryText: '01:00-03:59', eodH: 6, eodText: '06:00' };
  }
  const dateObj = typeof d === 'string' ? new Date(d.length <= 10 ? d + 'T12:00:00Z' : d) : (d || new Date());
  if (isUsDaylightSavingDate(dateObj)) {
    return { entryHours: [14, 15, 16], entryText: '14:00-16:59', eodH: 20, eodText: '20:00' };
  }
  return { entryHours: [15, 16, 17], entryText: '15:00-17:59', eodH: 21, eodText: '21:00' };
}
function poolGroups() { // 池内出现的会话组 {US:[sym...], KR:[sym...]}
  const g = { US: [], KR: [] };
  poolSyms().forEach(s => g[sessOf(s)].push(s));
  return g;
}
// FROZEN PARAMS — v6.3 面板适配: 策略参数从 /api/engine_config 动态渲染
// 参数声明与运行核实分离；无有效声明时清空，不伪造进程参数或生产签名
// v6.5 面板适配: 统一可用性/类型与必要字段判定，版本、副标题、模式、卡片与签名共用一致可信判定

// 可用运行状态白名单 (显式 status 必须严格匹配白名单中的有效状态，其他状态/类型一律判定不可信)
const TRUSTED_CONFIG_STATUS_WHITELIST = ['available', 'ok', 'active', 'ready', 'running', 'valid'];

function parseTrustedConfig(c) {
  if (!c || typeof c !== 'object' || Array.isArray(c)) return null;

  // A versioned response must prove a repository declaration, never fall back
  // to legacy root fields when its definition/runtime envelope is damaged.
  let configurationSource = 'legacy_unverified';
  let definition = null;
  if (Object.prototype.hasOwnProperty.call(c, 'schema_version')) {
    if (c.schema_version !== 1 || c.valid !== true || c.status !== 'available' ||
        c.configuration_source !== 'repository_profile' || c.runtime_verified !== false) return null;
    const d = c.definition;
    const rt = c.runtime;
    if (!d || typeof d !== 'object' || Array.isArray(d) ||
        !rt || typeof rt !== 'object' || Array.isArray(rt)) return null;
    if (rt.status !== 'unverified' || rt.asof !== null || rt.process_build_id !== null) return null;
    if (d.profile_id !== 'live_hl' || d.model_id !== 'dual_mode_1h' ||
        d.model_version !== 'v2.0' || d.clock_policy !== 'fixed_utc' ||
        d.factor !== d.model_id || d.version !== 'BREAKOUT_V20') return null;
    if (typeof d.factor_display !== 'string' || !d.factor_display.trim()) return null;
    if (!Number.isInteger(d.breaker?.max_consecutive_losses) ||
        !Number.isInteger(d.breaker?.cooldown_hours)) return null;
    if (typeof d.definition_sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(d.definition_sha256) ||
        typeof d.production_param_hash !== 'string' || !/^[0-9a-f]{64}$/.test(d.production_param_hash)) return null;
    for (const key of ['version', 'factor', 'factor_display', 'leverage']) {
      if (c[key] !== d[key]) return null;
    }
    const groups = {
      factor_params: ['hold_hours', 'wick_threshold', 'body_threshold', 'enable_sweep'],
      risk_params: ['fixed_sl', 'trailing_sl', 'be_threshold', 'be_buffer', 'take_profit', 'max_hold_hours', 'max_positions'],
      breaker: ['max_consecutive_losses', 'cooldown_hours', 'max_drawdown_pct', 'max_daily_loss_pct']
    };
    for (const [group, fields] of Object.entries(groups)) {
      if (!d[group] || typeof d[group] !== 'object' || Array.isArray(d[group]) ||
          !c[group] || typeof c[group] !== 'object' || Array.isArray(c[group])) return null;
      for (const key of fields) {
        const value = d[group][key];
        if (value === undefined || value !== c[group][key]) return null;
        if (key !== 'enable_sweep' && !isFinitePositiveNumber(value)) return null;
      }
    }
    if (!Number.isInteger(d.factor_params.hold_hours) || !Number.isInteger(d.risk_params.max_positions) ||
        d.risk_params.max_hold_hours !== d.factor_params.hold_hours ||
        c.max_positions !== d.risk_params.max_positions) return null;
    for (const key of ['wick_threshold', 'body_threshold']) {
      if (d.factor_params[key] >= 1) return null;
    }
    for (const key of ['fixed_sl', 'trailing_sl', 'be_threshold', 'be_buffer', 'take_profit']) {
      if (d.risk_params[key] >= 1) return null;
    }
    configurationSource = 'repository_profile';
    definition = d;
  }

  // 1. 显式可用性判定 (白名单制):
  // 1.1 显式存在 valid 字段时必须为严格布尔型 true，禁止字符串/数字/假值逃逸
  if (c.valid !== undefined) {
    if (typeof c.valid !== 'boolean' || c.valid !== true) {
      return null;
    }
  }

  // 1.2 显式存在 status 字段时必须为非空字符串且属于明确的可用状态白名单，未识别/空串/异常类型一律视为不可信
  if (c.status !== undefined) {
    if (typeof c.status !== 'string') {
      return null;
    }
    const s = c.status.toLowerCase().trim();
    if (!TRUSTED_CONFIG_STATUS_WHITELIST.includes(s)) {
      return null;
    }
  }

  // 注: 若未提供 status 与 valid 字段，属于完整旧响应兼容路径，继续向下进行必要参数要素完整性校验

  // 2. 检查必要参数容器
  if (!c.factor_params || typeof c.factor_params !== 'object' || Array.isArray(c.factor_params)) return null;
  if (!c.risk_params || typeof c.risk_params !== 'object' || Array.isArray(c.risk_params)) return null;

  const fp = c.factor_params;
  const rp = c.risk_params;

  // 3. 必要关键字段完整性与类型约束 (缺 sweep/TP 等关键字段均判定为配置不完整/不可信)
  if (typeof fp.enable_sweep !== 'boolean') return null;
  if (!isFinitePositiveNumber(fp.hold_hours)) return null;
  if (!isFinitePositiveNumber(fp.wick_threshold)) return null;
  if (!isFinitePositiveNumber(fp.body_threshold)) return null;

  if (!isFinitePositiveNumber(rp.fixed_sl)) return null;
  if (!isFinitePositiveNumber(rp.trailing_sl)) return null;
  if (!isFinitePositiveNumber(rp.be_threshold)) return null;
  if (!isFinitePositiveNumber(rp.take_profit)) return null;
  if (!isFinitePositiveNumber(rp.max_positions)) return null;

  if (!isFinitePositiveNumber(c.leverage)) return null;

  // 4. 版本号必须为有效字符串
  const ver = (typeof c.version === 'string') ? c.version.trim() : '';
  if (!ver) return null;

  const factor = (typeof c.factor === 'string') ? c.factor.trim() : '';
  const factorDisplay = (typeof c.factor_display === 'string') ? c.factor_display.trim() : '';

  return {
    configuration_source: configurationSource,
    runtime_verified: false,
    profile_id: definition ? definition.profile_id : null,
    model_id: definition ? definition.model_id : null,
    clock_policy: definition ? definition.clock_policy : null,
    definition_sha256: definition ? definition.definition_sha256 : null,
    production_param_hash: definition ? definition.production_param_hash : null,
    version: ver,
    factor: factor,
    factor_display: factorDisplay,
    leverage: c.leverage,
    enable_sweep: fp.enable_sweep,
    hold_hours: fp.hold_hours,
    wick_threshold: fp.wick_threshold,
    body_threshold: fp.body_threshold,
    fixed_sl: rp.fixed_sl,
    trailing_sl: rp.trailing_sl,
    be_threshold: rp.be_threshold,
    take_profit: rp.take_profit,
    max_positions: rp.max_positions,
  };
}

function renderParams(dateRef = new Date()) {
  const el = document.getElementById('params-text');
  if (!el) return;
  const cfg = parseTrustedConfig(DATA.config);
  document.querySelectorAll('.spec-card').forEach(card => { card.hidden = !cfg; });
  const pct = function(v) { return isFinitePositiveNumber(v) ? (Math.round(v * 1000) / 10 + '%') : '--'; };

  let mode = '信号模式未知 (无可信运行配置 · 待同步)';
  let line2 = '出场与风控参数未知 (无可信运行配置)';
  let levTxt = '--';
  let versionLine = '<br><span style="opacity:.55">运行配置状态: 未知 / 待同步</span>';
  let hashText = 'PARAM_HASH 未知 (无有效运行参数)';
  let verSubText = '运行配置未知 (无可信源)';
  let posSubText = '杠杆 --';

  if (cfg) {
    mode = cfg.enable_sweep
      ? 'MODE A liquidity sweep (wick&ge;' + pct(cfg.wick_threshold) +
        ') / MODE B clean breakout (body&ge;' + pct(cfg.body_threshold) + ')'
      : '纯 MODE B clean breakout (body&ge;' + pct(cfg.body_threshold) +
        ', wick&ge;' + pct(cfg.wick_threshold) + ') · Mode A 插针已退役';

    line2 = 'HOLD ' + cfg.hold_hours + 'h' +
      ' · dynamic SL 前2根极值±0.3% · hard SL ' + pct(cfg.fixed_sl) +
      ' · trailing ' + pct(cfg.trailing_sl) + ' (BE ' + pct(cfg.be_threshold) + ')' +
      ' · TP ' + pct(cfg.take_profit) +
      ' · maxpos ' + cfg.max_positions;

    levTxt = (Math.round(cfg.leverage * 10) / 10) + 'x';
    posSubText = '杠杆 ' + levTxt;

    // 安全渲染: version 与 factor 采用 esc 转义，防止 HTML 标签与 XSS 注入
    const verSafe = esc(cfg.version);
    const factorPart = (cfg.factor_display || cfg.factor) ? ' · ' + esc(cfg.factor_display || cfg.factor) : '';
    versionLine = '<br><span style="opacity:.75">' +
      (cfg.configuration_source === 'repository_profile' ? '仓库配置 ' : '旧接口配置 ') + verSafe + factorPart + '</span>';

    verSubText = cfg.version + ((cfg.factor_display || cfg.factor) ? ' · ' + (cfg.factor_display || cfg.factor) : '');

    // 展示标签 — 明确其为前端展示派生标签，非生产权威 Rust 15 字段 Param Hash 签名
    hashText = '参数展示标签 (非生产权威PARAM_HASH) · mb1h_h' + cfg.hold_hours +
      '_w' + Math.round(cfg.wick_threshold * 100) +
      '_b' + Math.round(cfg.body_threshold * 100) +
      '_sl' + Math.round(cfg.fixed_sl * 100) +
      '_ts' + Math.round(cfg.trailing_sl * 1000) +
      '_' + levTxt.replace('.0', '') + '_rb1';
  }

  const g = poolGroups();
  const wtxt = poolSyms().map(s => s + ' ' + poolWeight(s)).join(' / ');
  const sess = ['US', 'KR'].filter(k => g[k].length)
    .map(k => { const s = sessionDef(k, dateRef); return k + ' entry ' + s.entryText + ' UTC · 信号截止 ' + s.eodText + ' UTC'; })
    .join(' · ');

  setHTMLIfChanged(el,
    mode + '<br>' + line2 + '<br>' +
    'leverage ' + levTxt + ' · ' + (wtxt || '--') + ' · ' + (sess || '--') +
    versionLine);

  const hashEl = document.getElementById('param-hash-line');
  if (hashEl) {
    hashEl.textContent = hashText;
  }

  const verSub = document.getElementById('params-ver-sub');
  if (verSub) {
    verSub.textContent = verSubText;
  }

  const posSub = document.getElementById('pos-lev-sub');
  if (posSub) {
    posSub.textContent = posSubText;
  }

  const entryWindowsEl = document.getElementById('spec-entry-windows');
  if (entryWindowsEl) {
    const windows = [['US', '美股'], ['KR', '韩股']].map(([market, label]) => {
      const hours = sessionDef(market, dateRef).entryHours;
      const fmt = h => String(h).padStart(2, '0');
      return label + ' ' + hours.map(fmt).join('/') + ' → ' + hours.map(h => fmt(h + 1)).join('/');
    });
    entryWindowsEl.textContent = cfg ? windows.join('；') + ' UTC · K线起点 → 闭合评估' : '开仓时窗待同步';
  }

  // 动态同步到 5 大策略规范卡片 (全部统一基于 cfg 是否可信渲染，缺关键参数一律未知)
  const factorDescEl = document.getElementById('spec-factor-desc');
  if (factorDescEl) {
    factorDescEl.textContent = cfg
      ? `美股与韩股开盘突破 · 持仓上限 ${cfg.hold_hours} 小时`
      : '持仓捕捉窗口未知 (无可信配置)';
  }
  const trigRulesEl = document.getElementById('spec-trigger-rules');
  if (trigRulesEl) {
    trigRulesEl.textContent = cfg
      ? `顺势放量真突破 (实体 Body≥${pct(cfg.body_threshold)}${cfg.enable_sweep === false ? ' · 停用插针扫荡' : ''})`
      : '突破触发规则未知 (无可信配置)';
  }
  const exitRulesEl = document.getElementById('spec-exit-rules');
  if (exitRulesEl) {
    exitRulesEl.textContent = cfg
      ? `持仓 ${cfg.hold_hours}H · 动态SL 前2根极值±0.3% · 硬止损 ${pct(cfg.fixed_sl)} · 止盈 ${pct(cfg.take_profit)}`
      : '出场止盈止损规则未知 (无可信配置)';
  }
  const exitDescEl = document.getElementById('spec-exit-desc');
  if (exitDescEl) {
    exitDescEl.textContent = cfg
      ? `保本损 ${pct(cfg.be_threshold)} · 移动止损 ${pct(cfg.trailing_sl)} · 每日 EOD 强制平仓`
      : '保本损与移动止损规则未知 (无可信配置)';
  }
  const levRulesEl = document.getElementById('spec-leverage-rules');
  if (levRulesEl) {
    if (cfg) {
      const eachPct = Math.round(100 / cfg.max_positions);
      levRulesEl.textContent = `${levTxt} 杠杆 · ${cfg.max_positions} 标的均分 · 各 ${eachPct}%`;
    } else {
      levRulesEl.textContent = '杠杆与分配规则未知 (无可信配置)';
    }
  }
  const levDescEl = document.getElementById('spec-leverage-desc');
  if (levDescEl) {
    levDescEl.textContent = cfg
      ? `持仓上限 ${cfg.max_positions} 标的 · 动态风控熔断保护`
      : '持仓上限未知 (无可信配置)';
  }
}

async function fetchFreshness() {
  const d = await api('/api/data_status');
  if (d) { DATA.freshness = d.ohlcv_1h || []; noteAnswered('freshness'); }
  else if (!holdLastAnswer('freshness', '/api/data_status')) DATA.freshness = [];
}

async function fetchPriceHistory() {
  const d = await api('/api/price_history');
  if (d && !Array.isArray(d) && !d.error) { DATA.priceHistory = d; return true; }
  return false;
}

async function fetchDataCenter() {
  const d = await api('/api/data_center');
  if (d && Array.isArray(d)) { DATA.dataCenter = d; return true; }
  return false;
}

async function fetchSystemStatus() {
  const d = await api('/api/system_status');
  if (d) { DATA.system = d; noteAnswered('system'); }
  else if (!holdLastAnswer('system', '/api/system_status')) DATA.system = {};
}

let marketRadarData = [];

async function fetchMarketRadar() {
  const d = await api('/api/market_radar');
  // P7 修复 (2026-08-22 回炉): 返回成功标志供新鲜度聚合判断
  if (d && Array.isArray(d)) { marketRadarData = d; noteAnswered('radar'); return true; }
  if (!holdLastAnswer('radar', '/api/market_radar')) marketRadarData = [];
  return false;
}

// v6: 三合一市场面板 — 实时价(ccxt) + 24h% + 量能异动 + 状态徽章 + 48h sparkline
// 取代原 TICKERS / MARKET RADAR / 1H PRICE TREND 三个独立面板
// =====================
// RENDER: Markets & Dual-Mode Signals Unified Matrix (2026-08-30)
// =====================
// =====================
// RENDER: Markets & Dual-Mode Signals (电脑端表格 · 手机端自适应卡片)
// =====================
const MKT_STATE = { bull: '放量上破', bear: '放量下破', chop: '低波动', neutral: '震荡' };
function buildSparkSVG(sym, data, c) {
  if (!data || data.length < 2) {
    return '<div class="matrix-spark"></div>';
  }
  const w = 90, h = 24, pad = 1;
  const mn = Math.min(...data), mx = Math.max(...data);
  const range = mx - mn || 1;
  const pts = data.map((v, i) => [
    pad + (i / (data.length - 1)) * (w - pad * 2),
    pad + (1 - (v - mn) / range) * (h - pad * 2)
  ]);
  const line = pts.map((p, i) => (i === 0 ? 'M' : 'L') + p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ');
  const area = line + ` L${w - pad},${h - pad} L${pad},${h - pad} Z`;
  const last = pts[pts.length - 1];
  return `
    <svg class="matrix-spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">
      <defs><linearGradient id="mktGrad_${sym}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${c}" stop-opacity="0.22"/>
        <stop offset="100%" stop-color="${c}" stop-opacity="0"/>
      </linearGradient></defs>
      <path d="${area}" fill="url(#mktGrad_${sym})"/>
      <path d="${line}" stroke="${c}" stroke-width="1.5" fill="none"/>
      <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="1.6" fill="${c}"/>
    </svg>`;
}

const _sparkCache = new Map();
function renderMarkets() {
  const el = document.getElementById('markets-signals-body');
  if (!el) return;
  const symbols = poolSyms();
  const symsKey = symbols.join(',');
  for (const key of _sparkCache.keys()) if (!symbols.includes(key)) _sparkCache.delete(key);

  const tbody = document.getElementById('matrix-tbody');
  const cardsWrap = document.getElementById('matrix-cards');

  // 若骨架未挂载或标的列表发生变化，进行全量骨架初始化
  if (!tbody || !cardsWrap || el.dataset.renderedSyms !== symsKey) {
    let tableHTML = `
      <div class="desktop-only table-wrap">
        <table class="matrix-table">
          <thead>
            <tr>
              <th>标的</th>
              <th>价格</th>
              <th>24 小时</th>
              <th>量能</th>
              <th>走势</th>
              <th>信号 (UTC)</th>
              <th>止损</th>
            </tr>
          </thead>
          <tbody id="matrix-tbody">
    `;
    let cardsHTML = `<div class="mobile-only matrix-cards-wrap" id="matrix-cards">`;

    symbols.forEach(sym => {
      const cname = getAssetDisplayName(sym);
      const cnameHTML = cname ? `<span class="matrix-cname">${cname}</span>` : '';
      tableHTML += `
        <tr data-sym="${sym}">
          <td class="mkt-col-sym">
            <span class="matrix-sym">${sym}</span>
            ${cnameHTML}
            <span class="matrix-w">${poolWeight(sym)}</span>
          </td>
          <td class="mkt-col-price"><span class="matrix-price">--</span></td>
          <td class="mkt-col-chg"><span class="matrix-chg">--</span></td>
          <td class="mkt-col-vol"></td>
          <td class="mkt-col-spark"><div class="matrix-spark"></div></td>
          <td class="mkt-col-sig"></td>
          <td class="mkt-col-sl"></td>
        </tr>
      `;
      cardsHTML += `
        <div class="mkt-card-mobile" data-sym="${sym}">
          <div class="mkt-card-row1">
            <div style="display:flex;align-items:center;gap:6px">
              <span class="matrix-sym">${sym}</span>
              ${cnameHTML}
              <span class="matrix-w">${poolWeight(sym)}</span>
              <span class="mkt-surge-box"></span>
            </div>
            <div style="text-align:right">
              <span class="matrix-price">--</span>
              <div class="mkt-quote-lbl">--</div>
              <span class="matrix-chg" style="margin-left:4px">--</span>
            </div>
          </div>
          <div class="mkt-card-row2">
            <div class="mkt-card-spark-box" style="width:90px;height:24px"><div class="matrix-spark"></div></div>
            <div style="display:flex;align-items:center;gap:6px">
              <span class="matrix-signal-pill flat">信号未知</span>
              <span class="mkt-sl-box">--</span>
            </div>
          </div>
        </div>
      `;
    });

    tableHTML += `</tbody></table></div>`;
    cardsHTML += `</div>`;
    el.innerHTML = tableHTML + cardsHTML;
    el.dataset.renderedSyms = symsKey;
  }

  // In-place 局部更新各标的数值与状态，杜绝整块 DOM 重建闪烁
  const currentTbody = document.getElementById('matrix-tbody');
  const currentCardsWrap = document.getElementById('matrix-cards');
  if (!currentTbody || !currentCardsWrap) return;

  symbols.forEach(sym => {
    const live = DATA.prices[sym];
    const rad = marketRadarData.find(r => r.symbol === sym) || {};
    const price = (live && live.last) || rad.price || 0;
    const chg24 = live && live.change_24h != null ? live.change_24h : (rad.ret_24h != null ? rad.ret_24h : null);
    const quoteLabel = live && live.source === 'persisted_1h_candle'
      ? ((live.venue || '未知来源') + ' · 1H参考' + (live.stale ? ' · 陈旧' : ''))
      : (live && live.venue ? live.venue : '来源待核');
    const quoteNote = esc(quoteLabel + (live && live.event_time ? ' · ' + live.event_time : ''));

    let priceFlash = '';
    const prev = prevPrices[sym];
    if (prev !== undefined && prev !== price && price > 0) {
      priceFlash = price > prev ? 'price-up' : 'price-down';
    }
    if (price > 0) prevPrices[sym] = price;

    // Sparkline
    const data = DATA.priceHistory[sym];
    const sparkRevision = JSON.stringify([data || [], poolColor(sym)]);
    if (!_sparkCache.has(sym) || _sparkCache.get(sym).revision !== sparkRevision) {
      _sparkCache.set(sym, {revision: sparkRevision, html: buildSparkSVG(sym, data, poolColor(sym))});
    }
    const sparkHTML = _sparkCache.get(sym).html;

    // Factor / Signal
    const factor = (DATA.factors || []).find(f => f.symbol === sym) || {};
    const sig = factor.signal || 'UNKNOWN';
    let sigPillCls = 'flat', sigText = sig === 'FLAT' ? '等信号' : '信号未知';
    if (sig === 'LONG') { sigPillCls = 'long'; sigText = '看多'; }
    else if (sig === 'SHORT') { sigPillCls = 'short'; sigText = '看空'; }

    const barTime = factor.bar ? String(factor.bar).replace('T', ' ').slice(5, 16) : '--';
    const slText = factor.sl_price ? fmtPrice(factor.sl_price) : '--';

    const badge = rad.badge || 'unknown';
    const surgeHTML = rad.vol_surge ? `<span class="matrix-surge">${fmt(rad.vol_surge, 1)}x</span>` : '';

    const priceFormatted = price > 0 ? fmtPrice(price) : '--';
    const chgFormatted = Number.isFinite(chg24) ? (chg24 >= 0 ? '+' : '') + fmt(chg24, 2) + '%' : '未知';
    const chgCls = 'matrix-chg ' + (chg24 >= 0 ? 'pos' : 'neg');

    // 1. 更新电脑端表格行
    const row = currentTbody.querySelector(`tr[data-sym="${sym}"]`);
    if (row) {
      const priceEl = row.querySelector('.matrix-price');
      if (priceEl) {
        if (priceEl.textContent !== priceFormatted) priceEl.textContent = priceFormatted;
        if (priceFlash) {
          priceEl.classList.remove('price-up', 'price-down');
          priceEl.classList.add(priceFlash);
          setTimeout(() => priceEl.classList.remove('price-up', 'price-down'), 1200);
        }
      }
      const chgEl = row.querySelector('.matrix-chg');
      if (chgEl && (chgEl.textContent !== chgFormatted || chgEl.className !== chgCls)) {
        chgEl.textContent = chgFormatted;
        chgEl.className = chgCls;
      }
      const volCell = row.querySelector('.mkt-col-vol');
      if (volCell) {
        const volHTML = `${surgeHTML}<span class="matrix-badge ${badge}">${MKT_STATE[badge] || '未知'}</span>`;
        if (volCell.innerHTML !== volHTML) volCell.innerHTML = volHTML;
      }
      const sparkCell = row.querySelector('.mkt-col-spark');
      if (sparkCell && sparkCell.dataset.revision !== sparkRevision) {
        sparkCell.innerHTML = sparkHTML;
        sparkCell.dataset.revision = sparkRevision;
      }
      const sigCell = row.querySelector('.mkt-col-sig');
      if (sigCell) {
        const sigHTML = `<span class="matrix-signal-pill ${sigPillCls}">${sigText}</span><span class="matrix-meta-sub" style="margin-left:6px">K线 ${barTime}</span>`;
        if (sigCell.innerHTML !== sigHTML) sigCell.innerHTML = sigHTML;
      }
      const slCell = row.querySelector('.mkt-col-sl');
      if (slCell) {
        const slHTML = `<span style="color: ${factor.sl_price ? 'var(--red)' : 'var(--text3)'}">${factor.sl_price ? slText : '待触发'}</span>`;
        if (slCell.innerHTML !== slHTML) slCell.innerHTML = slHTML;
      }
      const wEl = row.querySelector('.matrix-w');
      if (wEl && wEl.textContent !== poolWeight(sym)) wEl.textContent = poolWeight(sym);
    }

    // 2. 更新手机端卡片
    const card = currentCardsWrap.querySelector(`.mkt-card-mobile[data-sym="${sym}"]`);
    if (card) {
      const cardPriceEl = card.querySelector('.matrix-price');
      if (cardPriceEl) {
        if (cardPriceEl.textContent !== priceFormatted) cardPriceEl.textContent = priceFormatted;
        if (priceFlash) {
          cardPriceEl.classList.remove('price-up', 'price-down');
          cardPriceEl.classList.add(priceFlash);
          setTimeout(() => cardPriceEl.classList.remove('price-up', 'price-down'), 1200);
        }
        if (cardPriceEl.title !== quoteNote) cardPriceEl.title = quoteNote;
      }
      const qLbl = card.querySelector('.mkt-quote-lbl');
      if (qLbl && qLbl.textContent !== quoteLabel) qLbl.textContent = quoteLabel;

      const cardChgEl = card.querySelector('.matrix-chg');
      if (cardChgEl && (cardChgEl.textContent !== chgFormatted || cardChgEl.className !== chgCls)) {
        cardChgEl.textContent = chgFormatted;
        cardChgEl.className = chgCls;
      }
      const surgeBox = card.querySelector('.mkt-surge-box');
      if (surgeBox && surgeBox.innerHTML !== surgeHTML) surgeBox.innerHTML = surgeHTML;

      const cardSparkBox = card.querySelector('.mkt-card-spark-box');
      if (cardSparkBox && cardSparkBox.dataset.revision !== sparkRevision) {
        cardSparkBox.innerHTML = sparkHTML;
        cardSparkBox.dataset.revision = sparkRevision;
      }
      const pillEl = card.querySelector('.matrix-signal-pill');
      if (pillEl) {
        if (pillEl.className !== `matrix-signal-pill ${sigPillCls}`) pillEl.className = `matrix-signal-pill ${sigPillCls}`;
        if (pillEl.textContent !== sigText) pillEl.textContent = sigText;
      }
      const slBox = card.querySelector('.mkt-sl-box');
      if (slBox) {
        const expColor = factor.sl_price ? 'var(--red)' : 'var(--text4)';
        const expText = factor.sl_price ? '止损 ' + slText : 'K线 ' + barTime;
        if (slBox.style.color !== expColor) slBox.style.color = expColor;
        if (slBox.textContent !== expText) slBox.textContent = expText;
      }
      const wEl = card.querySelector('.matrix-w');
      if (wEl && wEl.textContent !== poolWeight(sym)) wEl.textContent = poolWeight(sym);
    }
  });
}
function renderFactorGauges() {
  renderMarkets();
}

// v6: 阶段条 + SESSION 详情 (原 SESSION & PARAMS 面板的状态逻辑, 输出到 phase bar)
// Calendar is read-only server data. Never infer a valid market from missing data.
function calendarView(market, now = new Date()) {
  const calendar = DATA.system && DATA.system.calendar;
  if (!calendar || !calendar.markets || typeof calendar.asof !== 'string') return null;
  const at = Date.parse(calendar.asof.replace(' ', 'T') + 'Z');
  if (!Number.isFinite(at) || now.getTime() < at || now.getTime() - at > 120000) return null;
  const row = calendar.markets[market];
  return row && row.valid === true ? row : null;
}
function utcTime(stamp) { return stamp ? stamp.slice(11, 16) + ' UTC' : '--'; }
function utcMillis(stamp) { return Date.parse(stamp.replace(' ', 'T') + 'Z'); }
function evaluationHours(market, dateRef) {
  const cfg = parseTrustedConfig(DATA.config);
  if (!cfg || !Number.isInteger(cfg.hold_hours) || cfg.hold_hours > 24) return [];
  const S = sessionDef(market, dateRef || new Date());
  return Array.from({length: S.entryHours.at(-1) + cfg.hold_hours - S.entryHours[0]},
    (_, i) => S.entryHours[0] + 1 + i);
}
// The hours a new position can open: the close of each signal bar. Later checks only manage what is held.
function entryCloseHours(market, dateRef) {
  if (!evaluationHours(market, dateRef).length) return [];
  return sessionDef(market, dateRef).entryHours.map(hour => hour + 1);
}
function renderDayRuler(now = new Date()) {
  const el = document.getElementById('day-ruler');
  if (!el) return;
  const today = now.toISOString().slice(0, 10);
  const dayStart = Date.parse(today + 'T00:00:00Z');
  const pad = hour => String(hour % 24).padStart(2, '0');
  const at = hour => (hour / 24 * 100).toFixed(2) + '%';
  const lane = (market, name) => {
    const row = calendarView(market, now);
    const session = row && (row.sessions || []).find(day => day.date === today);
    if (!row) return '<div class="ruler-lane"><span class="ruler-note">日历未同步</span></div>';
    // The payload starts at the market's own date, so a session already past drops out of the list.
    if (!session) return '<div class="ruler-lane"><span class="ruler-note">' + (row.date > today ? '今天不再开盘' : '今天休市') + '</span></div>';
    const hourOf = stamp => (utcMillis(stamp) - dayStart) / 3600000;
    const open = hourOf(session.open_utc), close = hourOf(session.close_utc);
    const eod = hourOf(session.engine_eod_utc);
    const dots = entryCloseHours(market, today).filter(hour => hour < eod).map(hour =>
      '<i class="ruler-dot" style="left:' + at(hour) + '" title="' + name + '可入场 UTC ' + pad(hour) + ':00，北京 ' + pad(hour + 8) + ':00"></i>').join('');
    return '<div class="ruler-lane"><span class="ruler-session" style="left:' + at(open) + ';width:' + at(close - open) +
      '" title="' + name + '开盘 UTC ' + utcTime(session.open_utc) + ' 到 ' + utcTime(session.close_utc) + '"></span>' + dots + '</div>';
  };
  const ticks = shift => [0, 6, 12, 18, 24].map(hour => '<span style="left:' + at(hour) + '">' + pad(hour + shift) + '</span>').join('');
  const nowHour = (now.getTime() - dayStart) / 3600000;
  const html = '<div class="ruler-row"><span>UTC</span><div class="ruler-ticks">' + ticks(0) + '</div></div>' +
    '<div class="ruler-row"><div class="ruler-names"><span>韩股</span><span>美股</span></div><div class="ruler-tracks">' +
    lane('KR', '韩股') + lane('US', '美股') + '<i class="ruler-now" style="left:' + at(nowHour) + '"></i></div></div>' +
    '<div class="ruler-row"><span>北京</span><div class="ruler-ticks">' + ticks(8) + '</div></div>';
  if (el.innerHTML !== html) el.innerHTML = html;
}
function renderSessionPanel() {
  const now = new Date(), h = now.getUTCHours();
  const groups = poolGroups(), lines = [], states = [];
  ['KR', 'US'].forEach(k => {
    const row = calendarView(k, now), badge = document.getElementById(k === 'KR' ? 'sess-kr' : 'sess-us');
    let state = '日历未同步', cls = 'dim';
    if (row) {
      if (!row.trading_day) state = '休市';
      else if (now.getTime() < utcMillis(row.open_utc)) state = '盘前';
      else if (now.getTime() >= utcMillis(row.engine_eod_utc)) state = '已过引擎收盘时点';
      else {
        state = !evaluationHours(k, now).length ? '策略参数未同步' : entryCloseHours(k, now).includes(h) ? '入场时段' : '开盘中';
        cls = 'amber';
      }
    }
    if (badge) { badge.className = 'sess-badge ' + (row && row.state === 'OPEN' ? 'open' : 'closed');
      badge.textContent = (k === 'KR' ? '韩股 ' : '美股 ') + (!row ? '日历未同步' : row.state === 'OPEN' ? '交易中' : row.state === 'PRE' ? '盘前' : '休市'); }
    if (!groups[k].length) return;
    states.push({state, cls});
    lines.push('<b>' + k + '</b>: ' + state + ' · 信号K线 ' + sessionDef(k, now).entryText + ' UTC（动态）');
    if (row && row.trading_day) lines.push('正股 ' + utcTime(row.open_utc) + '—' + utcTime(row.close_utc) +
      (row.reason === 'early_close' ? '（提前收盘）' : '') + ' · 引擎收盘规则 ' + utcTime(row.engine_eod_utc));
  });
  const best = states.find(x => x.cls === 'amber') || states[0] || {state:'池为空',cls:'dim'};
  const pill = document.getElementById('phase-pill');
  if (pill) { pill.textContent = best.state; pill.className = 'phase-pill ' + best.cls; }
  const ny = document.getElementById('phase-ny');
  if (ny) { try { ny.textContent = '纽约 ' + new Intl.DateTimeFormat('en-GB', {timeZone:'America/New_York', hour:'2-digit', minute:'2-digit', hour12:false}).format(now); }
    catch (_) { ny.textContent = '纽约 --:--'; } }
  const detail = document.getElementById('session-detail');
  if (detail) detail.innerHTML = lines.join('<br>');
}

// =====================
// HELPERS
// =====================
const fmt = (n, d=2) => n != null ? Number(n).toFixed(d) : '--';
// P1-6: 统一空状态
const emptyHTML = (text) => `<div class="empty-state"><span class="es-icon">◌</span>${text}</div>`;
function fmtPrice(n) {
  if (n == null) return '--';
  if (n >= 1000) return Number(n).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2});
  if (n >= 1) return Number(n).toFixed(3);
  return Number(n).toFixed(6);
}
function fmtCompact(n) {
  if (n == null) return '--';
  const a = Math.abs(n);
  if (a >= 1e9) return (n/1e9).toFixed(2)+'B';
  if (a >= 1e6) return (n/1e6).toFixed(2)+'M';
  if (a >= 1e3) return (n/1e3).toFixed(1)+'K';
  return fmt(n, 2);
}
const BLOCKS = '▁▂▃▄▅▆▇█';
function sparkline(arr) {
  if (!arr || arr.length < 2) return '';
  const mn = Math.min(...arr), mx = Math.max(...arr);
  const range = mx - mn || 1;
  return arr.map(v => BLOCKS[Math.round((v - mn) / range * 7)]).join('');
}

// =====================
// SVG: EQUITY CHART
// =====================
// Store points globally for tooltip
let eqChartPoints = [];
let eqChartW = 280;
let eqChartH = 48;
let eqChartMn = 0;
let eqChartRange = 1;

let _equityChartRevision = null;
function renderEquityChart() {
  const svg = document.getElementById('eq-chart');
  const data = DATA.equityHistory;
  if (!svg || !data || data.length < 2) return;
  const revision = JSON.stringify([data, svg.clientWidth, svg.clientHeight, DATA.baseCapital, DATA.equity < DATA.baseCapital]);
  if (revision === _equityChartRevision) return;
  _equityChartRevision = revision;
  eqChartW = svg.clientWidth || 280;
  eqChartH = svg.clientHeight || 48;
  const pad = 3;
  // Only use actual data for Y range — don't include baseCapital
  // so small fluctuations are visible
  const dataMin = Math.min(...data);
  const dataMax = Math.max(...data);
  const dataRange = dataMax - dataMin;
  // Add 20% padding top/bottom, but at least 0.5 USDT
  const padVal = Math.max(dataRange * 0.15, 0.5);
  eqChartMn = dataMin - padVal;
  const mx = dataMax + padVal;
  eqChartRange = mx - eqChartMn || 1;

  eqChartPoints = data.map((v, i) => {
    const x = pad + (i / (data.length - 1)) * (eqChartW - pad * 2);
    const y = pad + (1 - (v - eqChartMn) / eqChartRange) * (eqChartH - pad * 2);
    return [x, y, v];
  });

  const linePath = eqChartPoints.map((p, i) => (i === 0 ? 'M' : 'L') + p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ');
  const areaPath = linePath + ` L${(eqChartW-pad).toFixed(1)},${eqChartH-pad} L${pad},${eqChartH-pad} Z`;
  const lastPt = eqChartPoints[eqChartPoints.length - 1];
  const isNeg = DATA.equity < DATA.baseCapital;
  const color = isNeg ? 'red' : 'green';
  const gradId = isNeg ? 'eqGradRed' : 'eqGradGreen';

  const baseY = pad + (1 - (DATA.baseCapital - eqChartMn) / eqChartRange) * (eqChartH - pad * 2);

  svg.innerHTML = `
    <defs>
      <linearGradient id="eqGradGreen" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#34D399" stop-opacity="0.25"/>
        <stop offset="100%" stop-color="#34D399" stop-opacity="0"/>
      </linearGradient>
      <linearGradient id="eqGradRed" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#FB7185" stop-opacity="0.25"/>
        <stop offset="100%" stop-color="#FB7185" stop-opacity="0"/>
      </linearGradient>
    </defs>
    <line x1="0" y1="${baseY.toFixed(1)}" x2="${eqChartW}" y2="${baseY.toFixed(1)}" class="eq-baseline" stroke="rgba(255,255,255,0.12)" stroke-dasharray="2 2" stroke-width="1"/>
    <text x="${(eqChartW-2)}" y="${(baseY-3).toFixed(1)}" class="eq-baseline-label" fill="#94A3B8" font-size="8" text-anchor="end">$${fmt(DATA.baseCapital, 0)}</text>
    <path d="${areaPath}" fill="url(#${gradId})" stroke="none"/>
    <path d="${linePath}" class="eq-chart-line ${isNeg ? 'neg' : ''}" fill="none" stroke="${isNeg ? '#FB7185' : '#34D399'}" stroke-width="1.5"/>
    <circle cx="${lastPt[0].toFixed(1)}" cy="${lastPt[1].toFixed(1)}" r="2.5" class="eq-chart-dot ${isNeg ? 'neg' : ''}" fill="${isNeg ? '#FB7185' : '#34D399'}"/>
    <rect x="0" y="0" width="${eqChartW}" height="${eqChartH}" fill="transparent" id="eq-hover-zone"/>
  `;

  // Tooltip interaction
  const hoverZone = svg.querySelector('#eq-hover-zone');
  const tooltip = document.getElementById('eq-tooltip');
  const svgRect = () => svg.getBoundingClientRect();
  const parentRect = () => svg.parentElement.getBoundingClientRect();

  hoverZone.addEventListener('mousemove', (e) => {
    const sr = svgRect();
    const xRatio = (e.clientX - sr.left) / sr.width;
    const dataIdx = Math.round(xRatio * (eqChartPoints.length - 1));
    const pt = eqChartPoints[Math.max(0, Math.min(eqChartPoints.length - 1, dataIdx))];
    if (!pt) return;
    const val = pt[2];
    // v6.4: 未注资 (base=0/undefined) 时除零得 Infinity — 隐藏 tooltip 而非显示 +Infinity%
    if (!DATA.baseCapital) { tooltip.style.display = 'none'; return; }
    const pct = ((val / DATA.baseCapital - 1) * 100);
    tooltip.style.display = 'block';
    tooltip.style.left = (pt[0] + 8) + 'px';
    tooltip.style.top = (pt[1] - 20) + 'px';
    tooltip.innerHTML = `$${fmt(val, 2)} <span style="color:${pct >= 0 ? 'var(--green)' : 'var(--red)'}">${pct >= 0 ? '+' : ''}${fmt(pct, 2)}%</span>`;
  });
  hoverZone.addEventListener('mouseleave', () => {
    tooltip.style.display = 'none';
  });
}

// =====================
// SVG: FACTOR GAUGE
// =====================


// =====================

// =====================
// RENDER: Stats Bar (data-driven)
// =====================
function renderStats() {
  const s = DATA.stats;
  // v6.4 复审: 接口失败一轮会返回 {} — 不设防则渲染 undefined/NaN
  if (!s || typeof s.total_trades !== 'number') {
    for (const id of ['stat-trades', 'stat-winrate', 'stat-pf', 'stat-avgwin', 'stat-avgloss', 'stat-fees']) {
      const el = document.getElementById(id);
      el.textContent = '未知';
      if (el.nextElementSibling) el.nextElementSibling.textContent = '统计不可用';
    }
    return;
  }
  const fees=s.ledger_costs && s.ledger_costs.fees;
  const feeEl=document.getElementById('stat-fees');
  if(feeEl)feeEl.textContent=fees && fees.valid === true ? ledgerTotalMoney(fees.total) : '记录不全';
  const coverage=document.getElementById('stat-fees-coverage');
  if(coverage)coverage.textContent=fees && fees.valid === true ? '手续费，'+fees.records+' 笔' : '待检查账本费用记录';
  const winRate = s.total_trades > 0 ? (s.wins / s.total_trades * 100) : 0;

  document.getElementById('stat-trades').textContent = s.total_trades;
  document.getElementById('stat-trades').nextElementSibling.textContent = '笔，自 ' + (s.since_date || '--');
  document.getElementById('stat-winrate').textContent = fmt(winRate, 1) + '%';
  document.getElementById('stat-winrate').className = 'stat-cell-val neutral';
  document.querySelector('#stat-winrate').nextElementSibling.textContent = '胜率，' + s.wins + ' 赚 ' + s.losses + ' 亏';

  // v6: PROFIT FACTOR — 总盈利/总亏损 (替换原 REALIZED PnL, 总盈亏已在 EQUITY 面板展示)
  const grossWin = s.gross_win;
  const grossLoss = s.gross_loss;
  const pfEl = document.getElementById('stat-pf');
  if (grossLoss > 0) {
    const pf = grossWin / grossLoss;
    pfEl.textContent = fmt(pf, 2);
    pfEl.className = 'stat-cell-val ' + (pf >= 1 ? 'pos' : 'neg');
  } else {
    pfEl.textContent = grossWin > 0 ? '∞' : '--';
    pfEl.className = 'stat-cell-val ' + (grossWin > 0 ? 'pos' : 'neutral');
  }
  pfEl.nextElementSibling.textContent = '盈亏比，$' + fmt(grossWin, 0) + ' / $' + fmt(grossLoss, 0);

  const awEl = document.getElementById('stat-avgwin');
  awEl.textContent = '+$' + fmt(s.avg_win, 2);
  awEl.className = 'stat-cell-val pos';
  document.querySelector('#stat-avgwin').nextElementSibling.textContent = '平均赚，' + s.wins + ' 笔';

  const alEl = document.getElementById('stat-avgloss');
  alEl.textContent = '-$' + fmt(Math.abs(s.avg_loss), 2);
  alEl.className = 'stat-cell-val neg';
  document.querySelector('#stat-avgloss').nextElementSibling.textContent = '平均亏，' + s.losses + ' 笔';
}

// =====================
// RENDER: Equity (dynamic, with flash)
// =====================
function computeLiveDynamicEquity() {
  if (DATA.equity == null) return null;
  if (!DATA.positions || Object.keys(DATA.positions).length === 0) {
    return DATA.equity;
  }
  let deltaPnl = 0;
  let hasValidPos = false;
  for (const sym in DATA.positions) {
    const pos = DATA.positions[sym];
    const qty = parseFloat(pos.quantity) || 0;
    const entryPx = parseFloat(pos.entry_price) || 0;
    const curPx = parseFloat(pos.current_price) || entryPx;
    if (qty > 0 && entryPx > 0) {
      hasValidPos = true;
      const side = pos.side || 'long';
      const livePnl = (side === 'long') ? (curPx - entryPx) * qty : (entryPx - curPx) * qty;
      const snapshotPnl = parseFloat(pos.pnl) || 0;
      deltaPnl += (livePnl - snapshotPnl);
    }
  }
  return hasValidPos ? (DATA.equity + deltaPnl) : DATA.equity;
}

function renderEquity() {
  const eq = computeLiveDynamicEquity();
  const base = DATA.baseCapital;
  if (eq == null || base == null || !Number.isFinite(eq) || !Number.isFinite(base)) {
    for (const id of ['eq-val', 'eq-pct', 'eq-base-val', 'eq-pos-count']) document.getElementById(id).textContent = '未知 / 待同步';
    const pill = document.getElementById('eq-base-pill');
    if (pill) { pill.textContent = '未知'; pill.className = 'pill'; }
    return;
  }
  const pnlPct = base > 0 ? ((eq / base - 1) * 100) : 0;
  const isPos = pnlPct >= 0;

  const eqEl = document.getElementById('eq-val');
  eqEl.textContent = '$' + fmt(eq, 2);

  // Flash animation on change
  let eqFlash = '';
  if (prevEquity !== null && Math.abs(prevEquity - eq) > 0.001) {
    eqFlash = eq > prevEquity ? 'eq-up' : 'eq-down';
  }
  eqEl.className = 'equity-val ' + eqFlash + (isPos ? '' : ' neg');
  prevEquity = eq;

  const pctEl = document.getElementById('eq-pct');
  pctEl.textContent = (isPos ? '+' : '') + fmt(pnlPct, 2) + '%';
  pctEl.className = 'equity-pct ' + (isPos ? 'pos' : 'neg');

  // Base info
  const pnlDiff = eq - base;
  const baseEl = document.querySelector('#eq-val').parentElement.parentElement.querySelector('.equity-base');
  if (baseEl) {
    const baseValEl = baseEl.querySelector('#eq-base-val');
    if (baseValEl) baseValEl.textContent = '基准 $' + fmt(base, 2);
    const pill = baseEl.querySelector('.pill');
    if (pill) {
      pill.textContent = (pnlDiff >= 0 ? '+' : '-') + '$' + fmt(Math.abs(pnlDiff), 2);
      pill.className = 'pill ' + (pnlDiff >= 0 ? 'pos' : 'neg');
    }
    const posCnt = baseEl.querySelector('#eq-pos-count');
    if (posCnt) posCnt.textContent = '持仓 ' + Object.keys(DATA.positions).length;
  }
}

// =====================
// RENDER: Trades (v6: 新增 PNL$ 与出场原因 EXIT 徽章)
// =====================
const EXIT_NAME = { SL: '止损', TP: '止盈', TRL: '移动止盈', BE: '保本', TMO: '到时', EOD: '收盘', SIG: '反向信号', RISK: '风控', DEC: '衰减', BF: '补记' };
const EXIT_MAP = {
  stop_loss: 'SL', fixed_sl: 'SL', exchange_sl: 'SL',
  take_profit: 'TP',
  trailing_sl: 'TRL', trailing_stop: 'TRL',
  breakeven_sl: 'BE', breakeven: 'BE',
  timeout: 'TMO', eod: 'EOD',
  signal: 'SIG', reversal_signal: 'SIG',
  risk_stop: 'RISK', alpha_decay: 'DEC',
  unknown_backfill: 'BF'
};
function exitBadge(t) {
  const code = EXIT_MAP[t.exit_type];
  return code ? `<span class="exit-badge exit-${code}">${EXIT_NAME[code]}</span>` : '<span style="color:var(--text3)">--</span>';
}
function renderTrades() {
  // All current-position displays share the validated account snapshot.
  const open = DATA.positionValid === true
    ? Object.entries(DATA.positions || {}).map(([symbol, position]) => ({ ...position, symbol })) : [];
  const closedFailed = DATA.tradesStatus === 'error';
  const subEl = document.getElementById('trades-sub');
  if (subEl) subEl.textContent = (DATA.positionValid ? '持仓 ' + open.length + ' 笔' : '持仓未同步') +
    (closedFailed ? '，成交记录读取失败' : '，最近 ' + Math.min(8, (DATA.trades || []).length) + ' 笔平仓');
  let html = '';
  let cards = '';
  // Open positions first
  open.forEach(p => {
    const isLong = p.side === 'long';
    const t = p.entry_time ? esc(p.entry_time.slice(5, 16).replace('T', ' ')) : '--';
    html += `<tr>
      <td>${t}</td>
      <td>${esc(p.symbol)}</td>
      <td class="${isLong ? 'side-long' : 'side-short'}">${isLong ? '多' : '空'}</td>
      <td>${fmtPrice(p.entry_price)}</td>
      <td>--</td>
      <td>--</td>
      <td>--</td>
      <td>未结算</td>
      <td><span class="tag-open">持仓中</span></td>
    </tr>`;
    cards += `<div class="trade-card">
      <div class="tc-top"><span class="tc-sym">${esc(p.symbol)}</span>
        <span class="${isLong ? 'side-long' : 'side-short'}">${isLong ? '多' : '空'}</span>
        <span class="tc-time">${t}</span></div>
      <div class="tc-bottom"><span>入场 ${fmtPrice(p.entry_price)}</span><span class="tag-open">持仓中</span></div>
    </div>`;
  });
  // Recent closed trades
  (DATA.trades || []).slice(0, 8).forEach(t => {
    const time = t.ts ? esc(t.ts.slice(5, 16).replace('T', ' ')) : '--';
    const isLong = t.direction === '1' || t.direction === 'LONG' || t.direction === 'long';
    const entry = t.entry_price || 0;
    const exit = t.exit_price || 0;
    const pnlPct=typeof t.pnl_pct === 'number' && Number.isFinite(t.pnl_pct) ? t.pnl_pct*100 : null;
    const isPnlPos=typeof t.pnl === 'number' && t.pnl >= 0;
    const pctText=pnlPct == null ? '—' : (pnlPct >= 0 ? '+' : '')+fmt(pnlPct,2)+'%';
    const pnlUsd = typeof t.pnl === 'number' && Number.isFinite(t.pnl) ? (t.pnl >= 0 ? '+$' : '-$') + Math.abs(t.pnl).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}) : '缺记录';
    html += `<tr>
      <td>${time}</td>
      <td>${esc(t.symbol || '--')}</td>
      <td class="${isLong ? 'side-long' : 'side-short'}">${isLong ? '多' : '空'}</td>
      <td>${fmtPrice(entry)}</td>
      <td>${fmtPrice(exit)}</td>
      <td class="${isPnlPos ? 'pnl-pos' : 'pnl-neg'}">${pctText}</td>
      <td class="${isPnlPos ? 'pnl-pos' : 'pnl-neg'}">${pnlUsd}</td>
      <td>${ledgerMoney(t.fee_total)}</td>
      <td>${exitBadge(t)}</td>
    </tr>`;
    cards += `<div class="trade-card">
      <div class="tc-top"><span class="tc-sym">${esc(t.symbol || '--')}</span>
        <span class="${isLong ? 'side-long' : 'side-short'}">${isLong ? '多' : '空'}</span>
        ${exitBadge(t)}
        <span class="tc-time">${time}</span></div>
      <div class="tc-bottom"><span>${fmtPrice(entry)} → ${fmtPrice(exit)}</span>
        <span class="${isPnlPos ? 'pnl-pos' : 'pnl-neg'}">${pnlUsd} (${pctText})</span></div>
      <div class="trade-costs"><span>手续费 ${ledgerMoney(t.fee_total)}</span></div>
    </div>`;
  });
  if (closedFailed) {
    html += '<tr><td colspan="9">' + emptyHTML('成交记录读取失败') + '</td></tr>';
    cards += emptyHTML('成交记录读取失败');
  }
  setHTMLIfChanged(document.getElementById('trades-body'), html || `<tr><td colspan="9" style="text-align:center;border:none">${emptyHTML('暂无交易记录 — 系统待命')}</td></tr>`);
  const cardsEl = document.getElementById('trades-cards');
  if (cardsEl) setHTMLIfChanged(cardsEl, cards || emptyHTML('暂无交易记录 — 系统待命'));
}
function renderPositions() {
  if (!DATA.positionValid) {
    setHTMLIfChanged(document.getElementById('pos-body'), emptyHTML('持仓状态未知 / 账本不可用'));
    return;
  }
  const held = Object.keys(DATA.positions || {}).filter(sym => DATA.positions[sym].quantity > 0);
  if (!held.length) {
    setHTMLIfChanged(document.getElementById('pos-body'), '<p class="pos-empty">空仓，等下一次机会。</p>');
    return;
  }
  let html = '<div class="pos-container">';
  held.forEach(sym => {
    const p = { ...DATA.positions[sym] };
    const live = DATA.prices[sym];
    const curPrice = p.current_price || (live && live.last) || 0;
    if (curPrice > 0 && p.entry_price > 0) {
      const isLong = p.side === 'long';
      p.pnl = isLong ? (curPrice - p.entry_price) * p.quantity : (p.entry_price - curPrice) * p.quantity;
      p.pnl_pct = isLong ? (curPrice / p.entry_price - 1) * 100 : (1 - curPrice / p.entry_price) * 100;
      p.current_price = curPrice;
      p.current_value = curPrice * p.quantity;
    }
    const sideClass = p.side === 'long' ? 'long' : 'short';
    const isPnlPos = p.pnl >= 0;
    let pnlFlash = '';
    const prevP = prevPnl[sym];
    if (prevP !== undefined && Math.abs(prevP - p.pnl) > 0.001) {
      pnlFlash = p.pnl > prevP ? 'flash-up' : 'flash-down';
    }
    prevPnl[sym] = p.pnl;
    const stopGap = p.sl_price && curPrice > 0 ? (p.side === 'long' ? curPrice - p.sl_price : p.sl_price - curPrice) / curPrice * 100 : null;
    const stopRoom = stopGap == null ? '' : stopGap > 0 ? '，还差 ' + fmt(stopGap, 1) + '%' : '，已越过';
    const levels = (p.tp_price || p.sl_price)
      ? `<div class="pos-levels"><span>止损 ${p.sl_price ? fmtPrice(p.sl_price) : '未知'}${stopRoom}</span><span>止盈 ${p.tp_price ? fmtPrice(p.tp_price) : '引擎规则'}</span></div>`
      : '';
    html += `<div class="pos-col active-${sideClass}">
      <div class="pos-col-sym"><span>${esc(sym)}</span><span class="pos-col-side ${sideClass}">${p.side === 'long' ? '多' : '空'}</span></div>
      <div class="pos-col-pnl ${isPnlPos ? 'pos' : 'neg'} ${pnlFlash}">${isPnlPos ? '+' : '-'}$${fmt(Math.abs(p.pnl), 2)} (${isPnlPos ? '+' : ''}${fmt(p.pnl_pct, 2)}%)</div>
      <div class="pos-col-grid">
        <span>数量</span><span class="pos-col-val">${fmt(p.quantity, 3)}</span>
        <span>持仓</span><span class="pos-col-val">${esc(p.hold_str)}</span>
        <span>开仓</span><span class="pos-col-val">${fmtPrice(p.entry_price)}</span>
        <span>现价</span><span class="pos-col-val">${fmtPrice(curPrice)}</span>
      </div>
      ${levels}
    </div>`;
  });
  html += '</div>';
  const el = document.getElementById('pos-body');
  if (el) setHTMLIfChanged(el, html);
}

// =====================
// RENDER: Risk
// =====================
// =====================
// RENDER: Risk
// =====================
// =====================
// RENDER: Risk (防 NaN / undefined 兜底)
// =====================
function renderRisk() {
  const d = DATA.risk || {};
  const el = document.getElementById('risk-body');
  if (!el) return;

  if (d.valid !== true) {
    setHTMLIfChanged(el, '<div class="risk-status-pill suspended">风险状态未确认：' + esc(d.error || '正在读取数据') + '</div>');
    return;
  }

  function barCls(pct) { return pct >= 80 ? 'danger' : pct >= 50 ? 'warn' : 'safe'; }
  const ddMax = (typeof d.max_drawdown_pct === 'number' && d.max_drawdown_pct > 0) ? d.max_drawdown_pct : 10;
  const ddVal = (typeof d.drawdown_pct === 'number' && !isNaN(d.drawdown_pct)) ? d.drawdown_pct : 0;
  const ddFill = Math.min((ddVal / ddMax) * 100, 100);

  const maxCL = (typeof d.max_consecutive_losses === 'number' && d.max_consecutive_losses > 0) ? d.max_consecutive_losses : 6;
  const clVal = (typeof d.consecutive_losses === 'number' && !isNaN(d.consecutive_losses)) ? d.consecutive_losses : 0;
  const clFill = Math.min((clVal / maxCL) * 100, 100);

  const dlMax = (typeof d.max_daily_loss_pct === 'number' && d.max_daily_loss_pct > 0) ? d.max_daily_loss_pct : 5;
  const dlVal = (typeof d.daily_loss_pct === 'number' && !isNaN(d.daily_loss_pct)) ? d.daily_loss_pct : 0;
  // 日内止损监控亏损消耗：当日收益为正 (盈利) 时亏损消耗为 0；为负时消耗为绝对值
  const dlLoss = Math.max(0, dlVal);
  const dlFill = Math.min((dlLoss / dlMax) * 100, 100);

  const ddLine = Number.isFinite(d.peak_equity) && Number.isFinite(d.current_equity)
    ? d.current_equity - d.peak_equity * (1 - ddMax / 100) : null;
  const calm = ddLine != null && ddLine > 0 ? '都还没到线，离回撤熔断还有 $' + fmt(ddLine, 2) + '。' : '都还没到线，熔断没有触发。';
  setHTMLIfChanged(el, `
    <div class="risk-grid">
      <div class="risk-row">
        <span class="risk-label">回撤</span>
        <div class="risk-bar-wrap">
          <div class="risk-bar-fill ${barCls(ddFill)}" style="width: ${ddFill.toFixed(1)}%"></div>
        </div>
        <span class="risk-val">${fmt(ddVal, 1)}% / ${fmt(ddMax, 0)}%</span>
      </div>
      <div class="risk-row">
        <span class="risk-label">连亏</span>
        <div class="risk-bar-wrap">
          <div class="risk-bar-fill ${barCls(clFill)}" style="width: ${clFill.toFixed(1)}%"></div>
        </div>
        <span class="risk-val">${clVal} / ${maxCL} 笔</span>
      </div>
      <div class="risk-row">
        <span class="risk-label">当日</span>
        <div class="risk-bar-wrap">
          <div class="risk-bar-fill ${barCls(dlFill)}" style="width: ${dlFill.toFixed(1)}%"></div>
        </div>
        <span class="risk-val">${fmt(dlLoss, 1)}% / ${fmt(dlMax, 0)}%</span>
      </div>
      <div class="risk-status-pill ${d.is_stopped ? 'suspended' : 'active'}">
        ${d.is_stopped ? '已触发熔断：' + esc(d.stop_reason) : calm}
      </div>
    </div>
  `);
}

// =====================
// RENDER: Signal Log
// =====================
let prevLatestSigKey = null;
let signalPageLimit = 25;
function showMoreSignals() {
  signalPageLimit += 25;
  renderSignals();
}
const signalMoreButton = document.getElementById('signal-more');
if (signalMoreButton) signalMoreButton.addEventListener('click', showMoreSignals);

function renderSignals() {
  if (document.hidden || !auditTabVisible('siglog')) return;
  const container = document.getElementById('siglog');
  if (!container) return;
  if (signalMoreButton) signalMoreButton.hidden = true;
  if ((DATA.signalsStatus === 'error' || DATA.signalsValid === false) && (!DATA.signals || DATA.signals.length === 0)) {
    setHTMLIfChanged(container, emptyHTML('读取失败'));
    const count = document.getElementById('siglog-count');
    if (count) count.textContent = '0 条';
    return;
  }
  const allSigs = DATA.signals || [];
  const sigs = allSigs.slice(0, signalPageLimit);
  const latestKey = sigs.length ? (sigs[0].record_id || sigs[0].display_date + sigs[0].display_ts) : null;
  const hasNew = prevLatestSigKey !== null && latestKey !== prevLatestSigKey;
  const statuses = {
    EXECUTED: '已成交',
    BLOCKED: '已拦截',
    REVERSAL: '反向信号',
    HOLDING: '持仓管理',
    FLAT: '无入场信号',
    SIGNAL: '已触发',
    PENDING: '订单待确认',
    FAILED: '下单失败'
  };

  const html = sigs.map(s => {
    const dirRaw = String(s.direction || '').toUpperCase();
    let direction = '';
    let cls = 'log-flat';
    if (s.status === 'HOLDING') {
      // Signal direction is not proof of the side of an existing position.
      direction = '';
    } else if (['1', 'LONG'].includes(dirRaw)) {
      direction = '做多';
      cls = 'log-long';
    } else if (['-1', '2', 'SHORT'].includes(dirRaw)) {
      direction = '做空';
      cls = 'log-short';
    } else if (dirRaw === 'FLAT') {
      direction = '无入场信号';
      cls = 'log-flat';
    } else if (dirRaw === 'HOLDING') {
      direction = '';
      cls = 'log-flat';
    }

    const rawReason = typeof s.reason === 'string' ? s.reason : '';
    const state = statuses[s.status] || s.status || '状态未记录';
    // Remove the complete legacy strategy/bar prefix, keeping the actual outcome.
    const detail = rawReason
      .replace(/^dual_mode_1h(?:\s+bar=\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\s*(?:\|\s*)?/, '')
      .replace(/^none$/, '').trim();
    const reasons = {
      'Circuit breaker stopped': '风控熔断，暂停开仓',
      'Daily dedup block': '当日已开过仓',
      'Hold continuation is not a new breakout': '突破已过，延续信号不再开仓',
      'Signal candle is not the immediately closed hour': '信号K线未闭合或已过期，禁止开仓',
      'EOD session block': '已到日终，禁止开仓',
      'Max positions reached': '持仓名额已满'
    };
    const cleanReason = reasons[detail] || detail;

    const displayDate = s.display_date ? esc(s.display_date) : '';
    const displayTs = s.display_ts ? esc(s.display_ts) : '';
    const timeLabel = s.time_valid === false ? '时间异常' : (displayDate && displayTs) ? `${displayDate} ${displayTs} UTC` : (s.ts ? esc(s.ts) : '--');
    const stateLabel = (direction === '无入场信号' && state === '无入场信号') ? '' : state;

    return '<div class="log-line' + (hasNew && (s.record_id || s.display_date + s.display_ts) === latestKey ? ' sig-new' : '') + '">' +
      '<span class="log-ts">' + timeLabel + '</span> ' +
      '<span class="log-sym">' + esc(s.symbol) + '</span> ' +
      (direction ? '<span class="' + cls + '">' + direction + '</span> ' : '') +
      '<span>' + esc(stateLabel) + '</span>' +
      (cleanReason ? ' <span class="signal-reason">' + esc(cleanReason) + '</span>' : '') +
      '</div>';
  }).join('');

  prevLatestSigKey = latestKey;
  setHTMLIfChanged(container, html || emptyHTML('暂无信号记录'));
  const count = document.getElementById('siglog-count');
  const badTimes = allSigs.filter(s => s.time_valid === false).length;
  if (count) count.textContent = sigs.length + ' / ' + allSigs.length + ' 条' +
    (badTimes ? ' · ' + badTimes + ' 条时间异常' : '');
  if (signalMoreButton) signalMoreButton.hidden = sigs.length >= allSigs.length;
}

// =====================
// RENDER: Decision Log
// =====================
// =====================
// RENDER: Data Freshness
// =====================
function renderFreshness() {
  if (document.hidden || !auditTabVisible('system')) return;
  let html = '';
  const now = Date.now();
  // P2: 后端时间戳可能无 'Z'/偏移后缀 — JS 会按本地时区解析导致延迟差 8h, 统一补 Z
  const parseUtc = s => {
    if (!s) return NaN;
    // P5 修复 (2026-08-22 回炉): 空格分隔时间戳先换 'T' 再判后缀/补 Z, 否则补 Z 后是非法 ISO 解析为 NaN
    s = String(s).replace(' ', 'T');
    return /[zZ]$|[+\-]\d{2}:?\d{2}$/.test(s.slice(10)) ? new Date(s).getTime() : new Date(s + 'Z').getTime();
  };
  (DATA.freshness || []).forEach(item => {
    if (!item || item.error || !item.symbol) return;
    const lastTs = parseUtc(item.last_ts);
    if (isNaN(lastTs)) {
      html += `<div class="fresh-row">
        <span class="fresh-sym">${item.symbol}</span>
        <span class="fresh-ts">--:--:-- (${item.cnt} rows)</span>
        <span class="fresh-lag stale">N/A</span>
        <span class="fresh-dot stale"></span>
      </div>`;
      return;
    }
    const lagMin = Math.floor((now - lastTs) / 60000);
    // 1H K 线闭合/更新时刻为开盘时刻 + 60 分钟
    const effLag = Math.max(0, lagMin - 60);
    let lagStr = effLag + 'm前';
    if (effLag >= 60) lagStr = Math.floor(effLag / 60) + 'h ' + (effLag % 60) + 'm前';
    let cls = effLag <= 30 ? 'ok' : effLag <= 90 ? 'warn' : 'stale';
    const closeTimeStr = new Date(lastTs + 3600000).toISOString().slice(11, 16);
    html += `<div class="fresh-row">
      <span class="fresh-sym">${item.symbol}</span>
      <span class="fresh-ts">${closeTimeStr} 更新 (${item.cnt} rows)</span>
      <span class="fresh-lag ${cls}">${lagStr}</span>
      <span class="fresh-dot ${cls}"></span>
    </div>`;
  });
  setHTMLIfChanged(document.getElementById('fresh-body'), html || emptyHTML('行情新鲜度未知 / 未同步'));
}

// =====================
// RENDER: Data Center
// =====================
function renderDataCenter() {
  if (document.hidden || !auditTabVisible('system')) return;
  let html = '';
  // v6.5: 量程自适应 — 基准 = max(50MB, 当前最大库), 库长大时条形不会恒饱和
  const sizes = (DATA.dataCenter || []).map(db => db.size_mb || 0);
  const maxMb = Math.max(50, ...sizes, 1);
  (DATA.dataCenter || []).forEach(db => {
    const fillPct = Math.min((db.size_mb / maxMb) * 100, 100);
    const fillW = Math.round(fillPct / 100 * 20);
    const color = fillPct > 80 ? '#D5263C' : fillPct > 50 ? '#C98A00' : '#2A63D4';
    const bar = `<span style="color:${color};opacity:0.6">${'█'.repeat(fillW)}</span><span style="color:#1a1a1a">${'░'.repeat(20-fillW)}</span>`;
    const tableCount = db.tables ? db.tables.length : (db.tables || 0);
    const totalRows = db.tables ? db.tables.reduce((s, t) => s + (t.rows || 0), 0) : (db.rows || 0);
    const rowStr = totalRows >= 1000 ? fmt(totalRows / 1000, 1) + 'k' : totalRows;
    html += `<div class="dc-row">
      <span class="dc-name">${db.name}</span>
      <div style="flex:1;font-family:monospace;font-size:11px;white-space:nowrap">${bar}</div>
      <div class="dc-meta">
        <span style="color:#ccc">${fmt(db.size_mb, 2)} MB</span>
        <span>${tableCount} tbls</span>
        <span style="color:#888">${rowStr} rows</span>
      </div>
    </div>`;
  });
  setHTMLIfChanged(document.getElementById('dc-body'), html || emptyHTML('暂无数据库信息'));
  const dcCnt = document.getElementById('sys-count');
  if (dcCnt) dcCnt.textContent = (DATA.dataCenter || []).length + ' databases';
}

// =====================
// RENDER: System Info (v6: 服务 + 资源并入 SYSTEM 面板, 原来散在 topbar sys-mini)
// =====================
function renderSystemInfo() {
  if (document.hidden || !auditTabVisible('system')) return;
  const sys = DATA.system;
  const el = document.getElementById('sysinfo-body');
  if (!sys || !el) return;
  let html = '';
  (sys.services || []).forEach(s => {
    if (s.name === 'breadth-gate') {
      const gateOn = s.status === 'on';
      const mid = s.gate_b ? ('B ' + s.gate_b + ' · 判定 ' + s.gate_day) : '无状态';
      const lbl = s.status === 'none' ? '未知' : (gateOn ? 'ON · 禁止新仓' : 'OFF · 仅此门禁放行');
      html += `<div class="fresh-row">
      <span class="fresh-sym" style="width:140px">breadth-gate</span>
      <span class="fresh-ts">${mid}</span>
      <span class="fresh-lag ${gateOn || s.status === 'none' ? 'stale' : 'ok'}">${lbl}</span>
      <span class="fresh-dot ${gateOn || s.status === 'none' ? 'stale' : 'ok'}"></span>
    </div>`;
      return;
    }
    const on = s.status === 'active';
    html += `<div class="fresh-row">
      <span class="fresh-sym" style="width:140px">${s.name}</span>
      <span class="fresh-ts">${s.memory_mb ? s.memory_mb + ' MB' : ''}</span>
      <span class="fresh-lag ${on ? 'ok' : 'stale'}">${s.status.toUpperCase()}</span>
      <span class="fresh-dot ${on ? 'ok' : 'stale'}"></span>
    </div>`;
  });
  if (sys.cpu_pct != null) {
    html += `<div class="fresh-row">
      <span class="fresh-sym" style="width:140px">HOST</span>
      <span class="fresh-ts">cpu / mem / disk</span>
      <span class="fresh-lag">${Math.round(sys.cpu_pct)}% / ${Math.round(sys.mem_pct)}% / ${Math.round(sys.disk_pct)}%</span>
      <span class="fresh-dot ${sys.disk_pct > 85 ? 'stale' : 'ok'}"></span>
    </div>`;
  }
  setHTMLIfChanged(el, html || emptyHTML('系统信息待接入'));
}

let CURRENT_TAB = 'desk';
function setTab(name) {
  CURRENT_TAB = name;
  document.querySelectorAll('.tab-sec').forEach(s => {
    s.classList.toggle('active', s.dataset.tab === name);
  });
  document.querySelectorAll('#mobile-tab a').forEach(a => {
    a.classList.toggle('active', a.dataset.tab === name);
  });
  if (name === 'trades') {
    renderTrades();
  } else if (name === 'markets') {
    renderMarkets();
  } else if (name === 'audit') {
    renderSystemInfo();
    renderFreshness();
    renderDataCenter();
    renderParams();
    renderPool();
    renderSignals();
    } else if (name === 'desk') {
    renderEquity();
    renderPositions();
    renderRisk();
    renderMarkets();
  }
  window.scrollTo({top: 0, behavior: 'smooth'});
}
document.querySelectorAll('#mobile-tab a').forEach(a => {
  a.addEventListener('click', (e) => {
    e.preventDefault();
    setTab(a.dataset.tab);
  });
});

// =====================
// DATA FRESHNESS TICKER (P0-5: 全局更新指示)
// =====================
let lastOkTs = 0;
const ACCOUNT_MAX_AGE_MS = 90000;
function markUpdated() {
  lastOkTs = Date.now();
  DATA.accountPollFailed = false;
  const el = document.getElementById('updated-ago');
  if (!el) return;
  el.classList.remove('flash');
  void el.offsetWidth;
  el.classList.add('flash');
}
function tickUpdatedAgo() {
  const el = document.getElementById('updated-ago');
  if (!el) return;
  const failed = Boolean(DATA.accountPollFailed && DATA.positionValid);
  document.body?.classList.toggle('account-stale', failed);
  const banner = document.getElementById('net-banner');
  if (!DATA.positionValid || (lastOkTs && Date.now() - lastOkTs > ACCOUNT_MAX_AGE_MS)) {
    const lost = Boolean(DATA.accountPollFailed && lastOkTs);
    acceptPositionMonitor(null);
    el.textContent = '账户数据未知 / 未同步';
    document.body?.classList.remove('account-stale');
    if (banner) {
      banner.hidden = !lost;
      if (lost) banner.textContent = '连不上服务器，数据太旧，已不再显示。恢复后会自动刷新。';
    }
    renderEquity(); renderPositions(); renderTrades();
    return;
  }
  if (!lastOkTs) { el.innerHTML = '<span class="updot"></span>--'; return; }
  const sec = Math.floor((Date.now() - lastOkTs) / 1000);
  const txt = sec < 60 ? sec + ' 秒' : Math.floor(sec / 60) + ' 分' + (sec % 60 ? ' ' + (sec % 60) + ' 秒' : '');
  setHTMLIfChanged(el, '<span class="updot"></span>' + txt + '前更新');
  if (banner) {
    banner.hidden = !failed;
    if (failed) banner.textContent = '连不上服务器，下面是 ' + txt + '前的数据。';
  }
  el.classList.toggle('warn', sec >= 60 && sec < 300);
  el.classList.toggle('stale', sec >= 300);
}
setInterval(tickUpdatedAgo, 1000);

// =====================
// CLOCK
// =====================
function updateClock() {
  document.getElementById('clock').textContent = 'UTC ' + new Date().toISOString().slice(11, 19);
  const beijing = document.getElementById('clock-bj');
  if (beijing) beijing.textContent = '北京 ' + new Date(Date.now() + 8 * 3600000).toISOString().slice(11, 19);
}
setInterval(updateClock, 1000);
updateClock();

// =====================
// ENTRY WINDOW COUNTDOWN (v6.2: 双会话 — 池内各组最近时点: 窗内→bar 闭合, 窗外→下次开启)
// =====================
function updateCountdown() {
  const now = new Date(), groups = poolGroups(), candidates = [];
  renderDayRuler(now);
  ['KR', 'US'].forEach(k => {
    if (!groups[k].length) return;
    const row = calendarView(k, now);
    if (!row) return;
    (row.sessions || []).forEach(day => entryCloseHours(k, day.date).forEach(hour => {
      const t = Date.parse(day.date + 'T00:00:00Z') + hour * 3600000;
      if (t > now.getTime() && t < utcMillis(day.engine_eod_utc)) candidates.push({t, market:k});
    }));
  });
  candidates.sort((a,b) => a.t-b.t);
  const next = candidates[0];
  const el = document.getElementById('countdown');
  const head = document.getElementById('countdown-label');
  const sub = document.getElementById('countdown-sub');
  if (!next) { if (el) el.textContent = '--:--:--'; if (head) head.textContent = '评估时钟未同步'; if (sub) sub.textContent = ''; return; }
  const whenBeijing = new Date(next.t + 8 * 3600000).toISOString().slice(5, 16).replace('T', ' ');
  const seconds = Math.floor((next.t-now.getTime())/1000);
  if (el) el.textContent = [Math.floor(seconds/3600), Math.floor(seconds/60)%60, seconds%60].map(x=>String(x).padStart(2,'0')).join(':');
  if (head) head.textContent = (next.market === 'KR' ? '韩股' : '美股') + '，北京时间 ' + whenBeijing;
  if (sub) sub.textContent = new Date(next.t).toISOString().slice(0,16).replace('T',' ') + ' UTC，有信号才开仓';
}
setInterval(updateCountdown, 1000);
updateCountdown();

// =====================
// TOAST SYSTEM
// =====================
function showToast(type, title, detail, duration = 5000) {
  const container = document.getElementById('toast-container');
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  const icon = type === 'open' ? '▲' : type === 'close' ? '▼' : '●';
  toast.innerHTML = `
    <span class="toast-icon">${icon}</span>
    <div class="toast-body">
      <div class="toast-title">${title}</div>
      <div class="toast-detail">${detail}</div>
    </div>
  `;
  container.appendChild(toast);
  setTimeout(() => {
    toast.className += ' out';
    setTimeout(() => toast.remove(), 300);
  }, duration);
}

// =====================
// POSITION CHANGE DETECTION (for Toast events)
// =====================
let prevPositions = {};
// P-realtime (2026-08-25): 浏览器直连币安 fapi aggTrade 流 — 逐笔级实时价。
// 走用户本地网络直连币安(不经云服务器), 云端 fstream 数据面阻断不影响此路径。
// P-realtime: 浏览器直连行情流 (带心跳保活 + 自动重连 + 后端轮询平滑降级)
let LIVE_WS_PRICES = {};
let _liveWsStarted = false;
let _liveWsObj = null;
let _hlPingInterval = null;
let _hlReconnectTimer = null;
let _livePriceThrottle = null;
let _liveWsEpoch = 0;
let _liveWsFailures = 0;
let _liveWsScope = '';

function livePriceScope() {
  return new Set([...poolSyms(), ...Object.keys(DATA.positions || {})]);
}
function boundedPrices(prices) {
  const scope = livePriceScope();
  return Object.fromEntries(Object.entries(prices || {}).filter(([key]) => scope.has(key)));
}

function freshLivePriceKeys() {
  const now = Date.now(), scope = livePriceScope();
  for (const key of Object.keys(LIVE_WS_PRICES)) {
    const q = LIVE_WS_PRICES[key];
    if (!scope.has(key) || now - q.recv_time < 0 || now - q.recv_time > 20000 ||
        !Number.isFinite(q.last) || q.last <= 0) {
      delete LIVE_WS_PRICES[key];
      if (DATA.prices[key] && DATA.prices[key].source === 'live_ws') delete DATA.prices[key];
    }
  }
  DATA.prices = boundedPrices(DATA.prices);
  return Object.keys(LIVE_WS_PRICES);
}

function triggerLivePriceUpdate() {
  if (_livePriceThrottle) return;
  _livePriceThrottle = setTimeout(() => {
    _livePriceThrottle = null;
    let anyChanged = false;
    for (const k of freshLivePriceKeys()) {
      if (!DATA.prices[k]) DATA.prices[k] = { last: 0, change_24h: 0 };
      const oldPx = DATA.prices[k].last;
      const newPx = LIVE_WS_PRICES[k].last;
      if (oldPx !== newPx) anyChanged = true;
      DATA.prices[k].last = newPx;
      DATA.prices[k].venue = LIVE_WS_PRICES[k].venue || 'hyperliquid';
      DATA.prices[k].source = 'live_ws';
      DATA.prices[k].stale = false;
      if (DATA.positions && DATA.positions[k]) {
        DATA.positions[k].current_price = newPx;
      }
    }
    if (anyChanged && !document.hidden) {
      renderMarkets();
      renderPositions();
      renderEquity();
    }
  }, 200);
}

function startLiveWS() {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
  const venue = (DATA.config && DATA.config.exchange) || 'hyperliquid';
  const scopeKey = venue + ':' + [...livePriceScope()].sort().join(',');
  if (_liveWsObj && (venue !== _liveWsScope.split(':')[0] || (venue === 'binance' && scopeKey !== _liveWsScope))) {
    const previous = _liveWsObj;
    _liveWsObj = null;
    if (previous.close) previous.close();
  }
  if (_hlReconnectTimer) return;
  if (_liveWsStarted && _liveWsObj && (_liveWsObj.readyState === WebSocket.OPEN || _liveWsObj.readyState === WebSocket.CONNECTING)) {
    return;
  }
  const syms = poolSyms();

  _liveWsObj = null;
  _hlWebDataSubscribed = false;
  _liveWsStarted = true;
  _liveWsScope = scopeKey;
  const epoch = ++_liveWsEpoch;
  let socket = null, retired = false;
  const isOwner = () => !retired && epoch === _liveWsEpoch && socket === _liveWsObj;
  if (_hlPingInterval) { clearInterval(_hlPingInterval); _hlPingInterval = null; }
  if (_hlReconnectTimer) { clearTimeout(_hlReconnectTimer); _hlReconnectTimer = null; }

  function scheduleReconnect() {
    if (!isOwner()) return;
    retired = true;
    const wsEl = document.getElementById('svc-ws');
    if (wsEl) wsEl.className = 'svc-dot off';
    if (_hlPingInterval) { clearInterval(_hlPingInterval); _hlPingInterval = null; }
    _liveWsStarted = false;
    _hlWebDataSubscribed = false;
    _liveWsObj = null;
    if (socket && socket.readyState < 2 && socket.close) socket.close();
    if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
    if (_hlReconnectTimer) clearTimeout(_hlReconnectTimer);
    _hlReconnectTimer = setTimeout(() => {
      _hlReconnectTimer = null;
      startLiveWS();
    }, Math.min(30000, 3000 * 2 ** Math.min(_liveWsFailures++, 4)) + Math.floor(Math.random() * 1000));
  }

  if (venue === 'binance') {
    const streams = (syms || []).map(s => s.toLowerCase() + 'usdt@aggTrade').join('/');
    try {
      socket = _liveWsObj = new WebSocket('wss://fstream.binance.com/stream?streams=' + streams);
    } catch (e) {
      scheduleReconnect();
      return;
    }
    socket.onopen = function () {
      if (!isOwner()) return;
      const wsEl = document.getElementById('svc-ws');
      if (wsEl) wsEl.className = 'svc-dot on';
    };
    socket.onmessage = function (ev) {
      if (!isOwner()) return;
      try {
        const d = JSON.parse(ev.data).data;
        if (d && d.s && d.p) {
          const px = parseFloat(d.p);
          if (!livePriceScope().has(d.s.replace('USDT', ''))) return;
          _liveWsFailures = 0;
          LIVE_WS_PRICES[d.s.replace('USDT', '')] = { last: px, venue: 'binance', event_time: Number(d.E || d.T), recv_time: Date.now() };
          triggerLivePriceUpdate();
        }
      } catch (e) { /* 单条坏消息忽略 */ }
    };
    socket.onerror = function () { scheduleReconnect(); };
    socket.onclose = function () { scheduleReconnect(); };
  } else {
    // Hyperliquid WebSocket (Mainnet / Testnet)
    try {
      socket = _liveWsObj = new WebSocket('wss://api.hyperliquid.xyz/ws');
    } catch (e) {
      scheduleReconnect();
      return;
    }
    socket.onopen = function () {
      if (!isOwner()) return;
      const wsEl = document.getElementById('svc-ws');
      if (wsEl) wsEl.className = 'svc-dot on';
      try {
        socket.send(JSON.stringify({ method: 'subscribe', subscription: { type: 'allMids' } }));
        socket.send(JSON.stringify({ method: 'subscribe', subscription: { type: 'allMids', dex: 'xyz' } }));
        if (DATA.config && isValidAccountAddress(DATA.config.account_address)) {
          socket.send(JSON.stringify({ method: 'subscribe', subscription: { type: 'webData2', user: DATA.config.account_address.trim() } }));
          _hlWebDataSubscribed = true;
        }
      } catch (e) {}
      // Hyperliquid 应用层心跳保活: 每 20s 发送 {"method": "ping"}，防止 CloudFront 网关 50s 空闲超时掐断连接
      if (_hlPingInterval) clearInterval(_hlPingInterval);
      _hlPingInterval = setInterval(() => {
        if (isOwner() && socket.readyState === WebSocket.OPEN) {
          try { socket.send(JSON.stringify({ method: 'ping' })); } catch (e) {}
        }
      }, 20000);
    };
    socket.onmessage = function (ev) {
      if (!isOwner()) return;
      try {
        const d = JSON.parse(ev.data);
        if (d && d.channel === 'pong') {
          return;
        }
        if (d && d.channel === 'webData2' && d.data) {
          const cs = d.data.clearinghouseState;
          if (cs && cs.marginSummary && cs.marginSummary.accountValue) {
            const accVal = parseFloat(cs.marginSummary.accountValue);
            if (Number.isFinite(accVal) && accVal > 0) {
              // Account WS has its own mark/time basis; do not double-apply the
              // server snapshot's unrealized PnL adjustment to accountValue.
              DATA.exchangeEquity = { value: accVal, receivedAt: Date.now() };
            }
          }
          return;
        }
        if (d && d.channel === 'allMids' && d.data && d.data.mids) {
          const now = Date.now();
          const mids = d.data.mids;
          const scope = livePriceScope();
          let gotAny = false;
          for (const k in mids) {
            const wire = k.replace(/^xyz:/, '');
            const clean = wire === 'SMSN' && scope.has('SAMSUNG') ? 'SAMSUNG' : wire === 'SAMSUNG' && scope.has('SMSN') ? 'SMSN' : wire;
            if (!scope.has(clean)) continue;
            const px = parseFloat(mids[k]);
            if (Number.isFinite(px) && px > 0) {
              const item = { last: px, venue: 'hyperliquid', event_time: now, recv_time: now };
              LIVE_WS_PRICES[clean] = item;
              gotAny = true;
            }
          }
          if (gotAny) {
            _liveWsFailures = 0;
            freshLivePriceKeys();
            triggerLivePriceUpdate();
          }
        }
      } catch (e) {}
    };
    socket.onerror = function () { scheduleReconnect(); };
    socket.onclose = function () { scheduleReconnect(); };
  }
}
// P6 修复 (2026-08-22 回炉): 页面加载首轮只记录基线, 不把存量持仓当新开仓弹 Toast
let positionsBaselineSet = false;

// P-fix (2026-08-25): 平仓 Toast 收益口径修正 —
//   旧实现直接用 position_monitor 浮盈快照(old.pnl), 存在两个失真源:
//   (1) 不含双边手续费; (2) 轮询快照价 vs 实际成交价的时序滑点。
//   新实现优先取 /api/trades 引擎已实现净盈亏(含手续费), 快照仅作兜底。
//   口径注意: trades.pnl_pct 为小数需 x100; position_monitor.pnl_pct 已是百分数。
function _parseTsUTC(s) {
  if (!s) return NaN;
  s = String(s).replace(' ', 'T');
  if (!/[Zz]|[+-]\d\d:?\d\d$/.test(s)) s += 'Z';
  const ms = new Date(s).getTime();
  return isNaN(ms) ? NaN : ms;
}

async function finalizeCloseToast(sym, old) {
  let pnl = old.pnl || 0;
  let pnlPct = old.pnl_pct != null ? old.pnl_pct : null;
  try {
    // 引擎平仓写入 trades 表与面板慢循环拉取有时序差 — 主动刷一次
    await fetchTrades();
    const t = (DATA.trades || []).filter(x => x.symbol === sym && (x.exit_time || x.ts))
      .sort((a, b) => _parseTsUTC(b.exit_time || b.ts) - _parseTsUTC(a.exit_time || a.ts))[0];
    if (t && t.pnl != null) {
      const tsMs = _parseTsUTC(t.exit_time || t.ts);
      const ageMin = (Date.now() - tsMs) / 60000;
      // 新鲜度窗口15分钟(允许时钟偏差-5): 防止历史旧单串台冒充本次平仓
      if (!isNaN(ageMin) && ageMin >= -5 && ageMin <= 15) {
        pnl = Number(t.pnl);
        if (t.pnl_pct != null) pnlPct = Number(t.pnl_pct) * 100;
      }
    }
  } catch (e) { /* 任何异常退回浮盈快照兜底 */ }
  showToast('close', sym + ' 平仓',
    '盈亏: ' + (pnl >= 0 ? '+' : '-') + '$' + fmt(Math.abs(pnl), 2) +
    (pnlPct != null ? ' (' + (pnlPct >= 0 ? '+' : '-') + fmt(Math.abs(pnlPct), 1) + '%)' : ''));
}

function checkPositionChanges(newPositions) {
  if (!positionsBaselineSet) {
    prevPositions = JSON.parse(JSON.stringify(newPositions));
    positionsBaselineSet = true;
    return;
  }
  const allSyms = new Set([...Object.keys(prevPositions), ...Object.keys(newPositions)]);
  for (const sym of allSyms) {
    const old = prevPositions[sym];
    const now = newPositions[sym];
    if (!old && now && now.quantity > 0) {
      // New position opened
      showToast('open', sym + ' ' + now.side.toUpperCase() + ' 开仓',
        '入场: $' + fmtPrice(now.entry_price) + ' · 数量: ' + fmt(now.quantity, 3) +
        (now.sl_price ? ' · 止损: $' + fmtPrice(now.sl_price) : '') +
        (now.tp_price ? ' · 止盈: $' + fmtPrice(now.tp_price) : ''));
    }
    if (old && old.quantity > 0 && (!now || now.quantity === 0)) {
      // Position closed (P2: 兼容持仓被删除而非清零的情况)
      finalizeCloseToast(sym, old);
    }
  }
  prevPositions = JSON.parse(JSON.stringify(newPositions));
}

// =====================
// TOPBAR SERVICE STATUS
// =====================
function updateTopbar() {
  const sys = DATA.system || {};
  for (const id of ['svc-dash', 'svc-real', 'svc-opt', 'svc-data', 'svc-ws']) {
    document.getElementById(id).className = 'svc-dot off';
  }
  for (const id of ['sys-cpu', 'sys-mem', 'sys-disk']) document.getElementById(id).textContent = '未知';
  if (sys.cpu_pct != null) document.getElementById('sys-cpu').textContent = Math.round(sys.cpu_pct) + '%';
  if (sys.mem_pct != null) document.getElementById('sys-mem').textContent = Math.round(sys.mem_pct) + '%';
  if (sys.disk_pct != null) document.getElementById('sys-disk').textContent = Math.round(sys.disk_pct) + '%';
  if (sys.services) {
    // P0-1: svc 灯全部由真实数据驱动 (原来硬编码 on)
    const map = {
      'xnlh-dashboard': 'svc-dash',
      'xnlh-real': 'svc-real',
      'xnlh-market-collector': 'svc-opt'
    };
    sys.services.forEach(s => {
      const el = document.getElementById(map[s.name]);
      if (el) el.className = 'svc-dot ' + (s.status === 'active' ? 'on' : 'off');
    });
  }
  // DATA 灯由数据新鲜度驱动: 1H bar ts 是 bar 开始时刻, 当前 forming bar 最多差 60min
  // 真实 lag = 原始 lag - 60min (bar 时长), >30min 才算异常
  const dataEl = document.getElementById('svc-data');
  if (dataEl && DATA.freshness && DATA.freshness.length) {
    const parseUtc = s => {
      if (!s) return NaN;
      // v6.4: 空格→T 替换与 L1642 版本对齐 (副本漂移修复 — Firefox 下空格分隔
      // 时间戳解析为 Invalid Date 导致 DATA 灯误红)
      s = String(s).replace(' ', 'T');
      return /[zZ]$|[+\-]\d{2}:?\d{2}$/.test(s.slice(10)) ? new Date(s).getTime() : new Date(s + 'Z').getTime();
    };
    const worstLag = Math.max(...DATA.freshness.map(item => {
      const t = parseUtc(item.last_ts);
      return isNaN(t) ? Infinity : (Date.now() - t) / 60000 - 60;
    }));
    dataEl.className = 'svc-dot ' + (worstLag >= -60 && worstLag <= 30 ? 'on' : 'off');
  }

  // WS LIVE 状态灯驱动: 浏览器直接推流或后端 WS 缓存有效 (<15s) 即视为实时常驻
  const wsEl = document.getElementById('svc-ws');
  if (wsEl) {
    const isLive = freshLivePriceKeys().length > 0 ||
      (DATA.price_age_s != null && DATA.price_age_s <= 15);
    wsEl.className = 'svc-dot ' + (isLive ? 'on' : 'off');
  }
  renderHealthLine(sys, dataEl);
}

// One sentence for what the lanterns add up to, worst first.
function renderHealthLine(sys, dataEl) {
  const el = document.getElementById('health-line');
  if (!el) return;
  const running = name => (sys.services || []).some(s => s.name === name && s.status === 'active');
  let text = '服务都在运行', level = 'ok';
  if (DATA.risk && DATA.risk.is_stopped === true) { text = '已熔断，不会开新仓'; level = 'bad'; }
  else if (!sys.services) { text = '服务状态未知'; level = 'warn'; }
  else if (!running('xnlh-real')) { text = '引擎没在运行'; level = 'bad'; }
  else if (dataEl && dataEl.className.includes('off')) { text = 'K 线有点旧'; level = 'warn'; }
  else if (!running('xnlh-market-collector')) { text = '采集器停了，不影响交易'; level = 'warn'; }
  el.textContent = text;
  el.className = 'health chip ' + level;
}

// =====================
// TODAY PNL UPDATE
// =====================
function updateTodayPnl() {
  const s = DATA.stats;
  // v6.4 复审: {} / NaN 防御 — stats 接口失败一轮不再显示 +$NaN
  if (!s || typeof s.today_pnl !== 'number' || !Number.isFinite(s.today_pnl)) {
    document.getElementById('today-pnl').textContent = '今日 未知';
    return;
  }
  const todayPnl = s.today_pnl;
  const todayEl = document.getElementById('today-pnl');
  todayEl.textContent = '今日 ' + (todayPnl >= 0 ? '+' : '-') + '$' + fmt(Math.abs(todayPnl), 2);
  todayEl.className = 'today-pnl chip ' + (todayPnl >= 0 ? 'pos' : 'neg');
}

// =====================
// PANEL COLLAPSE
// =====================
document.querySelectorAll('.panel-title').forEach(t => {
  t.addEventListener('click', () => {
    const panel = t.closest('.panel') || t.closest('.log-box')?.previousElementSibling;
    if (panel && panel.classList.contains('panel')) {
      panel.classList.toggle('collapsed');
    }
  });
});

// Keyboard shortcut: 'F' to fold/unfold all
let allCollapsed = false;
document.addEventListener('keydown', (e) => {
  if (e.key === 'f' || e.key === 'F') {
    allCollapsed = !allCollapsed;
    document.querySelectorAll('.panel').forEach(p => {
      if (allCollapsed) p.classList.add('collapsed');
      else p.classList.remove('collapsed');
    });
    showToast('info', '面板', allCollapsed ? '所有面板已折叠' : '所有面板已展开', 2000);
  }
});

// =====================
// PANEL ALERT GLOW (TP/SL proximity)
// =====================
function checkPositionAlert() {
  const panel = document.getElementById('pnl-equity');
  if (!panel) return;
  panel.classList.remove('alert-tp', 'alert-sl');

  // Iterate all open positions — alert if ANY is near TP or SL
  let nearTP = false, nearSL = false;
  for (const sym in DATA.positions) {
    const pos = DATA.positions[sym];
    if (!pos || !pos.tp_price || !pos.sl_price) continue;
    const isLong = pos.side === 'long';
    const tpDist = isLong ? (pos.tp_price - pos.current_price) / pos.current_price : (pos.current_price - pos.tp_price) / pos.current_price;
    const slDist = isLong ? (pos.current_price - pos.sl_price) / pos.current_price : (pos.sl_price - pos.current_price) / pos.current_price;
    if (tpDist > 0 && tpDist < 0.01) nearTP = true;
    if (slDist > 0 && slDist < 0.01) nearSL = true;
  }
  if (nearTP) panel.classList.add('alert-tp');
  else if (nearSL) panel.classList.add('alert-sl');
}

// =====================
// POLLING ARCHITECTURE (高性能聚合轮询 + 视图按需渲染)
// =====================
// 2s — account data: equity, prices and positions; indicators refresh independently.
const _pollTasks = {};
function runPoll(name, action) {
  if (_pollTasks[name]) return _pollTasks[name];
  const task = Promise.resolve().then(action).finally(() => { delete _pollTasks[name]; });
  _pollTasks[name] = task;
  return task;
}
function pollFast() { return runPoll('fast', pollFastOnce); }
function pollMarket() { return runPoll('market', pollMarketOnce); }
function pollMedium() { return runPoll('medium', pollMediumOnce); }
function pollSlow() { return runPoll('slow', pollSlowOnce); }
async function pollFastOnce() {
  if (document.hidden) return false;
  const fastUrl = '/api/fast_poll?account=1';
  const d = await api(fastUrl);
  if (d && !d.error) {
    const pm = d.position_monitor;
    if (pm && pm.status !== 'syncing') {
      acceptPositionMonitor(pm);
      if (DATA.positionValid) {
      DATA.equity = (pm.equity != null) ? pm.equity : DATA.equity;
      DATA.baseCapital = (pm.base_capital != null) ? pm.base_capital : DATA.baseCapital;
      DATA.positions = pm.details || {};
      DATA.prices = boundedPrices(pm.prices);
      DATA.price_age_s = pm.price_age_s;
      for (const k of freshLivePriceKeys()) {
        if (!DATA.prices[k]) DATA.prices[k] = { last: 0, change_24h: 0 };
        DATA.prices[k].last = LIVE_WS_PRICES[k].last;
        DATA.prices[k].source = 'live_ws';
        DATA.prices[k].stale = false;
        if (DATA.positions && DATA.positions[k]) {
          DATA.positions[k].current_price = LIVE_WS_PRICES[k].last;
        }
      }
      checkPositionChanges(DATA.positions);
      }
    } else { noteAccountPollFailed(); }
    const accepted = Boolean(pm && pm.status !== 'syncing' && DATA.positionValid);
    if (d.factors && Array.isArray(d.factors)) DATA.factors = d.factors;
    if (d.signals_valid !== undefined) {
      DATA.signalsValid = Boolean(d.signals_valid);
      if (DATA.signalsValid && Array.isArray(d.signals)) {
        DATA.signals = d.signals;
        DATA.signalsStatus = 'ready';
      } else {
        DATA.signals = [];
        DATA.signalsStatus = 'error';
      }
    } else if (d.signals && Array.isArray(d.signals)) {
      DATA.signals = d.signals;
      DATA.signalsValid = true;
      DATA.signalsStatus = 'ready';
    }
    if (d.market_radar && Array.isArray(d.market_radar)) marketRadarData = d.market_radar;

    // 核心作战区渲染
    renderEquity();
    renderPositions();
    renderTrades();
    renderMarkets();
    renderSignals();
    renderSessionPanel();
    checkPositionAlert();

    if (accepted) markUpdated();
    return accepted;
  } else if ([404, 410, 501].includes(_apiStatus[fastUrl])) {
    // Only an absent aggregate endpoint justifies legacy fan-out. Errors/429/timeouts back off.
    const ok = await fetchPositionMonitor();
    renderEquity();
    renderPositions();
    renderTrades();
    checkPositionAlert();
    if (DATA.positionValid && ok) markUpdated();
    return Boolean(ok);
  }
  noteAccountPollFailed();
  renderEquity(); renderPositions(); renderTrades(); renderMarkets();
  return false;
}

// Indicators and visible signal history have their own single-flight group.
// Account painting never waits for these SQL/indicator computations.
async function pollMarketOnce() {
  if (document.hidden) return false;
  const results = await Promise.all([
    fetchFactors(),
    fetchMarketRadar(),
    auditTabVisible('siglog') ? fetchSignals() : Promise.resolve(true),
  ]);
  renderMarkets();
  renderSignals();
  renderSessionPanel();
  return results.every(result => result !== false);
}

// 10s — medium data: trades, equity history
async function pollMediumOnce() {
  if (document.hidden) return false;
  await Promise.all([
    fetchTrades(),
    fetchEquityHistory(),
    fetchStats(),
  ]);
  renderTrades();
  renderEquityChart();
  renderStats();
  updateTodayPnl();
  renderSignals();
  return true;
}

// 30s — slow data: risk, freshness, decisions, price history, data center, system
let _lastPriceHistory = 0;
let _lastDataCenter = 0;
async function refreshPriceHistory() {
  if (Date.now() - _lastPriceHistory < 300000) return;
  if (await fetchPriceHistory()) _lastPriceHistory = Date.now();
}
async function refreshDataCenter() {
  if (!auditTabVisible('system') || Date.now() - _lastDataCenter < 300000) return;
  if (await fetchDataCenter()) _lastDataCenter = Date.now();
}
async function pollSlowOnce() {
  if (document.hidden) return false;
  await Promise.all([
    fetchRisk(),
    fetchFreshness(),
    refreshPriceHistory(),
    refreshDataCenter(),
    fetchSystemStatus(),
    fetchPool(),
    fetchConfig(),
  ]);
  renderPool();
  startLiveWS();
  renderParams();
  renderMarkets();
  renderRisk();
  renderFreshness();
  renderDataCenter();
  renderSystemInfo();
  updateTopbar();
  return true;
}

// =====================
// INIT
// =====================
async function init() {
  // Start each refresh group when its own first data settles. Slow metadata
  // never closes the account's refresh gate; the request queue remains bounded.
  const paint = async (fetcher, render) => { await fetcher(); render(); };
  const account = paint(fetchPositionMonitor, () => {renderEquity(); renderPositions(); renderTrades(); renderEquityChart(); updateTopbar(); if (DATA.positionValid) markUpdated();});
  const risk = paint(fetchRisk, renderRisk);
  const trades = paint(fetchTrades, renderTrades);
  const stats = paint(fetchStats, () => {renderStats(); updateTodayPnl();});
  const pool = paint(fetchPool, () => {renderPool(); renderParams(); renderMarkets(); renderPositions(); startLiveWS();});
  const factors = paint(fetchFactors, renderMarkets);
  const system = paint(fetchSystemStatus, () => {renderSystemInfo(); updateTopbar(); renderSessionPanel();});
  const config = paint(fetchConfig, renderParams);
  const history = paint(fetchEquityHistory, renderEquityChart);
  const signals = auditTabVisible('siglog') ? paint(fetchSignals, renderSignals) : Promise.resolve();
  if (!auditTabVisible('siglog')) {
    const count = document.getElementById('siglog-count');
    if (count) count.textContent = '待加载';
  }
  const radar = paint(fetchMarketRadar, renderMarkets);
  const priceHistory = paint(refreshPriceHistory, renderMarkets);
  const freshness = paint(fetchFreshness, () => {renderFreshness(); updateTopbar();});
  const dataCenter = paint(refreshDataCenter, renderDataCenter);
  await Promise.all([
    account.finally(() => startPollingGroup('fast')),
    Promise.all([factors, radar, signals]).finally(() => startPollingGroup('market')),
    Promise.all([trades, stats, history]).finally(() => startPollingGroup('medium')),
    Promise.all([risk, pool, system, config, priceHistory, freshness, dataCenter])
      .finally(() => startPollingGroup('slow')),
  ]);
}

const _pollTimers = {};
const _pollFailures = {};
let _pollingReady = false;
const _pollGroups = {fast: [pollFast, 2000], market: [pollMarket, 10000], medium: [pollMedium, 10000], slow: [pollSlow, 30000]};
const _startedPollGroups = new Set();
function startPollingGroup(name) {
  if (_startedPollGroups.has(name)) return;
  _startedPollGroups.add(name);
  _pollingReady = true;
  schedulePoll(name, _pollGroups[name][1]);
}
const POLL_BACKOFF_CAP_MS = 8000;
function schedulePoll(name, delay) {
  clearTimeout(_pollTimers[name]);
  if (document.hidden || !_startedPollGroups.has(name)) return;
  _pollTimers[name] = setTimeout(async () => {
    if (document.hidden) return;
    let ok = false;
    try { ok = (await _pollGroups[name][0]()) !== false; }
    catch (error) { console.error('panel refresh failed:', name, error); }
    _pollFailures[name] = ok ? 0 : Math.min((_pollFailures[name] || 0) + 1, 4);
    const base = _pollGroups[name][1];
    schedulePoll(name, Math.max(base, Math.min(POLL_BACKOFF_CAP_MS, base * 2 ** _pollFailures[name])));
  }, delay);
}
function resumePolling() {
  if (!_pollingReady || document.hidden) return;
  // Stagger groups on return, rather than starting fourteen requests together.
  for (const [name, delay] of [['fast', 0], ['market', 200], ['medium', 400], ['slow', 600]]) {
    if (_startedPollGroups.has(name)) schedulePoll(name, delay);
  }
  startLiveWS();
}
document.addEventListener('visibilitychange', () => {
  for (const timer of Object.values(_pollTimers)) clearTimeout(timer);
  if (!document.hidden) resumePolling();
});
window.addEventListener('online', resumePolling);
window.addEventListener('resize', () => { if (!document.hidden) renderEquityChart(); });

// Start

  // Audit Center Tabs
  document.querySelectorAll('.audit-tab-btn[data-audit-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      const tabName = btn.dataset.auditTab;
      document.querySelectorAll('.audit-tab-btn[data-audit-tab]').forEach(b => b.classList.toggle('active', b === btn));
      document.querySelectorAll('.audit-tab-content').forEach(c => {
        c.classList.toggle('active', c.id === 'audit-tab-' + tabName);
      });
      if (tabName === 'siglog') fetchSignals().then(renderSignals);
      if (tabName === 'pool') fetchPool().then(() => {renderPool(); renderParams(); renderMarkets(); startLiveWS();});
      if (tabName === 'specs') renderParams();
      if (tabName === 'system') { renderSystemInfo(); renderFreshness(); refreshDataCenter().then(renderDataCenter); }
    });
  });

init().catch(error => console.error('panel initial data failed:', error));

// Day and night. Automatic by Beijing time unless chosen; the page head applies it before first paint.
const THEME_LABEL = {auto: '自动', day: '白天', night: '夜间'};
const THEME_NEXT = {auto: 'night', night: 'day', day: 'auto'};
function themeMode() {
  try { return localStorage.getItem('xnlh-theme') || 'auto'; } catch (e) { return 'auto'; }
}
function applyTheme() {
  const mode = THEME_LABEL[themeMode()] ? themeMode() : 'auto';
  const hour = (new Date().getUTCHours() + 8) % 24;
  const night = mode === 'night' || (mode === 'auto' && (hour >= 18 || hour < 7));
  if (document.documentElement) document.documentElement.dataset.theme = night ? 'night' : 'day';
  const btn = document.getElementById('theme-btn');
  if (btn) btn.textContent = THEME_LABEL[mode] + (mode === 'auto' ? (night ? '·夜' : '·昼') : '');
}
document.querySelectorAll('#theme-btn').forEach(btn => btn.addEventListener('click', () => {
  try { localStorage.setItem('xnlh-theme', THEME_NEXT[themeMode()] || 'night'); } catch (e) {}
  applyTheme();
}));
document.querySelectorAll('#svc-link').forEach(link => link.addEventListener('click', () => {
  document.querySelectorAll('.audit-tab-btn[data-audit-tab="system"]').forEach(tab => tab.click());
  const center = document.getElementById('sec-audit-center');
  if (center && center.scrollIntoView) center.scrollIntoView({behavior: 'smooth', block: 'start'});
}));
applyTheme();
setInterval(applyTheme, 60000);

// ===== BACKGROUND VIDEO CONTROLLER (2026-08-30) =====
(function initVideoBg() {
  const v = document.getElementById('bg-video');
  if (!v) return;
  v.muted = true;
  v.defaultMuted = true;
  v.playsInline = true;

  function ensurePlay() {
    if (v.paused) {
      const p = v.play();
      if (p && typeof p.catch === 'function') {
        p.catch(() => {
          const unlock = () => {
            v.play().catch(() => {});
            ['click', 'touchstart', 'keydown'].forEach(e => document.removeEventListener(e, unlock));
          };
          ['click', 'touchstart', 'keydown'].forEach(e => document.addEventListener(e, unlock, { once: true }));
        });
      }
    }
  }

  ensurePlay();
  window.addEventListener('load', ensurePlay);

  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && v.paused) {
      v.play().catch(() => {});
    }
  });
})();

// ===== REAL-TIME SNOW PARTICLE ENGINE (2026-08-30 · 极致轻量 60fps) =====
(function initSnowEngine() {
  const canvas = document.getElementById('snow-canvas');
  if (!canvas) return;
  const motion = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  let width = 0;
  let height = 0;
  let dpr = 1;
  const flakes = [];
  const isMobile = window.innerWidth <= 768;
  const FLAKE_COUNT = isMobile ? 25 : 45;

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    canvas.style.width = width + 'px';
    canvas.style.height = height + 'px';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function createFlake(randomY = true) {
    return {
      x: Math.random() * (width || window.innerWidth),
      y: randomY ? Math.random() * (height || window.innerHeight) : -10,
      r: Math.random() * 2.0 + 0.8,
      alpha: Math.random() * 0.45 + 0.25,
      speedY: Math.random() * 0.9 + 0.5,
      speedX: Math.random() * 0.4 - 0.2,
      angle: Math.random() * Math.PI * 2,
      swaySpeed: Math.random() * 0.015 + 0.008,
      swayRange: Math.random() * 1.0 + 0.3
    };
  }

  window.addEventListener('resize', resize);
  resize();

  for (let i = 0; i < FLAKE_COUNT; i++) {
    flakes.push(createFlake(true));
  }

  let animFrameId = null;

  function draw() {
    ctx.clearRect(0, 0, width, height);

    for (let i = 0; i < flakes.length; i++) {
      const f = flakes[i];
      f.angle += f.swaySpeed;
      f.y += f.speedY;
      f.x += f.speedX + Math.sin(f.angle) * f.swayRange;

      if (f.y > height + 10) {
        flakes[i] = createFlake(false);
      }
      if (f.x > width + 10) f.x = -10;
      if (f.x < -10) f.x = width + 10;

      ctx.beginPath();
      ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2, false);
      ctx.fillStyle = `rgba(255, 255, 255, ${f.alpha})`;
      ctx.fill();
    }

    if (!document.hidden && !(motion && motion.matches)) {
      animFrameId = requestAnimationFrame(draw);
    } else {
      animFrameId = null;
    }
  }

  function updateAnimation() {
    if (document.hidden || (motion && motion.matches)) {
      if (animFrameId !== null) cancelAnimationFrame(animFrameId);
      animFrameId = null;
      ctx.clearRect(0, 0, width, height);
    } else if (animFrameId === null) animFrameId = requestAnimationFrame(draw);
  }
  document.addEventListener('visibilitychange', updateAnimation);
  if (motion && motion.addEventListener) motion.addEventListener('change', updateAnimation);
  updateAnimation();
})();

