// XNLH panel: account, recorder, live outcome markets, data and services. Read-only.
// One request every 10 s. A lost request keeps each card's last good answer for up to 90 s and says so once;
// an answer the server marks as failed is believed at once, so an old number never pretends to be current.
'use strict';

const POLL_MS = 10000;
const HOLD_MS = 90000;
const SERVICE_NAMES = {'xnlh-onchain-recorder': '链上录制器', 'xnlh-market-collector': 'xyz 采集器', 'xnlh-dashboard': '面板'};
const LANTERNS = {'xnlh-onchain-recorder': 'svc-recorder', 'xnlh-market-collector': 'svc-collector', 'xnlh-dashboard': 'svc-dashboard'};
const last = {};          // section -> {body, at}
let lastAnswerAt = 0;

function el(id) { return document.getElementById(id); }
function esc(s) { return String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c])); }
function money(v) { return v == null ? '--' : '$' + Number(v).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
function num(v, d = 4) { return v == null ? '--' : String(Number(Number(v).toFixed(d))); }
function ago(s) {
  if (s == null) return '没有';
  if (s < 90) return Math.round(s) + ' 秒前';
  if (s < 5400) return Math.round(s / 60) + ' 分钟前';
  if (s < 172800) return Math.round(s / 3600) + ' 小时前';
  return Math.round(s / 86400) + ' 天前';
}
function cell(value, label, cls = 'neutral') {
  return `<div class="stat-cell"><span class="stat-cell-val ${cls}">${esc(value)}</span><span class="stat-cell-sub">${esc(label)}</span></div>`;
}
function kv(label, value, cls = '') { return `<div class="kv"><span>${esc(label)}</span><b class="${cls}">${esc(value)}</b></div>`; }

// What a card shows: the new answer, the last good one while it is recent, or nothing.
function pick(name, fresh, lost) {
  if (!lost && fresh && fresh.ok) { last[name] = {body: fresh, at: Date.now()}; return {body: fresh, held: false}; }
  if (lost && last[name] && Date.now() - last[name].at <= HOLD_MS) return {body: last[name].body, held: true};
  if (!lost && fresh && !fresh.ok) { delete last[name]; return {error: fresh.error}; }
  return {error: lost ? '连不上服务器' : '还没有数据'};
}
function mark(cardId, state) {
  const card = el(cardId);
  if (!card) return;
  card.classList.toggle('stale', Boolean(state.held));
  const title = card.querySelector('.panel-title');
  let tag = title && title.querySelector('.stale-tag');
  if (state.held && title && !tag) { tag = document.createElement('span'); tag.className = 'stale-tag'; title.appendChild(tag); }
  if (tag) { if (state.held) tag.textContent = '上次的数据'; else tag.remove(); }
}

function renderAccount(state) {
  mark('card-account', state);
  if (state.error) { el('eq-val').textContent = '$ --'; el('account-cells').innerHTML = cell('读不到', state.error); el('account-sub').textContent = ''; return; }
  const a = state.body;
  if (!a.configured) { el('eq-val').textContent = '$ --'; el('account-sub').textContent = '面板没配置账户地址'; el('account-cells').innerHTML = ''; return; }
  el('eq-val').textContent = money(a.equity);
  el('account-sub').textContent = '合约账户 + 现货 USDC';
  const stop = a.stop_room == null ? cell('未开始', '离 200 U 总止损') : cell(money(a.stop_room), '离 200 U 总止损', a.stop_room < 50 ? 'neg' : 'neutral');
  el('account-cells').innerHTML = cell(money(a.withdrawable), '可提') + cell(a.perp_positions, '永续持仓')
    + cell(a.outcome_positions, '结果合约持仓') + cell(a.open_orders ?? '--', '挂单') + stop + cell('', '');
}

function renderRecorder(state) {
  mark('card-recorder', state);
  if (state.error) { el('recorder-sub').textContent = ''; el('recorder-cells').innerHTML = cell('读不到', state.error); return; }
  const r = state.body;
  const age = r.last_write_age_s;
  el('recorder-sub').textContent = age != null && age < 300 ? '正在录' : '最近没有新数据';
  el('recorder-cells').innerHTML = cell(r.outcomes_live, '份在售合约') + cell(ago(age), '最近写入', age != null && age > 300 ? 'neg' : 'neutral')
    + cell(r.today_files, '今天的文件') + cell(r.today_mb + ' MB', '今天的数据量');
}

function renderData(state) {
  mark('card-data', state);
  if (state.error) { el('data-rows').innerHTML = kv('读不到', state.error); return; }
  const d = state.body;
  const day = d.candles_1m_day ? d.candles_1m_day.slice(0, 4) + '-' + d.candles_1m_day.slice(4, 6) + '-' + d.candles_1m_day.slice(6) : '没有';
  const late = (s, limit) => (s == null || s > limit ? 'neg' : '');
  el('data-rows').innerHTML = kv('1m K 线最新一天', day) + kv('xyz 采集器', ago(d.collector_age_s), late(d.collector_age_s, 600))
    + kv('服务器备份', ago(d.server_backup_age_s), late(d.server_backup_age_s, 129600))
    + kv('拉回本机', ago(d.local_pull_age_s), late(d.local_pull_age_s, 129600));
}

function renderServices(state) {
  mark('card-services', state);
  const units = state.error ? {} : state.body.units;
  el('service-rows').innerHTML = state.error ? kv('读不到', state.error)
    : Object.entries(SERVICE_NAMES).map(([unit, name]) => kv(name, units[unit] === 'active' ? '在运行' : (units[unit] || '未知'),
      units[unit] === 'active' ? 'pos' : 'neg')).join('');
  for (const [unit, id] of Object.entries(LANTERNS)) {
    const lamp = el(id);
    if (lamp) { lamp.classList.toggle('on', units[unit] === 'active'); lamp.classList.toggle('off', units[unit] !== 'active'); }
  }
  return units;
}

function renderOutcomes(state) {
  mark('card-outcomes', state);
  const body = el('outcome-rows');
  if (state.error) { body.innerHTML = `<tr><td colspan="8">${esc(state.error)}</td></tr>`; return; }
  const o = state.body;
  el('outcomes-sub').textContent = `在售 ${o.count} 份价格合约，按到期时间排` + (o.rows.length < o.count ? `，先显示 ${o.rows.length} 份` : '');
  body.innerHTML = o.rows.length ? o.rows.map(r => `<tr><td>${esc(r.underlying || '--')}</td><td>${r.kind === 'touch' ? '触及' : '到期高于'}</td>`
    + `<td>${num(r.target)}</td><td>${num(r.mark)}</td><td>${esc(r.expiry || '--')}</td>`
    + `<td>${num(r.bid)}</td><td>${num(r.ask)}</td><td>${num(r.mid)}</td></tr>`).join('')
    : '<tr><td colspan="8">现在没有在售的价格合约</td></tr>';
}

function renderHealth(units, lost) {
  const down = Object.entries(SERVICE_NAMES).filter(([u]) => units && units[u] && units[u] !== 'active').map(([, n]) => n);
  el('health-line').textContent = lost ? '连不上服务器' : (down.length ? down.join('、') + '没在运行' : '服务都在运行');
  const banner = el('net-banner');
  banner.hidden = !lost;
  if (lost) banner.textContent = '暂时连不上服务器，下面是最近一次读到的数据（最多保留 90 秒）。';
}

async function poll() {
  let data = null;
  let lost = false;
  try {
    const r = await fetch('/api/overview', {cache: 'no-store'});
    if (!r.ok) throw new Error('HTTP ' + r.status);
    data = await r.json();
    lastAnswerAt = Date.now();
  } catch (e) { lost = true; }
  const get = name => pick(name, data && data[name], lost);
  renderAccount(get('account'));
  renderRecorder(get('recorder'));
  renderData(get('data'));
  renderOutcomes(get('outcomes'));
  renderHealth(renderServices(get('services')), lost);
}

function updateClock() {
  const now = Date.now();
  el('clock').textContent = 'UTC ' + new Date(now).toISOString().slice(11, 19);
  el('clock-bj').textContent = '北京 ' + new Date(now + 8 * 3600000).toISOString().slice(11, 19);
  const up = el('updated-ago');
  if (up && up.lastChild) up.lastChild.textContent = lastAnswerAt ? ago((now - lastAnswerAt) / 1000) + '更新' : '--';
}

setInterval(updateClock, 1000);
updateClock();
poll();
setInterval(poll, POLL_MS);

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

