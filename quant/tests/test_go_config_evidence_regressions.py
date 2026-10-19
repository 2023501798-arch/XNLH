"""T-FIX-20261019-GO-CONFIG-EVIDENCE: Go 配置证据、缓存失效、未知状态与真实前端脚本渲染回归测试套件。

覆盖链路：
1. 静态 HTML 规范卡片初始文案与同源哈希校验 (无伪造实时参数)；
2. 真实内嵌 panel.js 脚本在受控 DOM 下执行 fetchConfig / renderParams；
3. 无配置、空对象、缺字段、非法类型、零地址与缓存失效场景全覆盖；
4. 真实有效配置渲染与持仓数据隔离不变量。
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HTML_GO = os.path.join(ROOT, "quant-go", "pkg", "serve", "assets", "templates", "terminal_v6.html")
HTML_PY = os.path.join(ROOT, "quant", "dashboard", "templates", "terminal_v6.html")

JS_GO = os.path.join(ROOT, "quant-go", "pkg", "serve", "assets", "static", "js", "panel.js")
JS_PY = os.path.join(ROOT, "quant", "dashboard", "static", "js", "panel.js")


def test_asset_parity_and_clean_initial_html():
    """验证 HTML 与 JS 资产同源哈希一致性，且初始 HTML 不冒称运行参数已知。"""
    assert os.path.exists(HTML_GO), f"{HTML_GO} 不存在"
    assert os.path.exists(HTML_PY), f"{HTML_PY} 不存在"
    assert os.path.exists(JS_GO), f"{JS_GO} 不存在"
    assert os.path.exists(JS_PY), f"{JS_PY} 不存在"

    with open(HTML_GO, "rb") as f1, open(HTML_PY, "rb") as f2:
        h1 = hashlib.sha256(f1.read()).hexdigest()
        h2 = hashlib.sha256(f2.read()).hexdigest()
        assert h1 == h2, "HTML 模板在 quant-go 与 quant/dashboard 之间存在同源漂移"

    with open(JS_GO, "rb") as f1, open(JS_PY, "rb") as f2:
        j1 = hashlib.sha256(f1.read()).hexdigest()
        j2 = hashlib.sha256(f2.read()).hexdigest()
        assert j1 == j2, "panel.js 在 quant-go 与 quant/dashboard 之间存在同源漂移"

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

function createDOMContext() {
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

  let currentApiMock = async (url) => null;

  const ctx = {
    document,
    window: { addEventListener: () => {}, innerWidth: 1024 },
    WebSocket: MockWebSocket,
    setInterval: () => {},
    clearInterval: () => {},
    setTimeout: () => {},
    clearTimeout: () => {},
    console: { log: () => {}, error: () => {} },
    getEl,
    getWsMessages: () => wsMessages,
    setApiMock: (fn) => { currentApiMock = fn; },
    getApiMock: () => currentApiMock,
    evalInContext: (code) => vm.runInContext(code, ctx),
  };

  vm.createContext(ctx);
  vm.runInContext(jsCode, ctx);
  vm.runInContext(`
    api = async function(url) {
      return getApiMock()(url);
    };
  `, ctx);
  return ctx;
}

async function runScenario() {
  const ctx = createDOMContext();

  if (scenario === 'null_config') {
    ctx.evalInContext('DATA.config = null; renderParams();');
    console.log(JSON.stringify({
      hash: ctx.getEl('param-hash-line').textContent,
      verSub: ctx.getEl('params-ver-sub').textContent,
      posSub: ctx.getEl('pos-lev-sub').textContent,
      paramsText: ctx.getEl('params-text').innerHTML,
      trigRules: ctx.getEl('spec-trigger-rules').textContent,
      exitRules: ctx.getEl('spec-exit-rules').textContent,
      levRules: ctx.getEl('spec-leverage-rules').textContent,
    }));
    return;
  }

  if (scenario === 'empty_object') {
    ctx.evalInContext('DATA.config = {}; renderParams();');
    console.log(JSON.stringify({
      hash: ctx.getEl('param-hash-line').textContent,
      paramsText: ctx.getEl('params-text').innerHTML,
      verSub: ctx.getEl('params-ver-sub').textContent,
      posSub: ctx.getEl('pos-lev-sub').textContent,
      trigRules: ctx.getEl('spec-trigger-rules').textContent,
    }));
    return;
  }

  if (scenario === 'missing_sweep') {
    ctx.evalInContext(`
      DATA.config = {
        factor_params: { wick_threshold: 0.38, body_threshold: 0.55 },
        risk_params: { fixed_sl: 0.03 }
      };
      renderParams();
    `);
    console.log(JSON.stringify({
      paramsText: ctx.getEl('params-text').innerHTML,
      hash: ctx.getEl('param-hash-line').textContent,
    }));
    return;
  }

  if (scenario === 'invalid_types') {
    ctx.evalInContext(`
      DATA.config = {
        factor_params: { wick_threshold: "0.38", body_threshold: NaN, hold_hours: -3, enable_sweep: "yes" },
        risk_params: { fixed_sl: "3%", trailing_sl: 0 },
        leverage: -2
      };
      renderParams();
    `);
    console.log(JSON.stringify({
      hash: ctx.getEl('param-hash-line').textContent,
      posSub: ctx.getEl('pos-lev-sub').textContent,
      paramsText: ctx.getEl('params-text').innerHTML,
    }));
    return;
  }

  if (scenario === 'zero_address_ws') {
    ctx.setApiMock(async () => ({
      account_address: '0x0000000000000000000000000000000000000000'
    }));
    ctx.evalInContext('_liveWsObj = new WebSocket("wss://test"); _hlWebDataSubscribed = false;');
    await ctx.evalInContext('fetchConfig()');
    console.log(JSON.stringify({
      msgs: ctx.getWsMessages(),
    }));
    return;
  }

  if (scenario === 'valid_address_ws') {
    ctx.setApiMock(async () => ({
      status: 'unknown',
      account_address: '0x1234567890abcdef1234567890abcdef12345678'
    }));
    ctx.evalInContext('_liveWsObj = new WebSocket("wss://test"); _hlWebDataSubscribed = false;');
    await ctx.evalInContext('fetchConfig()');
    console.log(JSON.stringify({
      msgs: ctx.getWsMessages(),
    }));
    return;
  }

  if (scenario === 'cache_invalidation') {
    ctx.setApiMock(async () => ({
      version: 'TEST_VERSION_VALID',
      account_address: '0x1234567890abcdef1234567890abcdef12345678'
    }));
    await ctx.evalInContext('fetchConfig()');
    const v1 = ctx.evalInContext('DATA.config ? DATA.config.version : null');

    // 失败调用
    ctx.setApiMock(async () => ({ error: 'http_500' }));
    await ctx.evalInContext('fetchConfig()');
    const v2 = ctx.evalInContext('DATA.config ? DATA.config.version : null');

    console.log(JSON.stringify({
      versionBefore: v1,
      versionAfter: v2,
      hashAfter: ctx.getEl('param-hash-line').textContent,
    }));
    return;
  }

  if (scenario === 'positions_preservation') {
    ctx.evalInContext(`
      DATA.positions = { "BTC": { symbol: "BTC", size: 1.0, side: "long", entry_price: 60000 } };
      DATA.openPositions = ["BTC"];
      DATA.equity = 785.76;
    `);
    ctx.setApiMock(async () => ({ error: 'upstream_failed' }));
    await ctx.evalInContext('fetchConfig()');

    const pos = ctx.evalInContext('DATA.positions');
    const openPos = ctx.evalInContext('DATA.openPositions');
    const eq = ctx.evalInContext('DATA.equity');

    console.log(JSON.stringify({
      pos,
      openPos,
      equity: eq,
      config: ctx.evalInContext('DATA.config')
    }));
    return;
  }

  if (scenario === 'valid_config_rendering') {
    ctx.evalInContext(`
      DATA.config = {
        version: "BREAKOUT_V20",
        factor: "dual_mode_1h",
        factor_display: "momentum_breakout",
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
      renderParams();
    `);
    console.log(JSON.stringify({
      hash: ctx.getEl('param-hash-line').textContent,
      modeText: ctx.getEl('params-text').innerHTML,
      posSub: ctx.getEl('pos-lev-sub').textContent,
      verSub: ctx.getEl('params-ver-sub').textContent,
      trigRules: ctx.getEl('spec-trigger-rules').textContent,
      exitRules: ctx.getEl('spec-exit-rules').textContent,
    }));
    return;
  }

  throw new Error('Unknown scenario: ' + scenario);
}

runScenario().catch(err => {
  console.error(err);
  process.exit(1);
});
"""


