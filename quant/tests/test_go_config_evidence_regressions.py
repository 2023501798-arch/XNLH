"""T-FIX-20261019-GO-CONFIG-EVIDENCE: Go 配置证据、缓存失效、未知状态与真实前端脚本渲染回归测试套件。

覆盖链路：
1. 静态 HTML 规范卡片初始文案校验 (无伪造实时参数)；
2. 真实内嵌 panel.js 脚本在受控 DOM + 真实 api() + 受控 fetch 下执行；
3. codex 集中预审反例 (unavailable+valid=false, 缺失 sweep, 缺失 take_profit, unknown 携带旧版本与注入标签)；
4. 真实 fetch 注入 HTTP 500、JSON 解析失败、网络异常短路全失效；
5. 真实持仓对象保留与隔离不变量；
6. 账户地址与策略可用性解耦、零地址 WebSocket 订阅拦截。
"""
import json
import os
import shutil
import subprocess
import sys
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HTML_GO = os.path.join(ROOT, "quant-go", "pkg", "serve", "assets", "templates", "terminal_v6.html")
JS_GO = os.path.join(ROOT, "quant-go", "pkg", "serve", "assets", "static", "js", "panel.js")
CSS_GO = os.path.join(ROOT, "quant-go", "pkg", "serve", "assets", "static", "css", "panel.css")

HTML_PY = os.path.join(ROOT, "quant", "dashboard", "templates", "terminal_v6.html")
JS_PY = os.path.join(ROOT, "quant", "dashboard", "static", "js", "panel.js")
CSS_PY = os.path.join(ROOT, "quant", "dashboard", "static", "css", "panel.css")

TARGET_JS_LIST = [JS_GO, JS_PY]


def test_clean_initial_templates_and_assets_parity():
    """验证 Go 与 Python 双端静态资源 (HTML/JS/CSS) 100% 逐字节同源防腐，且初始文案干净。"""
    import hashlib

    assert os.path.exists(HTML_GO) and os.path.exists(HTML_PY), "HTML 模板不存在"
    assert os.path.exists(JS_GO) and os.path.exists(JS_PY), "panel.js 不存在"
    assert os.path.exists(CSS_GO) and os.path.exists(CSS_PY), "panel.css 不存在"

    # 1. 验证三对静态资源 SHA256 逐字节一致
    pairs = [
        ("templates/terminal_v6.html", HTML_GO, HTML_PY),
        ("static/js/panel.js", JS_GO, JS_PY),
        ("static/css/panel.css", CSS_GO, CSS_PY),
    ]
    for rel_name, p_go, p_py in pairs:
        with open(p_go, "rb") as fg, open(p_py, "rb") as fp:
            h_go = hashlib.sha256(fg.read()).hexdigest()
            h_py = hashlib.sha256(fp.read()).hexdigest()
            assert h_go == h_py, f"{rel_name} 两端哈希不一致: Go={h_go} != Py={h_py}"

    # 2. 验证双端初始 HTML 模板不写死特定运行版本冒称实时冻结
    for html_path in [HTML_GO, HTML_PY]:
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
        assert "momentum_breakout v2.0 冻结参数" not in html
        assert "运行配置未同步 (待加载)" in html
        assert "顺势动量真突破 (实体 Body≥0.55" not in html
        assert "顺势动量真突破 (运行阈值待同步)" in html
        assert "持仓 3H · 动态SL 前2根极值±0.3% · 硬止损 3.0% · 止盈 8.0%" not in html
        assert "动态SL与风控退出规则 (运行阈值待同步)" in html
        assert "2.0x 杠杆 · CROSS 全仓保证金 · 5 标的均分" not in html
        assert "保证金模式未知 (运行杠杆与标的上限待同步)" in html


def _get_node_runtime():
    """查找可用的 Node.js 运行器。"""
    cands = [
        shutil.which("node"),
        shutil.which("node.exe"),
        "/mnt/c/Program Files/nodejs/node.exe",
    ]
    for c in cands:
        if c and os.path.exists(c):
            return c
    return None


