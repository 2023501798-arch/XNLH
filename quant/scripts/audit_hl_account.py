"""
XNLH Hyperliquid 链上账户资产与持仓只读诊断工具 (纯只读审计)
==============================================================
一条命令秒级查看 Master 钱包在链上的真实净值、保证金占用、持仓盈亏,
以及当前挂单 (含 Plan C Trigger 保本止损单)。

安全铁律:
  1. 纯只读 — 仅调用 Info API (clearinghouseState / frontendOpenOrders /
     metaAndAssetCtxs / extraAgents), 不发任何订单、不改任何状态、不落盘。
  2. 查询只需要 Master 钱包地址 (公开信息), 不需要任何私钥。
     HL_AGENT_PRIVATE_KEY 若存在, 仅用于本地派生 Agent 地址做授权核对展示,
     缺失时审计照常工作, 且私钥明文绝不出现在任何输出/日志中。
  3. 复用 quant/hl/client.HyperliquidClient (超时/重试/SSRF 防护) 与官方
     hyperliquid-python-sdk Info 对象 (照 broker.fetch_open_orders 同款做法),
     严禁手搓原始 HTTP。
  4. Master 地址终端展示一律脱敏 (0x1234...abcd)。

标记价口径 (如实标注来源):
  首选 metaAndAssetCtxs 的 markPx (按持仓 coin 所属 dex 拉取);
  拉取失败或该 coin 未命中时, 用 entry_px + unrealized_pnl / szi 反推
  (HL 定义 uPnL = (mark - entry) * szi, szi 带符号, 公式对多空均成立),
  每行标注 mark_src 字段说明取自何处, 绝不凭空捏造。

用法:
    python quant/scripts/audit_hl_account.py                     # 主网, 地址取 HL_MASTER_ADDRESS
    python quant/scripts/audit_hl_account.py --master 0x...      # 显式指定 Master
    python quant/scripts/audit_hl_account.py --testnet           # 测试网
    python quant/scripts/audit_hl_account.py --json              # 结构化 JSON 输出

退出码: 审计完成 (含无持仓/无挂单) → 0; Master 缺失/网络异常 → 1
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

# .env 加载 (与 run_real.py 同款约定; dotenv 缺失时静默降级为纯环境变量)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(_PROJECT_DIR, '.env'))
except ImportError:
    pass

from quant.hl.client import (HyperliquidClient, HyperliquidAPIError,
                             HyperliquidConfigError)
from quant.hl.symbols import get_symbol_resolver

try:
    from hyperliquid.utils.constants import MAINNET_API_URL, TESTNET_API_URL
except ImportError:  # SDK 缺席时的兜底常量 (与官方 SDK 一致)
    MAINNET_API_URL = 'https://api.hyperliquid.xyz'
    TESTNET_API_URL = 'https://api.hyperliquid-testnet.xyz'

from hyperliquid.info import Info

# 主网 Perp DEX 列表 (主网实测 10 个; 与 broker.py _DEFAULT_PERP_DEXS 同口径)
MAINNET_ORDER_DEXS = ['', 'xyz', 'flx', 'vntl', 'hyna', 'km',
                      'abcd', 'cash', 'para', 'mkts', 'io']
TESTNET_ORDER_DEXS = ['']


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def mask_address(addr: str) -> str:
    """Master/Agent 地址脱敏: 0x1234...abcd"""
    if not addr or len(addr) < 12:
        return addr or ''
    return f'{addr[:6]}...{addr[-4:]}'


def _f(value, default=None):
    """HL 数值字段一律为字符串, 容忍 None/空串"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalize_coin(coin: str, resolver) -> str:
    """API coin 名归一成规范内部符号 (xyz:AAPL -> AAPL, XYZ-AAPL -> AAPL)"""
    clean = coin.split(':')[-1] if ':' in coin else coin
    try:
        return resolver.from_hl_symbol(clean)
    except Exception:
        return clean.upper()


