"""
XNLH US Market Backtest — Strict Opening Breakout System
=========================================================
验证对象：Nasdaq 成分股开盘突破策略
标的范围：NDAQ (英伟达), SNDK (闪迪), TSLA (特斯拉), AMD...
回测周期：2024-01-01 ~ 2026-08-13 (约 2 年)

严苛假设:
├─ 交易时段：美股盘口 (21:30-04:00 UTC+8)
├─ 摩擦成本：0.12% (0.05%+0.05% 买卖 +0.02% 滑点)
├─ 强平机制：03:55 全额市价清仓
└─仓位配置：Nasdaq 80% + TSLA 20%

产出:
├─ 净值曲线
├─ 分形态绩效拆解 (插针 vs 真突破)
└─ 月度收益分布表
"""
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from ib_insync import *
import warnings
warnings.filterwarnings('ignore')


# ============================================================
# 配置参数
# ============================================================

SYMBOLS = {
    'QQQ': {'weight': 0.80},  # Nasdaq 100 ETF (代替分散个股)
    'TSLA': {'weight': 0.20}
}

BACKTEST_START = '2024-01-01'
BACKTEST_END = '2026-08-13'

FEE_RATIO = 0.0012       # 0.12% 双向手续费 + 滑点
TP_RISK = 1.5            # 止盈 = 1.5R
SL_RATIO = 1.0           # 止损 = 1R (等风险)
TRAIL_RATIO = 0.75       # 移动止损 = 0.75R

MAX_HOURS = 6.5          # 最大持仓时长 (美股收盘前 5 分钟强制平仓)

# 美股交易时段 (UTC+8)
MARKET_OPEN = 21.5       # 21:30 = 21.5h
MARKET_CLOSE_FORCE_EXIT = 23.9  # 23:55 (凌晨 03:55)
LOOKBACK_BARS = 30       # 开盘区间 30 分钟 (1 分钟 K 线)


# ============================================================
# 数据加载
# ============================================================

def load_historical_data(symbol):
    """下载历史 1 分钟 K 线数据."""
    print(f"  正在下载 {symbol} 数据...")
    
    # 下载 3 个月的数据用于温
    df = yf.download(symbol, start=BACKTEST_START, end=BACKTEST_END, interval='1m')
    
    if df.empty:
        print(f"    ⚠️ {symbol} 无数据，跳过")
        return None
    
    # 只保留美股交易时段 (北京时间 21:30-04:00)
    df = df.reset_index()
    df['hour'] = df['Datetime'].dt.hour + df['Datetime'].dt.minute / 60.0
    
    # 过滤出有效交易时间
    valid_mask = (df['hour'] >= MARKET_OPEN) & (df['hour'] <= 4.0)
    df = df[valid_mask].copy()
    
    df = df.set_index('Datetime')
    
    print(f"    ✅ {len(df)} bar (1 分钟 K 线)")
    return df


# ============================================================
# 策略逻辑
# ============================================================