def _run_node_scenario(tmp_path, scenario):
    node_bin = _get_node_runtime()
    if not node_bin:
        pytest.fail("未检测到可用 Node.js 运行器 (node/node.exe)，工单要求对真实 JS 脚本执行回归")

    # 对 quant-go 下的 panel.js 执行
    target_js = JS_GO
    if target_js.startswith("/mnt/d/"):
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


def test_scenario_null_config_displays_unknown(tmp_path):
    """场景 1: 无配置时，所有卡片与签名必须明确显示未知，严禁伪造默认参数与有效哈希。"""
    res = _run_node_scenario(tmp_path, "null_config")
    assert res["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert res["verSub"] == "运行配置未知 (无可信源)"
    assert res["posSub"] == "-- leverage"
    assert "信号模式未知 (无可信运行配置 · 待同步)" in res["paramsText"]
    assert "出场与风控参数未知 (无可信运行配置)" in res["paramsText"]
    assert "突破触发规则未知 (无可信配置)" in res["trigRules"]
    assert "出场止盈止损规则未知 (无可信配置)" in res["exitRules"]
    assert "杠杆与分配规则未知 (无可信配置)" in res["levRules"]


def test_scenario_empty_object_does_not_invent_sweep(tmp_path):
    """场景 2: 空对象 {} 时，不能将 missing 的 enable_sweep 当作开启，不能拼装有效哈希。"""
    res = _run_node_scenario(tmp_path, "empty_object")
    assert res["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert "信号模式未知" in res["paramsText"]
    assert "MODE A" not in res["paramsText"]
    assert res["posSub"] == "-- leverage"
    assert "未知" in res["trigRules"]


def test_scenario_missing_sweep_not_treated_as_mode_a(tmp_path):
    """场景 3: 缺少 enable_sweep 字段时，缺失不得被 !== false 当作开启 Mode A。"""
    res = _run_node_scenario(tmp_path, "missing_sweep")
    assert "MODE A" not in res["paramsText"]
    assert "信号模式未知" in res["paramsText"]
    assert res["hash"] == "PARAM_HASH 未知 (无有效运行参数)"


def test_scenario_invalid_types_rejected(tmp_path):
    """场景 4: 字符串、NaN、负数或非法类型不得被默认数值掩盖，不产生有效签名。"""
    res = _run_node_scenario(tmp_path, "invalid_types")
    assert res["hash"] == "PARAM_HASH 未知 (无有效运行参数)"
    assert res["posSub"] == "-- leverage"
    assert "信号模式未知" in res["paramsText"]


def test_scenario_zero_address_no_subscription(tmp_path):
    """场景 5: 全零地址不得冒充可订阅账户，严禁触发 WebSocket webData2 订阅。"""
    res = _run_node_scenario(tmp_path, "zero_address_ws")
    msgs = res["msgs"]
    subscribed = [m for m in msgs if m.get("subscription", {}).get("type") == "webData2"]
    assert len(subscribed) == 0, f"零地址不应触发订阅: {subscribed}"


def test_scenario_valid_address_independent_subscription(tmp_path):
    """场景 6: 账户地址与策略参数可用性独立：配置中真实地址在参数未知时仍可订阅。"""
    res = _run_node_scenario(tmp_path, "valid_address_ws")
    msgs = res["msgs"]
    subscribed = [m for m in msgs if m.get("subscription", {}).get("type") == "webData2"]
    assert len(subscribed) == 1
    assert subscribed[0]["subscription"]["user"] == "0x1234567890abcdef1234567890abcdef12345678"


def test_scenario_cache_invalidation_on_failure(tmp_path):
    """场景 7: 先喂合法测试响应再请求失败，旧缓存必须即时失效，严禁继续显示上次配置为有效。"""
    res = _run_node_scenario(tmp_path, "cache_invalidation")
    assert res["versionBefore"] == "TEST_VERSION_VALID"
    assert res["versionAfter"] is None
    assert res["hashAfter"] == "PARAM_HASH 未知 (无有效运行参数)"


def test_scenario_positions_data_preservation(tmp_path):
    """场景 8: 未知配置与请求失败不得使其他只读区域崩溃，严禁误清持仓或资金数据。"""
    res = _run_node_scenario(tmp_path, "positions_preservation")
    assert res["equity"] == 785.76
    assert "BTC" in res["pos"]
    assert res["openPos"] == ["BTC"]
    assert res["config"] is None


def test_scenario_valid_config_rendering(tmp_path):
    """场景 9: 当提供真实合法配置时，各卡片与 PARAM_HASH 能如实准确呈现生产真相。"""
    res = _run_node_scenario(tmp_path, "valid_config_rendering")
    assert res["hash"] == "FROZEN PARAMS · PARAM_HASH mb1h_h3_w38_b55_sl3_ts15_2x_rb1"
    assert "纯 MODE B clean breakout (body&ge;55%, wick&ge;38%) · Mode A 插针已退役" in res["modeText"]
    assert res["posSub"] == "2x leverage"
    assert "BREAKOUT_V20 · momentum_breakout" in res["verSub"]
    assert "顺势放量真突破 (实体 Body≥55% · 停用插针扫荡)" in res["trigRules"]
    assert "持仓 3H · 动态SL 前2根极值±0.3% · 硬止损 3% · 止盈 8%" in res["exitRules"]