def derive_agent_address() -> str:
    """若环境注入了 HL_AGENT_PRIVATE_KEY, 仅本地派生 Agent 地址用于展示。

    只读审计不要求私钥: 缺失/派生失败一律返回 ''。私钥明文绝不外泄 —
    本函数不打印、不返回、不记录任何私钥内容。
    """
    raw = os.getenv('HL_AGENT_PRIVATE_KEY', '').strip()
    if not raw:
        return ''
    try:
        from eth_account import Account
        if not raw.startswith('0x'):
            raw = f'0x{raw}'
        return Account.from_key(raw).address
    except Exception:
        return ''


# ---------------------------------------------------------------------------
# 数据抓取
# ---------------------------------------------------------------------------

def fetch_mark_prices(client: HyperliquidClient, positions: list) -> dict:
    """按持仓 coin 所属 dex 拉取 metaAndAssetCtxs.markPx。

    返回 {coin(原始 API 名): mark_px}; 任何失败均返回已取到的部分 (可空),
    由调用方走 entry+uPnL/szi 反推兜底, 不中断审计主流程。
    """
    dexes = set()
    for p in positions:
        coin = p.get('coin') or ''
        dexes.add(coin.split(':')[0] if ':' in coin else None)
    marks = {}
    for dex in sorted(dexes, key=lambda d: d or ''):
        try:
            universe, ctxs = client.get_meta_and_asset_ctxs(dex=dex)
        except HyperliquidAPIError:
            continue
        for u, c in zip(universe, ctxs):
            name = u.get('name', '')
            px = _f(c.get('markPx'))
            if name and px:
                marks[name] = px
                tail = name.split(':')[-1] if ':' in name else name
                marks.setdefault(tail, px)
    return marks


def build_position_rows(state: dict, mark_prices: dict, resolver) -> list:
    """clearinghouseState.positions → 审计行 (含标记价与来源标注)"""
    rows = []
    for p in state.get('positions', []):
        coin = p.get('coin') or ''
        szi = p.get('szi') or 0.0
        entry = p.get('entry_px')
        upnl = p.get('unrealized_pnl') or 0.0
        mark = mark_prices.get(coin)
        if mark is None and ':' in coin:
            mark = mark_prices.get(coin.split(':')[-1])
        if mark is not None:
            mark_src = 'metaAndAssetCtxs.markPx'
        elif entry and szi:
            # HL 定义 uPnL = (mark - entry) * szi (szi 带符号) → 反推 mark
            mark = entry + upnl / szi
            mark_src = 'derived(entryPx+uPnL/szi)'
        else:
            mark_src = 'unavailable'
        entry_ntl = abs(entry * szi) if entry else 0.0
        rows.append({
            'symbol': normalize_coin(coin, resolver),
            'coin_api': coin,
            'dex': p.get('dex') or 'main',
            'side': 'LONG' if szi > 0 else ('SHORT' if szi < 0 else 'FLAT'),
            'size': abs(szi),
            'entry_px': entry,
            'mark_px': round(mark, 6) if mark is not None else None,
            'mark_src': mark_src,
            'position_value': p.get('position_value'),
            'unrealized_pnl': upnl,
            'pnl_ratio_pct': (upnl / entry_ntl * 100.0) if entry_ntl else None,
            'liquidation_px': p.get('liquidation_px'),
        })
    return rows


def fetch_open_orders(base_url: str, master: str,
                      dex_list: list) -> tuple:
    """官方 SDK Info.frontend_open_orders 跨 dex 聚合 (broker.py 同款做法)。

    frontend_open_orders 携带 orderType/isTrigger/triggerPx 等前端属性,
    可覆盖 Plan C 的 Trigger 保本止损单。返回 (orders, errors)。
    """
    info = Info(base_url, skip_ws=True)
    orders, errors = [], []
    for dex in dex_list:
        try:
            raw = info.frontend_open_orders(master, dex=dex)
        except Exception as e:
            errors.append(f"dex='{dex or 'main'}': {type(e).__name__}: {e}")
            continue
        if not isinstance(raw, list):
            continue
        for o in raw:
            orders.append({**o, '_dex': dex or 'main'})
    return orders, errors


