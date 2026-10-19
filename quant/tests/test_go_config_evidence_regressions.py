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
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HTML_GO = os.path.join(ROOT, "quant-go", "pkg", "serve", "assets", "templates", "terminal_v6.html")
JS_GO = os.path.join(ROOT, "quant-go", "pkg", "serve", "assets", "static", "js", "panel.js")


def test_clean_initial_go_template():
    """验证 Go 内嵌 HTML 模板初始文案不冒称实时运行参数已知。"""
    assert os.path.exists(HTML_GO), f"{HTML_GO} 不存在"
    assert os.path.exists(JS_GO), f"{JS_GO} 不存在"

    with open(HTML_GO, "r", encoding="utf-8") as f:
        html = f.read()

    # 1. 验证初始 HTML 不写死特定运行版本冒称实时冻结
    assert "momentum_breakout v2.0 冻结参数" not in html
    assert "运行配置未同步 (待加载)" in html

    # 2. 验证规范卡片不写死实时阈值数字冒充已知运行配置
    assert "顺势动量真突破 (实体 Body≥0.55" not in html
    assert "顺势动量真突破 (运行阈值待同步)" in html
    assert "持仓 3H · 动态SL 前2根极值±0.3% · 硬止损 3.0% · 止盈 8.0%" not in html
    assert "动态SL与风控退出规则 (运行阈值待同步)" in html
    assert "2.0x 杠杆 · CROSS 全仓保证金 · 5 标的均分" not in html
    assert "全仓保证金 (运行杠杆与标的上限待同步)" in html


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
      DATA.equity = 785.76;
    `);
    ctx.setConfigHandler(async () => ({ ok: false, status: 503 }));
    await ctx.evalInContext('fetchConfig()');
    ctx.evalInContext('renderTrades()');

    const pos = ctx.evalInContext('DATA.positions');
    const openPos = ctx.evalInContext('DATA.openPositions');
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


def _run_node_scenario(scenario):
    node_bin = _get_node_runtime()
    if not node_bin:
        pytest.fail("未检测到可用 Node.js 运行器 (node/node.exe)，工单要求对真实 JS 脚本执行回归")

    target_js = JS_GO
    if node_bin.endswith(".exe") and target_js.startswith("/mnt/d/"):
        target_js = "D:/" + target_js[len("/mnt/d/"):]

    proc = subprocess.run(
        [node_bin, "-", target_js, scenario],
        input=NODE_HARNESS_JS,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.returncode == 0, f"Node 执行失败: stderr={proc.stderr}"
    return json.loads(proc.stdout.strip())


def test_codex_prereview_cases():
    """R1 & R2 反例验证: 覆盖 codex 预审与复核状态校验失败组合及正向可用/旧响应兼容。"""
    res = _run_node_scenario("codex_cases")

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


def test_cache_invalidation_real_fetch():
    """R4: 通过真实 api() + fetch 响应注入验证合法配置加载与随后失败即时失效。"""
    res = _run_node_scenario("cache_invalidation_real_fetch")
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


def test_fetch_failures_invalidate_cache():
    """R4: 验证 JSON 解析异常与网络层抛出异常均能触发缓存置空与未知状态展示。"""
    res = _run_node_scenario("fetch_failures_invalidate")
    assert res["jsonFailConfig"] is None
    assert res["jsonFailHash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert res["netFailConfig"] is None
    assert res["netFailHash"] == "PARAM_HASH 未知 (无有效运行参数)"


def test_positions_preservation_real_objects():
    """R3 & R4: 验证真实持仓对象格式下配置失效不影响真实持仓与资金数据。"""
    res = _run_node_scenario("positions_preservation_real_objects")
    assert res["equity"] == 785.76
    assert "BTC" in res["pos"]
    assert len(res["openPos"]) == 1
    assert res["openPos"][0]["side"] == "long"
    assert res["config"] is None
    assert "1 OPEN · recent 0 CLOSED" in res["tradesSub"]


def test_valid_fixture_and_display_label():
    """R1: 验证合法完整配置正确呈现，且 Param Hash 明确标记为参数展示标签而非权威签名。"""
    res = _run_node_scenario("valid_fixture_and_display_label")
    assert res["hash"] == "参数展示标签 (非生产权威PARAM_HASH) · mb1h_h3_w38_b55_sl3_ts15_2x_rb1"
    assert "BREAKOUT_V20 · momentum_breakout" in res["verSub"]
    assert res["posSub"] == "2x leverage"
    assert "55%" in res["trigRules"]
    assert "3%" in res["exitRules"]
    assert "8%" in res["exitRules"]
    assert "2x 杠杆" in res["levRules"]


def test_xss_escaping_in_valid_config():
    """R2: 验证即使在有效配置中，含 HTML 标签的版本号与模型名均经安全转义。"""
    res = _run_node_scenario("xss_escaping_in_valid_config")
    assert "<img" not in res["paramsInnerHTML"]
    assert "&lt;img src=x onerror=alert(1)&gt;" in res["paramsInnerHTML"]
    assert "&lt;svg onload=alert(2)&gt;" in res["paramsInnerHTML"]
    assert res["verSubTextContent"] == "<img src=x onerror=alert(1)> · <svg onload=alert(2)>"


def test_zero_address_no_ws_subscription():
    """验证全零地址坚决拦截，不触发 WebSocket webData2 订阅。"""
    res = _run_node_scenario("zero_address_ws")
    subscribed = [m for m in res["msgs"] if m.get("subscription", {}).get("type") == "webData2"]
    assert len(subscribed) == 0


def test_valid_address_ws_subscription():
    """验证合法地址与策略可用性解耦，未知状态下合法地址仍可订阅 webData2。"""
    res = _run_node_scenario("valid_address_ws")
    subscribed = [m for m in res["msgs"] if m.get("subscription", {}).get("type") == "webData2"]
    assert len(subscribed) == 1
    assert subscribed[0]["subscription"]["user"] == "0x1234567890abcdef1234567890abcdef12345678"


def test_null_and_empty_config():
    """验证 null 与空对象均完整显示未知。"""
    res = _run_node_scenario("null_and_empty_config")
    for key in ["nullRes", "emptyRes"]:
        r = res[key]
        assert r["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
        assert r["verSub"] == "运行配置未知 (无可信源)"
        assert r["posSub"] == "-- leverage"
        assert "未知" in r["trigRules"]