NODE_HARNESS_JS = r"""
const fs = require('fs');
const vm = require('vm');

const jsPath = process.argv[2];
const scenario = process.argv[3];
const jsCode = fs.readFileSync(jsPath, 'utf8');

async function createDOMContext(initialHandler) {
  const elements = {};
  function makeNode(id = '') {
    const node = {
      id,
      innerHTML: '',
      textContent: '',
      className: '',
      style: {},
      dataset: {},
      children: [],
      classList: {
        add: () => {},
        remove: () => {},
        contains: () => false,
      },
      querySelectorAll: () => [],
      querySelector: () => null,
      addEventListener: () => {},
      removeEventListener: () => {},
    };
    node.parentElement = {
      parentElement: {
        querySelector: () => null,
        querySelectorAll: () => []
      },
      querySelector: () => null,
      querySelectorAll: () => []
    };
    return node;
  }

  function getEl(id) {
    if (id === 'snow-canvas') return null;
    if (!elements[id]) {
      elements[id] = makeNode(id);
    }
    return elements[id];
  }

  const document = {
    getElementById: (id) => getEl(id),
    querySelectorAll: () => [],
    querySelector: (sel) => {
      if (sel === '#eq-val') return getEl('eq-val');
      return makeNode();
    },
    addEventListener: () => {},
    removeEventListener: () => {},
  };

  const wsMessages = [];
  class MockWebSocket {
    constructor(url) {
      this.url = url;
      this.readyState = 1; // WebSocket.OPEN
    }
    send(msg) {
      wsMessages.push(JSON.parse(msg));
    }
  }
  MockWebSocket.OPEN = 1;

  let currentConfigHandler = initialHandler || (async () => ({
    ok: true,
    json: async () => ({ status: 'unknown' })
  }));

  const mockFetch = async (url, opts) => {
    if (url === '/api/engine_config') {
      return currentConfigHandler();
    }
    // 默认空响应让 init() 中其他并发请求受控完成
    return {
      ok: true,
      json: async () => ({})
    };
  };

  const ctx = {
    document,
    window: { addEventListener: () => {}, innerWidth: 1024 },
    WebSocket: MockWebSocket,
    fetch: mockFetch,
    setInterval: () => {},
    clearInterval: () => {},
    setTimeout: (fn, ms) => {},
    clearTimeout: () => {},
    console: { log: () => {}, error: () => {} },
    getEl,
    getWsMessages: () => wsMessages,
    setConfigHandler: (fn) => { currentConfigHandler = fn; },
    evalInContext: (code) => vm.runInContext(code, ctx),
  };

  vm.createContext(ctx);
  // 执行真实 Go 内嵌 panel.js，保留真实 api() helper
  vm.runInContext(jsCode, ctx);

  // 让脚本末尾自动触发的 init() 并发请求完成并释放 _inflight 锁
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));

  return ctx;
}

async function runScenario() {

  if (scenario === 'entry_clock_spec') {
    const ctx = await createDOMContext();
    const base = {
      version: 'test', factor: 'breakout', leverage: 2,
      factor_params: {hold_hours: 3, wick_threshold: .38, body_threshold: .55, enable_sweep: false},
      risk_params: {fixed_sl: .03, trailing_sl: .015, be_threshold: .015, take_profit: .08, max_positions: 5}
    };
    ctx.evalInContext('DATA.config = ' + JSON.stringify(base));
    const output = {};
    for (const date of ['2026-10-30', '2026-11-02', '2027-03-15']) {
      ctx.evalInContext('renderParams(new Date(' + JSON.stringify(date + 'T12:00:00Z') + '))');
      output[date] = ctx.getEl('spec-entry-windows').textContent;
    }
    ctx.evalInContext('DATA.config = null; renderParams()');
    output.unknown = ctx.getEl('spec-entry-windows').textContent;
    console.log(JSON.stringify(output));
    return;
  }
  if (scenario === 'codex_cases') {
    const ctx = await createDOMContext();
    const base = {
      version: 'test',
      factor: 'breakout',
      leverage: 2,
      factor_params: {
        hold_hours: 3,
        wick_threshold: 0.38,
        body_threshold: 0.55,
        enable_sweep: false
      },
      risk_params: {
        fixed_sl: 0.03,
        trailing_sl: 0.015,
        be_threshold: 0.015,
        take_profit: 0.08,
        max_positions: 5
      }
    };
    const cases = {
      unavailable: Object.assign({}, base, { status: 'unavailable', valid: false }),
      stale: Object.assign({}, base, { status: 'stale' }),
      degraded: Object.assign({}, base, { status: 'degraded' }),
      invalid_status_type: Object.assign({}, base, { status: false }),
      invalid_valid_type: Object.assign({}, base, { valid: 'false' }),
      invalid_valid_zero: Object.assign({}, base, { valid: 0 }),
      unrecognized_status: Object.assign({}, base, { status: 'custom_unrecognized_status' }),
      empty_status: Object.assign({}, base, { status: '' }),
      status_available: Object.assign({}, base, { status: 'available', valid: true }),
      legacy_complete_response: base,
      missing_sweep: JSON.parse(JSON.stringify(base)),
      missing_take_profit: JSON.parse(JSON.stringify(base)),
      unknown_version: Object.assign({}, base, {
        status: 'unknown',
        version: '<img src=x onerror=alert(1)>',
        factor_display: '<svg onload=alert(2)>'
      })
    };
    delete cases.missing_sweep.factor_params.enable_sweep;
    delete cases.missing_take_profit.risk_params.take_profit;

    const out = {};
    for (const [key, value] of Object.entries(cases)) {
      ctx.payload = value;
      ctx.evalInContext('DATA.config = payload; renderParams();');
      out[key] = {
        hash: ctx.getEl('param-hash-line').textContent,
        html: ctx.getEl('params-text').innerHTML,
        version: ctx.getEl('params-ver-sub').textContent
      };
    }
    console.log(JSON.stringify(out));
    return;
  }

  if (scenario === 'cache_invalidation_real_fetch') {
    const base = {
      version: 'test_v1',
      factor: 'breakout',
      factor_display: 'momentum',
      leverage: 2.0,
      factor_params: { hold_hours: 3, wick_threshold: 0.38, body_threshold: 0.55, enable_sweep: false },
      risk_params: { fixed_sl: 0.03, trailing_sl: 0.015, be_threshold: 0.015, take_profit: 0.08, max_positions: 5 },
      account_address: '0x1234567890abcdef1234567890abcdef12345678'
    };
    // 阶段1: 真实 fetch 在 init 阶段即装入有效配置
    const ctx = await createDOMContext(async () => ({
      ok: true,
      json: async () => base
    }));
    const stage1 = {
      configNotNull: ctx.evalInContext('DATA.config !== null'),
      verSub: ctx.getEl('params-ver-sub').textContent,
      hash: ctx.getEl('param-hash-line').textContent,
      posSub: ctx.getEl('pos-lev-sub').textContent,
    };

    // 阶段2: 真实 fetch 注入 HTTP 500 并执行 fetchConfig()
    ctx.setConfigHandler(async () => ({
      ok: false,
      status: 500,
      statusText: 'Internal Server Error'
    }));
    await ctx.evalInContext('fetchConfig()');
    const stage2 = {
      configIsNull: ctx.evalInContext('DATA.config === null'),
      verSub: ctx.getEl('params-ver-sub').textContent,
      hash: ctx.getEl('param-hash-line').textContent,
      posSub: ctx.getEl('pos-lev-sub').textContent,
      trigRules: ctx.getEl('spec-trigger-rules').textContent,
      exitRules: ctx.getEl('spec-exit-rules').textContent,
    };

    console.log(JSON.stringify({ stage1, stage2 }));
    return;
  }

  if (scenario === 'fetch_failures_invalidate') {
    const base = {
      version: 'test_v1', factor: 'breakout', leverage: 2.0,
      factor_params: { hold_hours: 3, wick_threshold: 0.38, body_threshold: 0.55, enable_sweep: false },
      risk_params: { fixed_sl: 0.03, trailing_sl: 0.015, be_threshold: 0.015, take_profit: 0.08, max_positions: 5 }
    };
    const ctx = await createDOMContext(async () => ({
      ok: true,
      json: async () => base
    }));

    // 测试 json() reject
    ctx.setConfigHandler(async () => ({
      ok: true,
      json: async () => { throw new SyntaxError('Unexpected token < in JSON at position 0'); }
    }));
    await ctx.evalInContext('fetchConfig()');
    const jsonFailConfig = ctx.evalInContext('DATA.config');
    const jsonFailHash = ctx.getEl('param-hash-line').textContent;

    // 重新置为有效
    ctx.setConfigHandler(async () => ({ ok: true, json: async () => base }));
    await ctx.evalInContext('fetchConfig()');

    // 测试 network throw
    ctx.setConfigHandler(async () => {
      throw new Error('fetch failed: Connection refused');
    });
    await ctx.evalInContext('fetchConfig()');
    const netFailConfig = ctx.evalInContext('DATA.config');
    const netFailHash = ctx.getEl('param-hash-line').textContent;

    console.log(JSON.stringify({
      jsonFailConfig,
      jsonFailHash,
      netFailConfig,
      netFailHash
    }));
    return;
  }

  if (scenario === 'positions_preservation_real_objects') {
    const ctx = await createDOMContext();
    ctx.evalInContext(`
      DATA.positions = {
        "BTC": { symbol: "BTC", size: 1.0, quantity: 1.0, side: "long", entry_price: 60000, current_price: 61000, pnl: 1000 }
      };
      DATA.openPositions = [
        { symbol: "BTC", side: "long", entry_price: 60000, quantity: 1.0, entry_time: "2026-10-19T10:00:00" }
      ];
      DATA.positionValid = true; DATA.tradesStatus = 'ready';
      DATA.equity = 785.76;
    `);
    ctx.setConfigHandler(async () => ({ ok: false, status: 503 }));
    await ctx.evalInContext('fetchConfig()');
    ctx.evalInContext('renderTrades()');

    const pos = ctx.evalInContext('DATA.positions');
    const openPos = ctx.evalInContext('Object.entries(DATA.positions).map(([symbol,p])=>({...p,symbol}))');
    const eq = ctx.evalInContext('DATA.equity');
    const cfg = ctx.evalInContext('DATA.config');
    const tradesSub = ctx.getEl('trades-sub').textContent;

    console.log(JSON.stringify({ pos, openPos, equity: eq, config: cfg, tradesSub }));
    return;
  }

  if (scenario === 'valid_fixture_and_display_label') {
    const base = {
      version: 'BREAKOUT_V20',
      factor: 'dual_mode_1h',
      factor_display: 'momentum_breakout',
      leverage: 2.0,
      factor_params: {
        hold_hours: 3,
        wick_threshold: 0.38,
        body_threshold: 0.55,
        enable_sweep: false
      },
      risk_params: {
        fixed_sl: 0.03,
        trailing_sl: 0.015,
        be_threshold: 0.015,
        take_profit: 0.08,
        max_positions: 5
      }
    };
    const ctx = await createDOMContext(async () => ({ ok: true, json: async () => base }));

    console.log(JSON.stringify({
      hash: ctx.getEl('param-hash-line').textContent,
      verSub: ctx.getEl('params-ver-sub').textContent,
      posSub: ctx.getEl('pos-lev-sub').textContent,
      trigRules: ctx.getEl('spec-trigger-rules').textContent,
      exitRules: ctx.getEl('spec-exit-rules').textContent,
      levRules: ctx.getEl('spec-leverage-rules').textContent,
    }));
    return;
  }

  if (scenario === 'xss_escaping_in_valid_config') {
    const malicious = {
      version: '<img src=x onerror=alert(1)>',
      factor: 'breakout',
      factor_display: '<svg onload=alert(2)>',
      leverage: 2.0,
      factor_params: {
        hold_hours: 3,
        wick_threshold: 0.38,
        body_threshold: 0.55,
        enable_sweep: false
      },
      risk_params: {
        fixed_sl: 0.03,
        trailing_sl: 0.015,
        be_threshold: 0.015,
        take_profit: 0.08,
        max_positions: 5
      }
    };
    const ctx = await createDOMContext(async () => ({ ok: true, json: async () => malicious }));

    console.log(JSON.stringify({
      paramsInnerHTML: ctx.getEl('params-text').innerHTML,
      verSubTextContent: ctx.getEl('params-ver-sub').textContent,
    }));
    return;
  }

  if (scenario === 'zero_address_ws') {
    const ctx = await createDOMContext(async () => ({
      ok: true,
      json: async () => ({
        account_address: '0x0000000000000000000000000000000000000000'
      })
    }));
    console.log(JSON.stringify({
      msgs: ctx.getWsMessages(),
    }));
    return;
  }

  if (scenario === 'valid_address_ws') {
    const ctx = await createDOMContext(async () => ({
      ok: true,
      json: async () => ({
        status: 'unknown',
        account_address: '0x1234567890abcdef1234567890abcdef12345678'
      })
    }));
    console.log(JSON.stringify({
      msgs: ctx.getWsMessages(),
    }));
    return;
  }

  if (scenario === 'null_and_empty_config') {
    const ctx = await createDOMContext();
    ctx.evalInContext('DATA.config = null; renderParams();');
    const nullRes = {
      hash: ctx.getEl('param-hash-line').textContent,
      verSub: ctx.getEl('params-ver-sub').textContent,
      posSub: ctx.getEl('pos-lev-sub').textContent,
      trigRules: ctx.getEl('spec-trigger-rules').textContent,
    };
    ctx.evalInContext('DATA.config = {}; renderParams();');
    const emptyRes = {
      hash: ctx.getEl('param-hash-line').textContent,
      verSub: ctx.getEl('params-ver-sub').textContent,
      posSub: ctx.getEl('pos-lev-sub').textContent,
      trigRules: ctx.getEl('spec-trigger-rules').textContent,
    };
    console.log(JSON.stringify({ nullRes, emptyRes }));
    return;
  }

  throw new Error('Unknown scenario: ' + scenario);
}

runScenario().catch(err => {
  console.error(err);
  process.exit(1);
});
"""