def build_order_rows(orders: list, resolver) -> list:
    rows = []
    for o in orders:
        coin = o.get('coin') or ''
        is_trigger = bool(o.get('isTrigger', False))
        order_type = str(o.get('orderType') or '')
        trigger_px = _f(o.get('triggerPx'))
        if is_trigger or trigger_px is not None:
            otype = order_type or 'Trigger'
        else:
            otype = order_type or 'Limit'
        side_raw = str(o.get('side') or '')
        rows.append({
            'oid': str(o.get('oid', '')),
            'symbol': normalize_coin(coin, resolver),
            'coin_api': coin,
            'dex': o.get('_dex', ''),
            'side': {'B': 'BUY', 'A': 'SELL'}.get(side_raw, side_raw),
            'type': otype,
            'is_trigger': is_trigger,
            'px': _f(o.get('limitPx', o.get('px'))),
            'sz': _f(o.get('origSz', o.get('sz'))),
            'trigger_px': trigger_px,
            'reduce_only': bool(o.get('reduceOnly', False)),
            'timestamp_utc': (
                datetime.fromtimestamp(int(o['timestamp']) / 1000.0,
                                       tz=timezone.utc).strftime(
                    '%Y-%m-%dT%H:%M:%SZ') if o.get('timestamp') else None),
        })
    return rows


# ---------------------------------------------------------------------------
# ASCII 表格渲染
# ---------------------------------------------------------------------------

def render_table(headers: list, rows: list) -> str:
    """极简等宽 ASCII 表格 (单元格先转 str)"""
    str_rows = [[('' if c is None else str(c)) for c in r] for r in rows]
    widths = [len(h) for h in headers]
    for r in str_rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], len(c))
    line = '+'.join('-' * (w + 2) for w in widths)
    line = f'+{line}+'
    out = [line,
           '| ' + ' | '.join(h.ljust(w) for h, w in zip(headers, widths)) + ' |',
           line]
    for r in str_rows:
        out.append('| ' + ' | '.join(c.ljust(w) for c, w in zip(r, widths)) + ' |')
    out.append(line)
    return '\n'.join(out)


def fmt_px(v):
    return f'{v:g}' if isinstance(v, float) else (v if v is not None else '-')


