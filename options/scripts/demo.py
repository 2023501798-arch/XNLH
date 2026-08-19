"""
首次期权链数据拉取演示
=====================
从币安期权 API 拉取 BTC 期权链，展示 IV 分析结果。
"""
import sys
import os

# 添加项目根目录到 path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from options.client import BinanceOptionsClient
from options.analysis import summarize_chain, volatility_smile, put_call_skew, iv_term_structure

def main():
    client = BinanceOptionsClient()

    print("=" * 80)
    print("币安欧式期权 — BTC 期权链分析")
    print("=" * 80)

    # 1. 获取标的现价
    spot = client.get_underlying_price('BTCUSDT')
    print(f"\nBTC 现价: ${spot:,.2f}")

    # 2. 获取完整期权链
    print("\n拉取完整期权链 (合约信息 + Greeks + IV)...")
    chain = client.get_full_chain('BTCUSDT')
    print(f"合约总数: {len(chain)}")

    # 3. 摘要
    print("\n" + "-" * 80)
    print("期权链摘要")
    print("-" * 80)
    summary = summarize_chain(chain, spot)
    for k, v in summary.items():
        if k == 'expiries':
            print(f"  到期日: {v}")
        elif isinstance(v, float):
            if k in ('atm_iv', 'skew_25d', 'term_slope'):
                print(f"  {k}: {v:.4f} ({v*100:.2f}%)")
            else:
                print(f"  {k}: {v:,.2f}")
        else:
            print(f"  {k}: {v}")

    # 4. 波动率微笑 (最近到期日)
    nearest_exp = summary.get('nearest_expiry', '')
    if nearest_exp:
        print(f"\n{'=' * 80}")
        print(f"波动率微笑 — 到期日 {nearest_exp}")
        print("=" * 80)
        smile = volatility_smile(chain, expiry=nearest_exp)
        if not smile.empty:
            print(f"\n{'Strike':>10} {'Call IV':>10} {'Put IV':>10} {'Mid IV':>10} {'Skew':>10}")
            print(f"{'-'*10} {'-'*10} {'-'*10} {'-'*10} {'-'*10}")
            for _, row in smile.iterrows():
                skew = row['put_iv'] - row['call_iv'] if pd.notna(row['put_iv']) and pd.notna(row['call_iv']) else float('nan')
                print(f"{row['strike']:>10,.0f} {row['call_iv']:>10.4f} {row['put_iv']:>10.4f} {row['midpoint_iv']:>10.4f} {skew:>10.4f}")

            # 找 ATM 附近的几行
            atm_idx = (smile['strike'] - spot).abs().argmin()
            print(f"\n  ATM (strike={smile.iloc[atm_idx]['strike']:,.0f}):")
            print(f"    Call IV: {smile.iloc[atm_idx]['call_iv']:.4f} ({smile.iloc[atm_idx]['call_iv']*100:.2f}%)")
            print(f"    Put IV:  {smile.iloc[atm_idx]['put_iv']:.4f} ({smile.iloc[atm_idx]['put_iv']*100:.2f}%)")

    # 5. 25-Delta Skew
    print(f"\n{'=' * 80}")
    print("25-Delta Put/Call Skew")
    print("=" * 80)
    skew_data = put_call_skew(chain, nearest_exp, spot, delta_target=0.25)
    if skew_data:
        print(f"  25Δ Put IV:  {skew_data['put_iv']:.4f} ({skew_data['put_iv']*100:.2f}%)  strike={skew_data['put_strike']:,.0f}")
        print(f"  25Δ Call IV: {skew_data['call_iv']:.4f} ({skew_data['call_iv']*100:.2f}%)  strike={skew_data['call_strike']:,.0f}")
        print(f"  Skew (Put - Call): {skew_data['skew']:.4f} ({skew_data['skew']*100:.2f}%)")
        print(f"  解读: {'保护性看跌需求高 (市场偏空)' if skew_data['skew'] > 0.02 else '风险偏好中性或偏多' if skew_data['skew'] < 0.02 else '偏斜不明显'}")

    # 6. IV 期限结构
    print(f"\n{'=' * 80}")
    print("IV 期限结构 (ATM)")
    print("=" * 80)
    term = iv_term_structure(chain, spot, moneyness=1.0)
    if not term.empty:
        print(f"\n{'Expiry':>10} {'DTE':>8} {'Strike':>10} {'ATM IV':>10}")
        print(f"{'-'*10} {'-'*8} {'-'*10} {'-'*10}")
        for _, row in term.iterrows():
            print(f"{row['expiry_date']:>10} {row['dte']:>8.1f} {row['strike']:>10,.0f} {row['atm_iv']:>10.4f} ({row['atm_iv']*100:.2f}%)")

        if len(term) >= 2:
            slope = term.iloc[-1]['atm_iv'] - term.iloc[0]['atm_iv']
            print(f"\n  近月→远月 IV 斜率: {slope:+.4f} ({slope*100:+.2f}%)")
            print(f"  解读: {'远月 IV > 近月 (升水, 市场不确定性高)' if slope > 0.01 else '近月 IV > 远月 (贴水, 近期事件风险大)' if slope < -0.01 else '期限结构平坦'}")

    # 7. 样本合约详情
    print(f"\n{'=' * 80}")
    print("样本合约 (ATM Call, 最近到期日)")
    print("=" * 80)
    if not chain.empty and nearest_exp:
        atm_calls = chain[(chain['expiry_date'] == nearest_exp) & (chain['side'] == 'CALL')]
        if not atm_calls.empty:
            atm = atm_calls.iloc[(atm_calls['strike'] - spot).abs().argmin()]
            print(f"  合约符号: {atm['symbol']}")
            print(f"  行权价: ${atm['strike']:,.0f}")
            print(f"  到期日: {atm['expiry_date']} (DTE={atm['dte']:.1f}天)")
            print(f"  标记价格: ${atm['mark_price']:,.2f} USDT")
            print(f"  IV: {atm['mark_iv']:.4f} ({atm['mark_iv']*100:.2f}%)")
            print(f"  Delta: {atm['delta']:.6f}")
            print(f"  Gamma: {atm['gamma']:.8f}")
            print(f"  Theta: {atm['theta']:.4f} USDT/天")
            print(f"  Vega:  {atm['vega']:.4f} USDT")
            print(f"  保证金要求: {atm['initial_margin']*100:.1f}% (卖方)")

    print(f"\n{'=' * 80}")
    print("演示完成")
    print("=" * 80)


if __name__ == '__main__':
    import pandas as pd  # noqa: E402
    main()