def _run_node_scenario(scenario: str, target_js: str = JS_GO):
    node_bin = _get_node_runtime()
    if not node_bin:
        pytest.fail("未检测到可用 Node.js 运行器 (node/node.exe)，工单要求对真实 JS 脚本执行回归")

    js_path = target_js
    if node_bin.endswith(".exe") and js_path.startswith("/mnt/d/"):
        js_path = "D:/" + js_path[len("/mnt/d/"):]

    proc = subprocess.run(
        [node_bin, "-", js_path, scenario],
        input=NODE_HARNESS_JS,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.returncode == 0, f"Node 执行失败: stderr={proc.stderr}"
    return json.loads(proc.stdout.strip())


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_codex_prereview_cases(target_js):
    """R1 & R2 反例验证: 覆盖 codex 预审与复核状态校验失败组合及正向可用/旧响应兼容。"""
    res = _run_node_scenario("codex_cases", target_js=target_js)

    # 1. unavailable + valid=false + 完整旧字段
    unavail = res["unavailable"]
    assert unavail["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert unavail["version"] == "运行配置未知 (无可信源)"
    assert "信号模式未知" in unavail["html"]
    assert "出场与风控参数未知" in unavail["html"]
    assert "leverage --" in unavail["html"]
    assert "FROZEN PARAMS" not in unavail["hash"]

    # 2. 状态白名单外/未识别状态/类型异常反例全覆盖
    bad_status_keys = [
        "stale",
        "degraded",
        "invalid_status_type",
        "invalid_valid_type",
        "invalid_valid_zero",
        "unrecognized_status",
        "empty_status",
    ]
    for key in bad_status_keys:
        item = res[key]
        assert item["hash"] == "PARAM_HASH 未知 (无有效运行参数)", f"反例 {key} 仍产生了签名"
        assert item["version"] == "运行配置未知 (无可信源)", f"反例 {key} 仍显示了版本"
        assert "信号模式未知" in item["html"], f"反例 {key} 仍显示了模式"
        assert "出场与风控参数未知" in item["html"]
        assert "leverage --" in item["html"]

    # 3. 缺失 enable_sweep 但其余完整
    miss_sweep = res["missing_sweep"]
    assert miss_sweep["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert miss_sweep["version"] == "运行配置未知 (无可信源)"
    assert "信号模式未知" in miss_sweep["html"]

    # 4. 缺失 take_profit 但其余完整
    miss_tp = res["missing_take_profit"]
    assert miss_tp["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert miss_tp["version"] == "运行配置未知 (无可信源)"
    assert "出场与风控参数未知" in miss_tp["html"]

    # 5. unknown 状态且携带旧版本与未转义 HTML 标签
    unk_ver = res["unknown_version"]
    assert unk_ver["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert unk_ver["version"] == "运行配置未知 (无可信源)"
    assert "<img" not in unk_ver["html"]
    assert "<svg" not in unk_ver["html"]

    # 6. 正向正例: status='available', valid=true
    avail = res["status_available"]
    assert "参数展示标签 (非生产权威PARAM_HASH)" in avail["hash"]
    assert avail["version"] == "test · breakout"
    assert "纯 MODE B" in avail["html"]

    # 7. 正向正例: 兼容未带 status/valid 的既有完整旧响应
    legacy = res["legacy_complete_response"]
    assert "参数展示标签 (非生产权威PARAM_HASH)" in legacy["hash"]
    assert legacy["version"] == "test · breakout"
    assert "纯 MODE B" in legacy["html"]


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_cache_invalidation_real_fetch(target_js):
    """R4: 通过真实 api() + fetch 响应注入验证合法配置加载与随后失败即时失效。"""
    res = _run_node_scenario("cache_invalidation_real_fetch", target_js=target_js)
    stage1 = res["stage1"]
    assert stage1["configNotNull"] is True
    assert "test_v1 · momentum" in stage1["verSub"]
    assert "参数展示标签 (非生产权威PARAM_HASH)" in stage1["hash"]
    assert stage1["posSub"] == "2x leverage"

    stage2 = res["stage2"]
    assert stage2["configIsNull"] is True
    assert stage2["verSub"] == "运行配置未知 (无可信源)"
    assert stage2["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert stage2["posSub"] == "-- leverage"
    assert "未知" in stage2["trigRules"]
    assert "未知" in stage2["exitRules"]


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_fetch_failures_invalidate_cache(target_js):
    """R4: 验证 JSON 解析异常与网络层抛出异常均能触发缓存置空与未知状态展示。"""
    res = _run_node_scenario("fetch_failures_invalidate", target_js=target_js)
    assert res["jsonFailConfig"] is None
    assert res["jsonFailHash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert res["netFailConfig"] is None
    assert res["netFailHash"] == "PARAM_HASH 未知 (无有效运行参数)"


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_positions_preservation_real_objects(target_js):
    """R3 & R4: 验证真实持仓对象格式下配置失效不影响真实持仓与资金数据。"""
    res = _run_node_scenario("positions_preservation_real_objects", target_js=target_js)
    assert res["equity"] == 785.76
    assert "BTC" in res["pos"]
    assert len(res["openPos"]) == 1
    assert res["openPos"][0]["side"] == "long"
    assert res["config"] is None
    assert "1 OPEN · recent 0 CLOSED" in res["tradesSub"]


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_valid_fixture_and_display_label(target_js):
    """R1: 验证合法完整配置正确呈现，且 Param Hash 明确标记为参数展示标签而非权威签名。"""
    res = _run_node_scenario("valid_fixture_and_display_label", target_js=target_js)
    assert res["hash"] == "参数展示标签 (非生产权威PARAM_HASH) · mb1h_h3_w38_b55_sl3_ts15_2x_rb1"
    assert "BREAKOUT_V20 · momentum_breakout" in res["verSub"]
    assert res["posSub"] == "2x leverage"
    assert "55%" in res["trigRules"]
    assert "3%" in res["exitRules"]
    assert "8%" in res["exitRules"]
    assert "2x 杠杆" in res["levRules"]


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_xss_escaping_in_valid_config(target_js):
    """R2: 验证即使在有效配置中，含 HTML 标签的版本号与模型名均经安全转义。"""
    res = _run_node_scenario("xss_escaping_in_valid_config", target_js=target_js)
    assert "<img" not in res["paramsInnerHTML"]
    assert "&lt;img src=x onerror=alert(1)&gt;" in res["paramsInnerHTML"]
    assert "&lt;svg onload=alert(2)&gt;" in res["paramsInnerHTML"]
    assert res["verSubTextContent"] == "<img src=x onerror=alert(1)> · <svg onload=alert(2)>"


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_zero_address_no_ws_subscription(target_js):
    """验证全零地址坚决拦截，不触发 WebSocket webData2 订阅。"""
    res = _run_node_scenario("zero_address_ws", target_js=target_js)
    subscribed = [m for m in res["msgs"] if m.get("subscription", {}).get("type") == "webData2"]
    assert len(subscribed) == 0


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_valid_address_ws_subscription(target_js):
    """验证合法地址与策略可用性解耦，未知状态下合法地址仍可订阅 webData2。"""
    res = _run_node_scenario("valid_address_ws", target_js=target_js)
    subscribed = [m for m in res["msgs"] if m.get("subscription", {}).get("type") == "webData2"]
    assert len(subscribed) == 1
    assert subscribed[0]["subscription"]["user"] == "0x1234567890abcdef1234567890abcdef12345678"


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_null_and_empty_config(target_js):
    """验证 null 与空对象均完整显示未知。"""
    res = _run_node_scenario("null_and_empty_config", target_js=target_js)
    for key in ["nullRes", "emptyRes"]:
        r = res[key]
        assert r["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
        assert r["verSub"] == "运行配置未知 (无可信源)"
        assert r["posSub"] == "-- leverage"
        assert "未知" in r["trigRules"]


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_python_real_api_shared_panel_compatibility(target_js):
    """验证真实 Python Flask /api/engine_config 接口返回值能被共享前端脚本正常渲染；
    随后模拟读取失败，验证旧缓存失效且持仓/权益保持不受影响。
    """
    node_bin = _get_node_runtime()
    if not node_bin:
        pytest.fail("未检测到可用 Node.js 运行器 (node/node.exe)")

    runner_code = r'''
import os, sys, runpy, json, subprocess, tempfile, hashlib
from pathlib import Path
import pytest

root = Path(sys.argv[1])
candidate = Path(sys.argv[2])
target_js = sys.argv[3]
node_bin = sys.argv[4]
harness_js = sys.stdin.read()

with tempfile.TemporaryDirectory(dir=root / 'scratch', prefix='compat-runner-') as temp:
    os.environ['PYTHON_DOTENV_DISABLED'] = '1'
    os.environ['XNLH_DATA_DIR'] = temp
    os.environ['HL_MASTER_ADDRESS'] = '0x1111111111111111111111111111111111111111'
    os.environ['HL_ACCOUNT_ADDRESS'] = ''
    os.environ['EXCHANGE_TYPE'] = 'hyperliquid'
    sys.path.insert(0, str(candidate))
    sys.path.insert(0, str(candidate / 'quant'))

    t = runpy.run_path(str(candidate / 'quant/tests/test_dashboard_readonly.py'))
    with pytest.MonkeyPatch.context() as monkey:
        t['test_api_risk_status_and_engine_config_readonly'](Path(temp), monkey)
        app = t['dash_app']
        db = Path(temp) / 'trading_log.db'
        before_hash = hashlib.sha256(db.read_bytes()).hexdigest()

        # 1. 真实请求 Python /api/engine_config
        res = app.app.test_client().get(
            '/api/engine_config',
            headers={'Authorization': 'Basic dGVzdF91c2VyOnRlc3RfcGFzcw=='}
        )
        assert res.status_code == 200, f"Flask status code: {res.status_code}"
        payload = res.get_json()

        # 2. 确认只读调用未改变私有数据库
        after_hash = hashlib.sha256(db.read_bytes()).hexdigest()
        assert after_hash == before_hash, "私有数据库在只读接口请求后被修改"

    # 3. 构造 Node 渲染测试场景 (真实接口成功渲染 + 随后失败缓存失效)
    scenario_code = r"""
  if (scenario === 'python_actual_compat') {
    const payload = PAYLOAD_PLACEHOLDER;
    let failMode = false;
    const ctx = await createDOMContext(async () => {
      if (failMode) {
        return { ok: false, status: 500, json: async () => ({}) };
      }
      return { ok: true, json: async () => payload };
    });

    // 初始由真实接口响应渲染成功
    const stageSuccess = {
      hash: ctx.getEl('param-hash-line').textContent,
      version: ctx.getEl('params-ver-sub').textContent,
      leverage: ctx.getEl('pos-lev-sub').textContent,
      trigger: ctx.getEl('spec-trigger-rules').textContent,
      exit: ctx.getEl('spec-exit-rules').textContent,
    };

    // 设置持仓与权益
    ctx.evalInContext(`
      DATA.positionValid = true; DATA.tradesStatus = 'ready';
      DATA.equity = 785.76;
      DATA.openPositions = [{ symbol: 'BTC', side: 'long', entry_price: 60000, quantity: 1.0, entry_time: '2026-10-19T10:00:00' }];
      DATA.positions = { 'BTC': { symbol: 'BTC', size: 1.0, quantity: 1.0, side: 'long' } };
      renderTrades();
    `);

    // 随后模拟读取失败 (HTTP 500)
    failMode = true;
    ctx.evalInContext('DATA.config = null;'); // 触发失效
    await ctx.evalInContext('fetchConfig()');

    const stageFailure = {
      hash: ctx.getEl('param-hash-line').textContent,
      version: ctx.getEl('params-ver-sub').textContent,
      leverage: ctx.getEl('pos-lev-sub').textContent,
      configIsNull: ctx.evalInContext('DATA.config === null'),
      equity: ctx.evalInContext('DATA.equity'),
      openPositionsLen: ctx.evalInContext('Object.keys(DATA.positions).length'),
      tradesSub: ctx.getEl('trades-sub').textContent,
    };

    console.log(JSON.stringify({ stageSuccess, stageFailure }));
    return;
  }
""".replace('PAYLOAD_PLACEHOLDER', json.dumps(payload))

    harness = harness_js.replace(
        'async function runScenario() {',
        'async function runScenario() {\n' + scenario_code,
        1
    )

    js_arg = target_js
    if node_bin.endswith(".exe") and js_arg.startswith("/mnt/d/"):
        js_arg = "D:/" + js_arg[len("/mnt/d/"):]

    proc = subprocess.run(
        [node_bin, "-", js_arg, 'python_actual_compat'],
        input=harness,
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"Node failed: stderr={proc.stderr}"
    result = json.loads(proc.stdout)
    print(json.dumps(result))
'''

    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            runner_code,
            "/mnt/d/XNLH",
            ROOT,
            target_js,
            node_bin,
        ],
        input=NODE_HARNESS_JS,
        text=True,
        capture_output=True,
        timeout=40,
    )
    assert proc.returncode == 0, f"Python 兼容子进程失败: stderr={proc.stderr}"
    data = json.loads(proc.stdout.strip())
    s_succ = data["stageSuccess"]
    assert "参数展示标签 (非生产权威PARAM_HASH)" in s_succ["hash"]
    assert s_succ["version"] == "BREAKOUT_V20 · momentum_breakout"
    assert s_succ["leverage"] == "2x leverage"
    assert "55%" in s_succ["trigger"]
    assert "8%" in s_succ["exit"]

    s_fail = data["stageFailure"]
    assert s_fail["configIsNull"] is True
    assert s_fail["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert s_fail["version"] == "运行配置未知 (无可信源)"
    assert s_fail["leverage"] == "-- leverage"
    assert s_fail["equity"] == 785.76
    assert s_fail["openPositionsLen"] == 1
    assert "1 OPEN" in s_fail["tradesSub"]


@pytest.mark.parametrize("target_js", TARGET_JS_LIST, ids=["go_panel", "py_panel"])
def test_entry_clock_spec_tracks_dst_and_explains_closed_bar_evaluation(target_js):
    result = _run_node_scenario("entry_clock_spec", target_js=target_js)
    assert "美股 14/15/16 → 15/16/17" in result["2026-10-30"]
    assert "美股 15/16/17 → 16/17/18" in result["2026-11-02"]
    assert "美股 14/15/16 → 15/16/17" in result["2027-03-15"]
    for date in ("2026-10-30", "2026-11-02", "2027-03-15"):
        assert "韩股 01/02/03 → 02/03/04" in result[date]
        assert "UTC · K线起点 → 闭合评估" in result[date]
    assert result["unknown"] == "开仓时窗待同步"
    for template in (HTML_GO, HTML_PY):
        with open(template, encoding="utf-8") as f:
            assert 'id="spec-entry-windows">开仓时窗待同步</div>' in f.read()