def fmt_pnl(v):
    return f'{v:+,.2f}' if isinstance(v, (int, float)) else '-'


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def run_audit(master: str, testnet: bool) -> dict:
    base_url = TESTNET_API_URL if testnet else MAINNET_API_URL
    client = HyperliquidClient(base_url=base_url)
    resolver = get_symbol_resolver()

    dex_list = TESTNET_ORDER_DEXS if testnet else MAINNET_ORDER_DEXS
    raw_orders, order_errors = fetch_open_orders(base_url, master, dex_list)
    ord_rows = build_order_rows(raw_orders, resolver)

    # 持仓必须跨 dex 聚合 — 主 DEX 不含 xyz 的持仓。
    state = client.get_clearinghouse_state(master)      # 主 DEX (账户概况基准)
    positions = list(state.get('positions', []))
    per_dex = []
    for dex in dex_list:
        if not dex:
            continue                                    # 主 DEX 已查, 跳过
        try:
            st = client.get_clearinghouse_state(master, dex=dex)
        except Exception as e:
            order_errors.append(f"positions dex='{dex}': {type(e).__name__}: {e}")
            continue
        if st.get('positions'):
            per_dex.append({'dex': dex,
                            'account_value': st.get('account_value'),
                            'total_ntl_pos': st.get('total_ntl_pos'),
                            'n_positions': len(st['positions'])})
        positions.extend(st.get('positions', []))

    mark_prices = fetch_mark_prices(client, positions) if positions else {}
    pos_rows = build_position_rows({'positions': positions}, mark_prices, resolver)

    # Agent 授权核对 (可选): 私钥仅用于本地派生地址, 缺失照常工作
    agent_addr = derive_agent_address()
    agent_info = {'agent_address_present': bool(agent_addr)}
    if agent_addr:
        agent_info['agent_address_masked'] = mask_address(agent_addr)
        try:
            approval = client.check_agent_approval(master, agent_addr)
            agent_info['approved'] = approval.get('approved')
            agent_info['extra_agents_count'] = len(approval.get('agents') or [])
        except HyperliquidAPIError as e:
            agent_info['approved'] = None
            agent_info['error'] = str(e)

    spot_usdc = 0.0
    try:
        spot_state = client.get_spot_clearinghouse_state(master)
        for b in spot_state.get('balances', []) or []:
            if b.get('coin') == 'USDC':
                spot_usdc = float(b.get('total', 0.0))
    except Exception:
        pass

    total_upnl = sum(p['unrealized_pnl'] or 0.0 for p in pos_rows)
    return {
        'generated_utc': _now_utc(),
        'mode': 'Testnet' if testnet else 'Mainnet',
        'base_url': base_url,
        'master_address': master,
        'master_address_masked': mask_address(master),
        'account': {
            'account_value': state.get('account_value'),
            'spot_usdc': spot_usdc,
            'withdrawable': state.get('withdrawable'),
            'total_margin_used': state.get('total_margin_used'),
            'total_ntl_pos': state.get('total_ntl_pos'),
            'total_unrealized_pnl': round(total_upnl, 6),
        },
        'positions': pos_rows,
        'per_dex': per_dex,
        'open_orders': ord_rows,
        'open_order_errors': order_errors,
        'agent': agent_info,
    }


def print_report(audit: dict) -> None:
    acct = audit['account']
    print('=' * 78)
    print(f'  XNLH Hyperliquid 链上账户只读审计  [{audit["mode"]}]  '
          f'{audit["generated_utc"]}')
    print(f'  Master: {audit["master_address_masked"]}   '
          f'Endpoint: {audit["base_url"]}/info')
    agent = audit.get('agent', {})
    if agent.get('agent_address_present'):
        appr = agent.get('approved')
        appr_txt = ('APPROVED' if appr else
                    ('NOT APPROVED' if appr is False else f'UNKNOWN ({agent.get("error", "")[:60]})'))
        print(f'  Agent : {agent.get("agent_address_masked", "")}  '
              f'链上授权: {appr_txt}')
    else:
        print('  Agent : 未注入 HL_AGENT_PRIVATE_KEY (只读审计无需私钥, 跳过授权核对)')
    print('=' * 78)

    print('\n[1] 账户概况')
    print(render_table(
        ['Perps Value (USD)', 'Spot USDC (USD)', 'Withdrawable (USD)',
         'Margin Used (USD)', 'Total Ntl Pos (USD)', 'Total uPnL (USD)'],
        [[f'{acct["account_value"]:,.2f}', f'{acct.get("spot_usdc", 0.0):,.2f}',
          f'{acct["withdrawable"]:,.2f}',
          f'{acct["total_margin_used"]:,.2f}', f'{acct["total_ntl_pos"]:,.2f}',
          fmt_pnl(acct['total_unrealized_pnl'])]]))

    print('\n[2] 持仓列表')
    if audit['positions']:
        print(render_table(
            ['Symbol', 'Dex', 'Side', 'Size', 'Entry Px', 'Mark Px', 'Mark Src',
             'uPnL (USD)', 'PnL %'],
            [[p['symbol'], p.get('dex', 'main'), p['side'], f'{p["size"]:g}',
              fmt_px(p['entry_px']),
              fmt_px(p['mark_px']), p['mark_src'], fmt_pnl(p['unrealized_pnl']),
              (f'{p["pnl_ratio_pct"]:+.2f}%'
               if p['pnl_ratio_pct'] is not None else '-')]
             for p in audit['positions']]))
    else:
        print('  No active positions')

    # 分 DEX 账户价值。主 DEX 与 xyz 是**独立保证金账户** —
    # 主 DEX 显示 0.00 不代表账户没钱: 统一账户下真实权益 = Spot USDC 的 total。
    if audit.get('per_dex'):
        print('\n  [非主 DEX 账户] (独立保证金账户, 与主 DEX 分开计)')
        for d in audit['per_dex']:
            print(f"    {d['dex']:<8} accountValue {d['account_value']:>12,.4f}"
                  f"  总名义 {d['total_ntl_pos']:>12,.4f}"
                  f"  持仓 {d['n_positions']} 个")

    print('\n[3] 挂单 / 条件单列表 (含 Trigger 保本止损单)')
    if audit['open_orders']:
        print(render_table(
            ['OID', 'Symbol', 'Dex', 'Side', 'Type', 'Px', 'Sz',
             'Trigger Px', 'ReduceOnly', 'Created (UTC)'],
            [[o['oid'], o['symbol'], o['dex'], o['side'], o['type'],
              fmt_px(o['px']), (f'{o["sz"]:g}' if o['sz'] is not None else '-'),
              fmt_px(o['trigger_px']),
              'Y' if o['reduce_only'] else 'N', o['timestamp_utc'] or '-']
             for o in audit['open_orders']]))
    else:
        print('  No open orders')
    for err in audit.get('open_order_errors', []):
        print(f'  [WARN] 跨 DEX 查询部分失败 (挂单/持仓) — {err}')
    print()


