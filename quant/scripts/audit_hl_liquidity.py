"""
XNLH Hyperliquid 流动性与订单簿深度审计工具 (T-03, 纯只读)
==========================================================
割接 HL L1 前的候选标的体检: 直连 Hyperliquid 公共 Info API (无私钥),
对 universe.db 标的池 (或 --symbols 指定标的) 逐一抓取 L2 盘口, 按三道
硬门禁判定流动性是否合格, 并将 PASS 白名单 + 精度信息落盘 JSON。

三道硬门禁 (阈值可用命令行覆盖):
  1. Spread: 买一卖一价差 <= 20 bps (client.spread_pct 单位为 %, 1% = 100bps)
  2. Depth : 前 5 档买单/卖单累计名义价值 (sum(px*sz)) 均 >= $2,000 USD
  3. Slip  : 模拟 $1,000 USD 市价买单逐档吃卖单, 有效滑点
             (成交均价 - best_ask) / best_ask <= 0.15%

安全铁律:
  - 只读工具: universe.db 以 sqlite URI 'file:...?mode=ro' 打开, 严禁任何写操作
  - 唯一落盘文件: quant/data/hl_liquid_whitelist.json (--output 可改)
  - 复用 quant/hl/client.HyperliquidClient.get_l2_book 与
    quant/hl/symbols.get_symbol_resolver, 严禁手搓 HTTP
  - 单标的抓取失败不中断整体扫描, 记为 ERROR 继续

用法:
    python quant/scripts/audit_hl_liquidity.py                    # 全池 (TRADING)
    python quant/scripts/audit_hl_liquidity.py --symbols BTC,ETH  # 指定标的
    python quant/scripts/audit_hl_liquidity.py --symbols AAPL --max-spread-bps 30

退出码: 池内全部 PASS → 0; 存在 FAIL/ERROR → 1 (SKIP 不阻塞退出但会告警)
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

from quant.hl.client import HyperliquidClient, HyperliquidAPIError
from quant.hl.symbols import get_symbol_resolver

# ---- 默认门禁阈值 (割接前可调, 亦可经命令行覆盖) ----
DEFAULT_MAX_SPREAD_BPS = 20.0     # 买一卖一价差上限 (bps)
DEFAULT_MIN_DEPTH_USD = 2000.0    # 前 N 档买/卖累计名义价值下限 (USD)
DEFAULT_TAKER_USD = 1000.0        # 滑点模拟市价买单规模 (USD)
DEFAULT_MAX_SLIPPAGE_PCT = 0.15   # 有效滑点上限 (%)
DEFAULT_DEPTH_LEVELS = 5          # 深度统计档位数

UNIVERSE_DB = os.path.join(_QUANT_DIR, 'universe', 'universe.db')
WHITELIST_OUT = os.path.join(_QUANT_DIR, 'data', 'hl_liquid_whitelist.json')
REQUEST_GAP_S = 0.15              # 标的间请求间隔, 防止触发 HL 限频

ST_PASS, ST_FAIL, ST_SKIP, ST_ERROR = 'PASS', 'FAIL', 'SKIP', 'ERROR'


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def load_pool_symbols(db_path: str) -> list:
    """只读 universe.db symbols 表, 取 status='TRADING' 的内部标的代码"""
    if not os.path.exists(db_path):
        raise FileNotFoundError(f'universe.db 不存在: {db_path}')
    conn = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
    try:
        rows = conn.execute(
            "SELECT symbol FROM symbols WHERE status='TRADING' ORDER BY symbol"
        ).fetchall()
    finally:
        conn.close()
    return [r[0] for r in rows]


def top_notional(levels: list, n: int) -> float:
    """前 n 档累计名义价值 (USD) = sum(px*sz); levels 为 [(px,sz),...]"""
    return sum(px * sz for px, sz in levels[:n])


def estimate_slippage_pct(asks: list, best_ask: float, taker_usd: float):
    """模拟 $taker_usd 市价买单从卖一逐档向上吃单, 返回有效滑点 (%)。

    有效滑点 = (成交均价 VWAP - best_ask) / best_ask * 100。
    卖单深度不足以吃满时返回 None (判定为 FAIL)。
    """
    if not asks or not best_ask or best_ask <= 0:
        return None
    remaining, cost, qty = taker_usd, 0.0, 0.0
    for px, sz in asks:
        if px <= 0 or sz <= 0:
            continue
        take_sz = min(sz, remaining / px)
        cost += take_sz * px
        qty += take_sz
        remaining -= take_sz * px
        if remaining <= 1e-9:
            break
    if remaining > 1e-9 or qty <= 0:
        return None  # 深度吃穿仍不足 taker_usd
    vwap = cost / qty
    return (vwap - best_ask) / best_ask * 100.0


def audit_symbol(client: HyperliquidClient, resolver, symbol: str,
                 args) -> dict:
    """单标的审计: 返回含指标与判定的结果 dict (不抛异常)"""
    result = {'symbol': symbol, 'status': ST_SKIP, 'hl_coin': None,
              'mid_px': None, 'spread_bps': None, 'bid_depth_usd': None,
              'ask_depth_usd': None, 'slippage_pct': None, 'reason': ''}
    try:
        if not resolver.has_symbol(symbol):
            result['reason'] = 'SymbolResolver 未收录 (hl_meta.json 缺失该标的)'
            return result

        coin = resolver.to_api_name(symbol)
        result['hl_coin'] = coin
        depth = max(args.depth_levels, DEFAULT_DEPTH_LEVELS) + 5
        book = client.get_l2_book(coin, depth_levels=depth)

        best_bid, best_ask = book.get('best_bid'), book.get('best_ask')
        spread_pct = book.get('spread_pct')
        if not best_bid or not best_ask or spread_pct is None:
            result.update(status=ST_ERROR, reason='盘口为空或 spread 不可算')
            return result

        result['mid_px'] = (best_bid + best_ask) / 2.0
        spread_bps = spread_pct * 100.0            # client 返回单位是 % → bps
        bid_usd = top_notional(book.get('bids') or [], args.depth_levels)
        ask_usd = top_notional(book.get('asks') or [], args.depth_levels)
        slip = estimate_slippage_pct(book.get('asks') or [], best_ask,
                                     args.taker_usd)
        result.update(spread_bps=spread_bps, bid_depth_usd=bid_usd,
                      ask_depth_usd=ask_usd, slippage_pct=slip)

        fails = []
        if spread_bps > args.max_spread_bps:
            fails.append(f'spread {spread_bps:.1f}bps > {args.max_spread_bps:g}bps')
        if bid_usd < args.min_depth_usd:
            fails.append(f'bid深度 ${bid_usd:,.0f} < ${args.min_depth_usd:,.0f}')
        if ask_usd < args.min_depth_usd:
            fails.append(f'ask深度 ${ask_usd:,.0f} < ${args.min_depth_usd:,.0f}')
        if slip is None:
            fails.append(f'卖单深度吃不满 ${args.taker_usd:,.0f}')
        elif slip > args.max_slippage_pct:
            fails.append(f'滑点 {slip:.4f}% > {args.max_slippage_pct:g}%')

        result['status'] = ST_PASS if not fails else ST_FAIL
        result['reason'] = '; '.join(fails)
        return result
    except HyperliquidAPIError as e:
        result.update(status=ST_ERROR, reason=f'HL API: {e}')
        return result
    except Exception as e:
        result.update(status=ST_ERROR, reason=f'{type(e).__name__}: {e}')
        return result


def _fmt(v, spec, dash='--'):
    return format(v, spec) if isinstance(v, (int, float)) else dash


def print_table(results: list, args) -> None:
    """纯文本对齐对比表格"""
    hdr = (f"{'标的':<12}{'HL Coin':<14}{'现价':>12}{'价差bps':>10}"
           f"{'买深$':>12}{'卖深$':>12}{'滑点%':>10}  {'判定':<6}备注")
    line = '-' * 118
    print(line)
    print(hdr)
    print(line)
    for r in results:
        print(f"{r['symbol']:<12}"
              f"{(r['hl_coin'] or '--'):<14}"
              f"{_fmt(r['mid_px'], '>12,.4f')}"
              f"{_fmt(r['spread_bps'], '>10.2f')}"
              f"{_fmt(r['bid_depth_usd'], '>12,.0f')}"
              f"{_fmt(r['ask_depth_usd'], '>12,.0f')}"
              f"{_fmt(r['slippage_pct'], '>10.4f')}"
              f"  {r['status']:<6}{r['reason']}")
    print(line)
    n = {s: sum(1 for r in results if r['status'] == s)
         for s in (ST_PASS, ST_FAIL, ST_SKIP, ST_ERROR)}
    print(f"门禁: spread<={args.max_spread_bps:g}bps | "
          f"前{args.depth_levels}档买卖深度>=${args.min_depth_usd:,.0f} | "
          f"${args.taker_usd:,.0f}市价买单滑点<={args.max_slippage_pct:g}%")
    print(f"合计 {len(results)} 只: PASS {n[ST_PASS]} / FAIL {n[ST_FAIL]} / "
          f"SKIP {n[ST_SKIP]} / ERROR {n[ST_ERROR]}")


def write_whitelist(results: list, resolver, args, out_path: str) -> int:
    """PASS 标的 + SymbolResolver 精度信息 → JSON 白名单 (唯一允许的写文件)"""
    passed = [r for r in results if r['status'] == ST_PASS]
    payload = {
        'generated_utc': _now_utc(),
        'source': 'quant/scripts/audit_hl_liquidity.py (T-03)',
        'gates': {
            'max_spread_bps': args.max_spread_bps,
            'min_depth_usd': args.min_depth_usd,
            'depth_levels': args.depth_levels,
            'taker_usd': args.taker_usd,
            'max_slippage_pct': args.max_slippage_pct,
        },
        'total_audited': len(results),
        'pass_count': len(passed),
        'symbols': {r['symbol']: {
            'hl_coin': r['hl_coin'],
            'metrics': {
                'mid_px': r['mid_px'],
                'spread_bps': round(r['spread_bps'], 4),
                'bid_depth_usd': round(r['bid_depth_usd'], 2),
                'ask_depth_usd': round(r['ask_depth_usd'], 2),
                'slippage_pct': (round(r['slippage_pct'], 6)
                                 if r['slippage_pct'] is not None else None),
            },
            'precision': resolver.get_info(r['symbol']),
        } for r in passed},
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write('\n')
    return len(passed)


def main() -> int:
    parser = argparse.ArgumentParser(
        description='Hyperliquid 流动性与订单簿深度审计 (只读, 无私钥)')
    parser.add_argument('--symbols', type=str, default=None,
                        help='逗号分隔的内部标的代码 (如 ARM,MRVL,SAMSUNG); '
                             '缺省则读取 universe.db 全池 TRADING 标的')
    parser.add_argument('--db', type=str, default=UNIVERSE_DB,
                        help=f'universe.db 路径 (默认 {UNIVERSE_DB})')
    parser.add_argument('--max-spread-bps', type=float,
                        default=DEFAULT_MAX_SPREAD_BPS, help='价差上限 (bps)')
    parser.add_argument('--min-depth-usd', type=float,
                        default=DEFAULT_MIN_DEPTH_USD,
                        help='前N档买/卖累计名义价值下限 (USD)')
    parser.add_argument('--taker-usd', type=float, default=DEFAULT_TAKER_USD,
                        help='滑点模拟市价买单规模 (USD)')
    parser.add_argument('--max-slippage-pct', type=float,
                        default=DEFAULT_MAX_SLIPPAGE_PCT,
                        help='有效滑点上限 (%%)')
    parser.add_argument('--depth-levels', type=int,
                        default=DEFAULT_DEPTH_LEVELS, help='深度统计档位数')
    parser.add_argument('--timeout', type=float, default=10.0,
                        help='单次 HTTP 请求超时 (秒)')
    parser.add_argument('--retries', type=int, default=3,
                        help='网络错误/5xx 最大重试次数')
    parser.add_argument('--output', type=str, default=WHITELIST_OUT,
                        help=f'PASS 白名单 JSON 输出路径 (默认 {WHITELIST_OUT})')
    args = parser.parse_args()

    print('=' * 118)
    print('  XNLH Hyperliquid 流动性与订单簿深度审计 (T-03 只读工具)')
    print(f'  时间(UTC): {_now_utc()}')
    print('=' * 118)

    # 1. 确定审计标的池
    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(',')
                   if s.strip()]
        print(f'  标的来源: --symbols ({len(symbols)} 只)')
    else:
        try:
            symbols = load_pool_symbols(args.db)
        except Exception as e:
            print(f'  FATAL: 读取 universe.db 失败: {e}')
            return 1
        print(f'  标的来源: universe.db symbols 表 status=TRADING '
              f'({len(symbols)} 只, {args.db})')
    if not symbols:
        print('  FATAL: 审计标的池为空')
        return 1

    # 2. 复用现有 HL 客户端与标的解析器
    resolver = get_symbol_resolver()
    if not resolver.has_symbol('BTC'):
        print('  [WARN] hl_meta.json 元数据快照缺失/为空, 多数标的将被 SKIP; '
              '可先运行 python -m quant.hl.client 刷新快照')
    client = HyperliquidClient(timeout_s=args.timeout,
                               max_retries=args.retries)
    print(f'  API: {client.base_url} | timeout={args.timeout}s '
          f'retries={args.retries}\n')

    # 3. 逐标的审计 (单个失败不中断)
    results = []
    for i, sym in enumerate(symbols, 1):
        r = audit_symbol(client, resolver, sym, args)
        results.append(r)
        print(f'  [{i:>3}/{len(symbols)}] {sym:<12} -> {r["status"]}'
              + (f'  ({r["reason"]})' if r['reason'] and r['status'] != ST_PASS
                 else ''))
        if i < len(symbols):
            time.sleep(REQUEST_GAP_S)

    # 4. 表格 + 白名单落盘
    print()
    print_table(results, args)
    n_pass = write_whitelist(results, resolver, args, args.output)
    print(f'PASS 白名单 ({n_pass} 只) 已写入: {args.output}')

    # 5. 退出码
    bad = [r for r in results if r['status'] in (ST_FAIL, ST_ERROR)]
    skipped = [r for r in results if r['status'] == ST_SKIP]
    if skipped:
        print(f'\n[WARN] {len(skipped)} 只标的被 SKIP (Resolver 未收录): '
              f'{", ".join(r["symbol"] for r in skipped[:20])}'
              + (' ...' if len(skipped) > 20 else ''))
    if bad:
        print(f'\n[WARN] {len(bad)} 只标的不合格 (FAIL/ERROR), 割接前需复核:')
        for r in bad[:30]:
            print(f'  - {r["symbol"]}: {r["reason"]}')
        if len(bad) > 30:
            print(f'  ... 及其余 {len(bad) - 30} 只')
        return 1
    print('\n[OK] 池内全部标的流动性门禁 PASS')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print('\nFATAL: 用户中断')
        sys.exit(130)
    except Exception as e:
        print(f'FATAL: 未预期异常 {type(e).__name__}: {e}')
        sys.exit(1)