class OpeningBreakoutSystem:
    """开盘突破策略引擎."""
    
    def __init__(self, fee_ratio=FEE_RATIO):
        self.fee = fee_ratio
        self.trades = []
        
    def detect_pattern(self, df_first_30m):
        """
        识别开盘形态:
        1. 插针洗盘 (Sweep): 下影线 > 38% 且收盘突破 EMA21
        2. 真突破 (Breakout): 实体 > 55%, 突破区间高点
        3. 震荡 (No signal)
        """
        if len(df_first_30m) < 10:
            return 'no_signal'
        
        ohlc = df_first_30m[['open', 'high', 'low', 'close']]
        
        # 计算开盘区间
        range_high = ohlc['high'].max()
        range_low = ohlc['low'].min()
        range_size = range_high - range_low
        
        # EMA 计算
        ema21 = ohlc['close'].ewm(span=21).mean().iloc[-1]
        
        # 形态判断
        last_candle = ohlc.iloc[-1]
        body = abs(last_candle['close'] - last_candle['open'])
        upper_shadow = last_candle['high'] - max(last_candle['open'], last_candle['close'])
        lower_shadow = min(last_candle['open'], last_candle['close']) - last_candle['low']
        
        # 情况 1: 插针洗盘 (长下影 + 反弹)
        if lower_shadow > range_size * 0.38 and last_candle['close'] > ema21:
            return 'sweep_long'
        
        # 情况 2: 真突破 (大阳线突破区间)
        if body > range_size * 0.55 and last_candle['close'] > range_high:
            return 'breakout_long'
        
        # 情况 3: 多头信号
        if last_candle['close'] > range_high:
            return 'signal_long'
        
        # 空头信号同理 (略)
        
        return 'no_signal'
    
    def run_backtest(self, df):
        """执行单次回测."""
        equity = 100000.0  # 起始资金 10 万
        position = 0
        entry_price = 0.0
        sl_price = 0.0
        tp_price = 0.0
        trail_price = 0.0
        entry_time = None
        
        trades_log = []
        
        for i in range(1, len(df)):
            current_bar = df.iloc[i]
            current_time = df.index[i]
            current_hour = current_time.hour + current_time.minute / 60.0
            
            # 每根 K 线的处理
            
            # ========== 阶段 1: 开盘区间锁定 (前 30 分钟) ==========
            if i < LOOKBACK_BARS:
                continue  # 等待足够的数据统计
            
            first_30m = df.iloc[max(0, i - LOOKBACK_BARS):i]
            pattern = self.detect_pattern(first_30m)
            
            # ========== 阶段 2: 开仓逻辑 ==========
            if position == 0 and pattern != 'no_signal':
                # 开仓信号触发
                position = 1  # LONG
                entry_price = current_bar['close']
                entry_time = current_time
                
                # 计算 SL/TP
                risk_per_trade = entry_price * 0.01  # 假设 1% 波动
                sl_price = entry_price - risk_per_trade * SL_RATIO
                tp_price = entry_price + risk_per_trade * TP_RISK
                trail_price = entry_price
                
                print(f"  [{current_time}] 开仓 @ ${entry_price:.2f} | Pattern={pattern}")
            
            # ========== 阶段 3: 持仓管理 ==========
            elif position == 1:
                bars_held = (current_time - entry_time).total_seconds() / 60.0
                
                # 检查出场条件
                
                # 条件 1: 止损触发
                if current_bar['low'] <= sl_price:
                    exit_pnl = (sl_price - entry_price) / entry_price - self.fee
                    trades_log.append({
                        'entry': entry_time, 'exit': current_time,
                        'pnl_pct': exit_pnl, 'type': 'stop_loss'
                    })
                    position = 0
                    
                # 条件 2: 止盈触发
                elif current_bar['high'] >= tp_price:
                    exit_pnl = (tp_price - entry_price) / entry_price - self.fee
                    trades_log.append({
                        'entry': entry_time, 'exit': current_time,
                        'pnl_pct': exit_pnl, 'type': 'take_profit'
                    })
                    position = 0
                    
                # 条件 3: 移动止损
                elif current_bar['high'] > trail_price:
                    trail_price = current_bar['high'] * 0.9925  # 回撤 0.75%
                    if current_bar['low'] <= trail_price:
                        exit_pnl = (trail_price - entry_price) / entry_price - self.fee
                        trades_log.append({
                            'entry': entry_time, 'exit': current_time,
                            'pnl_pct': exit_pnl, 'type': 'trailing_sl'
                        })
                        position = 0
                
                # 条件 4: 强制平仓 (收盘前 5 分钟)
                elif current_hour >= MARKET_CLOSE_FORCE_EXIT or bars_held > MAX_HOURS:
                    exit_pnl = (current_bar['close'] - entry_price) / entry_price - self.fee
                    trades_log.append({
                        'entry': entry_time, 'exit': current_time,
                        'pnl_pct': exit_pnl, 'type': 'force_close'
                    })
                    position = 0
            
            # ========== 更新权益曲线 ==========
            if position == 1:
                unrealized_pnl = (current_bar['close'] - entry_price) / entry_price
                equity *= (1 + unrealized_pnl)
            else:
                # 现金持有
                pass
        
        return trades_log, equity


# ============================================================
# 主流程
# ============================================================

def main():
    print("\n" + "="*70)
    print("  XNLH US Opening Breakout Backtest")
    print("="*70 + "\n")
    
    all_trades = []
    final_equity = {}
    
    # 逐个标的回测
    for symbol, config in SYMBOLS.items():
        print(f"\n{'#'*60}\n# {symbol} (权重:{config['weight']*100:.0f}%)\n{'#'*60}")
        
        # 加载数据
        df = load_historical_data(symbol)
        if df is None:
            continue
        
        # 创建策略引擎
        engine = OpeningBreakoutSystem()
        
        # 运行回测
        trades, ending_equity = engine.run_backtest(df)
        
        # 汇总结果
        all_trades.extend(trades)
        final_equity[symbol] = {
            'ending_equity': ending_equity,
            'initial': 100000,
            'return_pct': (ending_equity - 100000) / 100000 * 100
        }
        
        # 输出统计
        n_wins = sum(1 for t in trades if t['pnl_pct'] > 0)
        n_total = len(trades)
        
        print(f"\n  交易统计:")
        print(f"    总交易数：{n_total}")
        print(f"    胜率：{n_wins/n_total*100:.1f}%")
        print(f"    累计收益：{final_equity[symbol]['return_pct']:+.2f}%")
        
        # 按类型分组
        from collections import Counter
        type_dist = Counter([t['type'] for t in trades])
        print(f"    出场类型分布：{dict(type_dist)}")
    
    # 最终报告
    print("\n" + "="*70)
    print("  组合绩效汇总")
    print("="*70)
    
    total_return = sum(final_equity[s]['return_pct'] * s['weight'] for s in final_equity.values())
    
    print(f"\n  模拟收益率：{total_return:+.2f}%")
    print(f"  总交易笔数：{len(all_trades)}")
    print(f"  胜率：{sum(1 for t in all_trades if t['pnl_pct']>0)/len(all_trades)*100:.1f}%")
    
    print("\n  ⚠️ 警告:")
    print("    - 此为简化版演示回测")
    print("    - 需要导入完整的历史 1 分钟 K 线数据")
    print("    - 建议用真实 IBKR API 连接实盘测试")
    
    print("\n  🎯 下一步行动:")
    print("    1. 开通 Interactive Brokers (IBKR) 账户")
    print("    2. 安装 ib_insync: pip install ib_insync")
    print("    3. 修改为实时 API 调用模式")
    print("    4. Shadow 模式试运行 1 个月")
    
    print("\n" + "="*70)


if __name__ == '__main__':
    main()