def main() -> int:
    ap = argparse.ArgumentParser(
        description='XNLH Hyperliquid 链上账户资产与持仓只读诊断 '
                    '(纯只读, 不下单, 不改状态)')
    ap.add_argument('--master', default='',
                    help='Master 钱包地址 0x...; 缺省读环境变量 HL_MASTER_ADDRESS')
    ap.add_argument('--testnet', action='store_true',
                    help='连接 Hyperliquid 测试网 (默认主网)')
    ap.add_argument('--json', action='store_true', dest='as_json',
                    help='以结构化 JSON 输出 (供自动化解析)')
    args = ap.parse_args()

    master = (args.master or os.getenv('HL_MASTER_ADDRESS', '')
              or os.getenv('HL_ACCOUNT_ADDRESS', '')).strip()
    if not master:
        print('FATAL: 缺少 Master 钱包地址 — 请传 --master 0x... 或设置环境'
              '变量 HL_MASTER_ADDRESS (只读审计无需任何私钥)。')
        return 1
    try:
        HyperliquidClient._require_address(master)
    except HyperliquidConfigError as e:
        print(f'FATAL: {e}')
        return 1

    try:
        audit = run_audit(master, testnet=args.testnet)
    except HyperliquidAPIError as e:
        print(f'FATAL: Hyperliquid 交互失败: {e}')
        print('  提示: 本机经 Clash fake-ip TUN 代理时 api.hyperliquid.xyz 会解析到'
              ' 198.18.x 保留段并被 SSRF 防护拦截; 真实巡检请在阿里云服务器等能'
              '直连 HL 的环境执行。')
        return 1
    except Exception as e:
        print(f'FATAL: 未预期异常 {type(e).__name__}: {e}')
        return 1

    # 全部 dex 的挂单查询都失败 → 定性网络异常退 1 (部分失败仅告警)
    orders_all_failed = (audit['open_order_errors']
                         and not audit['open_orders']
                         and len(audit['open_order_errors'])
                         == len(TESTNET_ORDER_DEXS if args.testnet
                                else MAINNET_ORDER_DEXS))

    if args.as_json:
        print(json.dumps(audit, ensure_ascii=False, indent=2))
    else:
        print_report(audit)

    if orders_all_failed:
        print('FATAL: 挂单查询在全部 DEX 上失败 (见上方 WARN), 审计不完整。')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
