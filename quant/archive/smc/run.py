"""
量化交易系统主程序

功能:
1. 初始化所有模块
2. 运行交易循环
3. 处理信号、风控、下单
4. 记录日志

用法:
  python run.py                # 单次检查
  python run.py --loop         # 持续运行
  python run.py --status       # 查看状态
  python run.py --dry-run      # 模拟运行
"""

import os
import sys
import time
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict

# 添加路径（quant 目录优先）
quant_dir = Path(__file__).parent.resolve()
if str(quant_dir) not in sys.path:
    sys.path.insert(0, str(quant_dir))

# 添加其他目录（仅 Windows）
if sys.platform == 'win32':
    kelly_dir = Path(r'D:\XNLH\kelly')
    archive_dir = Path(r'D:\XNLH\_archive_2026_03_04\4_backtest_lab')
    if str(kelly_dir) not in sys.path:
        sys.path.append(str(kelly_dir))
    if str(archive_dir) not in sys.path:
        sys.path.append(str(archive_dir))

# 导入模块
from config import STRATEGY_CONFIG, RISK_CONFIG, OKX_CONFIG, BINANCE_CONFIG, EXCHANGE, NOTIFY_CONFIG
from logger import setup_logger
from data.database import Database
from engine.signal_manager import SignalManager
from engine.risk_manager import RiskManager
from trader.base_trader import BaseTrader
from trader.okx_trader import OKXTrader
from trader.trade_executor import TradeExecutor
from trader.order_manager import OrderManager
from notifier import get_notifier, AlertLevel
from position_monitor import get_position_monitor
from system_monitor import get_monitor
from audit_logger import get_audit

# 日志
logger = setup_logger('quant', 'logs/quant.log', 'INFO')


class QuantSystem:
    """量化交易系统"""

    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run

        # 初始化模块
        self.db = Database()
        self.signal_manager = SignalManager(
            swing_lookback=STRATEGY_CONFIG['swing_lookback'],
            ob_lookback=STRATEGY_CONFIG['ob_lookback'],
            fvg_min_pct=STRATEGY_CONFIG['fvg_min_pct'],
            atr_period=STRATEGY_CONFIG['atr_period'],
            ema_fast=STRATEGY_CONFIG['ema_fast'],
            ema_slow=STRATEGY_CONFIG['ema_slow'],
            cooldown_bars=STRATEGY_CONFIG['cooldown_bars'],
        )
        self.risk_manager = RiskManager(
            position_size=STRATEGY_CONFIG['position_size'],
            leverage=STRATEGY_CONFIG['leverage'],
            stop_loss_pct=STRATEGY_CONFIG['stop_loss'],
            trailing_stop_pct=STRATEGY_CONFIG['trailing_stop'],
            take_profit_pct=STRATEGY_CONFIG['take_profit'],
            trail_trigger_pct=STRATEGY_CONFIG['trail_trigger'],
            max_drawdown=RISK_CONFIG['max_drawdown'],
            daily_loss_limit=RISK_CONFIG['daily_loss_limit'],
            consecutive_loss_limit=RISK_CONFIG['consecutive_loss_limit'],
            cooldown_hours=RISK_CONFIG['cooldown_hours'],
        )
        # 根据配置创建交易所
        trader = self._create_trader()
        self.trade_executor = TradeExecutor(trader=trader)
        self.order_manager = OrderManager(trader)

        # 初始化通知器和监控
        self.notifier = get_notifier()
        self.position_monitor = get_position_monitor(
            trader=self.trade_executor.trader,
            db=self.db,
            notifier=self.notifier,
        )
        self.system_monitor = get_monitor(
            trader=self.trade_executor.trader,
            db=self.db,
            notifier=self.notifier,
        )
        self.audit = get_audit()

        # 状态
        self.symbol = STRATEGY_CONFIG['symbol']
        self.running = False

        logger.info(f"量化系统初始化完成 (dry_run={dry_run}, exchange={EXCHANGE})")

    def _create_trader(self) -> BaseTrader:
        """
        根据配置创建交易所实例

        Returns:
            BaseTrader 实例
        """
        if EXCHANGE == 'binance':
            from trader.binance_trader import BinanceTrader
            trader = BinanceTrader(
                api_key=BINANCE_CONFIG['api_key'],
                api_secret=BINANCE_CONFIG['api_secret'],
                testnet=BINANCE_CONFIG.get('testnet', True),
                proxy=BINANCE_CONFIG.get('http_proxy'),
            )
            logger.info("使用币安交易所")
        else:
            # 默认使用 OKX
            trader = OKXTrader(
                api_key=OKX_CONFIG['api_key'],
                api_secret=OKX_CONFIG['secret_key'],
                passphrase=OKX_CONFIG['passphrase'],
                use_demo=False,
            )
            logger.info("使用 OKX 交易所")

        return trader

    def run_once(self):
        """单次检查"""
        logger.info("=== 开始检查 ===")

        try:
            # 1. 获取余额
            if self.dry_run:
                # dry-run 模式使用模拟余额
                equity = 500.0
                logger.info(f"[DRY-RUN] 模拟余额: ${equity:,.2f}")
            else:
                balance = self.trade_executor.get_balance()
                equity = balance.get('USDT', {}).get('eq', 0)
                logger.info(f"账户余额: ${equity:,.2f}")

                if equity <= 0:
                    logger.warning("余额为0，跳过")
                    return

            # 2. 初始化风控
            self.risk_manager.init_equity(equity)

            # 3. 检查风控
            risk_check = self.risk_manager.check_can_trade()
            if not risk_check.allowed:
                logger.warning(f"风控不允许交易: {risk_check.reason}")
                return

            # 4. 获取K线数据
            from query import load
            df = load(self.symbol, STRATEGY_CONFIG['bar'])
            if len(df) < 200:
                logger.warning("数据不足")
                return

            # 5. 生成信号
            signal = self.signal_manager.generate_signal(
                df, len(df) - 1, self.risk_manager
            )

            if signal:
                # 验证信号有效性
                if signal.entry_price <= 0:
                    logger.warning(f"信号无效: 入场价 {signal.entry_price}")
                    return
                if signal.stop_loss <= 0:
                    logger.warning(f"信号无效: 止损价 {signal.stop_loss}")
                    return
                if signal.direction not in (1, -1):
                    logger.warning(f"信号无效: 方向 {signal.direction}")
                    return

                logger.info(f"信号: {signal.direction} | 入场: {signal.entry_price:.2f} | 止损: {signal.stop_loss:.2f} | 止盈: {signal.take_profit:.2f}")

                # 6. 检查当前持仓
                position = self.trade_executor.get_position(self.symbol)
                current_size = position.get('size', 0)
                current_side = position.get('side', '')

                # 检查持仓状态
                signal_side = 'long' if signal.direction == 1 else 'short'
                if current_size > 0 and current_side == signal_side:
                    logger.info(f"已有同方向仓位 ({current_side} {current_size}张)，跳过开仓")
                    return
                elif current_size > 0 and current_side != signal_side:
                    logger.info(f"检测到反向仓位 ({current_side} {current_size}张)，将平仓后开新仓")

                # 计算 USDT 金额（使用可用余额 = 权益 - 冻结）
                balance = self.trade_executor.get_balance()
                equity = balance.get('USDT', {}).get('eq', 0)
                frozen = balance.get('USDT', {}).get('frozen', 0)
                available = equity - frozen
                usdt_amount = available * signal.position_size
                logger.info(f"仓位计算: 权益${equity:.2f} - 冻结${frozen:.2f} = 可用${available:.2f} × {signal.position_size*100:.1f}% = ${usdt_amount:.2f}")

                # dry-run 保护：只打印信号，不下单
                if self.dry_run:
                    logger.info(f"[DRY-RUN] 信号方向: {'做多' if signal.direction == 1 else '做空'}")
                    logger.info(f"[DRY-RUN] 入场价: {signal.entry_price:.2f}")
                    logger.info(f"[DRY-RUN] 止损价: {signal.stop_loss:.2f}")
                    logger.info(f"[DRY-RUN] 止盈价: {signal.take_profit:.2f}")
                    logger.info(f"[DRY-RUN] 下单金额: ${usdt_amount:.2f}")
                    logger.info("[DRY-RUN] 跳过实际下单")
                else:
                    # 实盘模式：执行交易
                    pos_mode = self.trade_executor.trader.get_position_mode()

                    # 获取当前价格
                    current_price = self.trade_executor.trader._get_market_price('BTC')
                    if current_price <= 0:
                        current_price = signal.entry_price
                    logger.info(f"当前价格: ${current_price:.2f} (信号价: ${signal.entry_price:.2f})")

                    # 计算合约张数（用当前价格）
                    contract_size = 0.01  # BTC 合约面值
                    notional = usdt_amount * STRATEGY_CONFIG['leverage']
                    contracts = notional / (current_price * contract_size)
                    contracts = max(0.01, round(contracts, 2))
                    logger.info(f"合约张数: {contracts}张 (保证金${usdt_amount:.2f} × {STRATEGY_CONFIG['leverage']}x = 名义${notional:.2f})")

                    # 检查余额
                    notifier = get_notifier()
                    if not self.order_manager.check_balance(usdt_amount):
                        notifier.send(AlertLevel.CRITICAL, "余额不足",
                                    f"需要 ${usdt_amount:.2f}\n跳过本次交易")
                    else:
                        notifier = get_notifier()

                        # 先平反向仓位
                        if signal.direction == 1 and current_side == 'short':
                            logger.info("平空仓...")
                            close_result = self.order_manager.close_with_retry(
                                self.symbol, 'buy', current_size, 'short'
                            )
                            if close_result.success:
                                notifier.notify_close_position(
                                    symbol=self.symbol, side='short', size=current_size,
                                    entry_price=0, exit_price=0, pnl=0, pnl_pct=0
                                )

                        elif signal.direction == -1 and current_side == 'long':
                            logger.info("平多仓...")
                            close_result = self.order_manager.close_with_retry(
                                self.symbol, 'sell', current_size, 'long'
                            )
                            if close_result.success:
                                notifier.notify_close_position(
                                    symbol=self.symbol, side='long', size=current_size,
                                    entry_price=0, exit_price=0, pnl=0, pnl_pct=0
                                )

                        # 执行开仓 + 止损 + 移动止损 + 止盈
                        trade_result = self.order_manager.execute_trade(
                            symbol=self.symbol,
                            direction=signal.direction,
                            size=contracts,
                            stop_loss=signal.stop_loss,
                            trailing_stop=STRATEGY_CONFIG['trailing_stop'],
                            trail_trigger=STRATEGY_CONFIG['trail_trigger'],
                            pos_mode=pos_mode,
                            take_profit_pct=STRATEGY_CONFIG['take_profit'],
                            entry_price=signal.entry_price,
                        )

                        if trade_result['success']:
                            logger.info(f"开仓成功: {trade_result['order_id']}")
                            # 通知
                            side_text = 'long' if signal.direction == 1 else 'short'
                            notifier.notify_open_position(
                                symbol=self.symbol, side=side_text, size=contracts,
                                price=signal.entry_price, leverage=STRATEGY_CONFIG['leverage'],
                                stop_loss=signal.stop_loss, take_profit=signal.take_profit
                            )
                            # 记录止损状态
                            if not trade_result.get('stop_loss_ok'):
                                logger.error("止损设置失败，请手动设置！")
                                notifier.send(AlertLevel.CRITICAL, "止损设置失败",
                                            f"{self.symbol} 已开仓但止损未设置\n请手动设置止损！")
                        else:
                            logger.error(f"开仓失败: {trade_result['error']}")
                            notifier.send(AlertLevel.CRITICAL, "开仓失败",
                                        f"{self.symbol} {'做多' if signal.direction == 1 else '做空'}\n错误: {trade_result['error']}")

                # 8. 记录信号（检查重复）
                try:
                    with self.db._get_conn() as conn:
                        # 检查是否已有相同时间戳和方向的信号
                        existing = conn.execute(
                            "SELECT COUNT(*) FROM signals WHERE ts = ? AND direction = ?",
                            [signal.timestamp, signal.direction]
                        ).fetchone()[0]

                        if existing == 0:
                            self.db.insert_signal(
                                ts=signal.timestamp,
                                inst_id=self.symbol,
                                direction=signal.direction,
                                reason=signal.reason,
                                confidence=0,
                                entry_price=signal.entry_price,
                                stop_loss=signal.stop_loss,
                                take_profit=signal.take_profit,
                            )
                            logger.info("信号已记录")
                        else:
                            logger.info("信号已存在，跳过记录")
                except Exception as e:
                    logger.warning(f"信号记录失败: {e}")

            else:
                logger.info("无信号")

            # 9. 更新权益
            self.risk_manager.update_equity(equity)
            self.db.insert_equity(datetime.now(), equity, 0)

            # 10. 系统监控检查
            try:
                current_price = df.iloc[-1]['close'] if len(df) > 0 else 0
                monitor_result = self.system_monitor.run_checks(current_price)

                # 处理告警
                for alert in monitor_result.get('alerts', []):
                    alert_type = alert.get('type')
                    message = alert.get('message')

                    if alert_type == 'price_volatility':
                        self.notifier.notify_risk_warning('价格异常波动', message)
                    elif alert_type == 'api_failure':
                        self.notifier.notify_risk_warning('API 连接失败', message)
                    elif alert_type == 'data_stale':
                        self.notifier.notify_risk_warning('数据延迟', message)

                # 记录审计日志
                self.audit.log_system('check_complete', f'equity={equity:.2f}')
            except Exception as e:
                logger.warning(f'监控检查失败: {e}')

            logger.info("=== 检查完成 ===")

        except Exception as e:
            logger.error(f"运行错误: {e}", exc_info=True)

    def run_loop(self, interval_hours: int = 4):
        """持续运行"""
        logger.info(f"开始持续运行 (间隔: {interval_hours}小时)")

        notifier = get_notifier()
        notifier.notify_system_start(self.symbol, STRATEGY_CONFIG['leverage'])

        self.running = True
        last_daily_report_date = ''

        while self.running:
            try:
                self.run_once()

                # 持仓检查（每 5 分钟）
                try:
                    check_result = self.position_monitor.run_check()
                    if check_result['triggered']:
                        logger.warning(f"检测到止损/止盈触发: {len(check_result['triggered'])} 个")
                    if check_result['errors']:
                        for err in check_result['errors']:
                            logger.error(f"持仓检查错误: {err}")
                except Exception as e:
                    logger.error(f"持仓检查失败: {e}")

                # 每天早上 9 点发送每日汇报
                today = datetime.now().strftime('%Y-%m-%d')
                if today != last_daily_report_date and datetime.now().hour == 9:
                    try:
                        balance = self.trade_executor.get_balance()
                        positions = self.trade_executor.get_all_positions()
                        risk_status = self.risk_manager.get_status()
                        # 获取今日信号数
                        signals_today = 0  # TODO: 从数据库查询

                        notifier.notify_daily_report(
                            balance=balance.get('USDT', {}),
                            positions=positions,
                            signals_today=signals_today,
                            risk_status=risk_status
                        )
                        last_daily_report_date = today
                        logger.info("每日汇报已发送")
                    except Exception as e:
                        logger.error(f"每日汇报发送失败: {e}")

                logger.info(f"等待 {interval_hours} 小时...")
                time.sleep(interval_hours * 3600)
            except KeyboardInterrupt:
                logger.info("收到停止信号")
                self.running = False
            except Exception as e:
                logger.error(f"循环错误: {e}", exc_info=True)
                try:
                    notifier.notify_error(str(e))
                except Exception:
                    pass
                time.sleep(60)

        # 系统停止通知
        notifier.notify_system_stop()

    def get_status(self) -> Dict:
        """获取系统状态"""
        balance = self.trade_executor.get_balance()
        equity = balance.get('USDT', {}).get('eq', 0)
        position = self.trade_executor.get_position(self.symbol)

        return {
            'equity': equity,
            'position': position,
            'risk_status': self.risk_manager.get_status(),
            'signal_stats': self.signal_manager.get_stats([]),
        }


def main():
    parser = argparse.ArgumentParser(description='量化交易系统')
    parser.add_argument('--loop', action='store_true', help='持续运行')
    parser.add_argument('--status', action='store_true', help='查看状态')
    parser.add_argument('--positions', action='store_true', help='查看持仓详情')
    parser.add_argument('--live', action='store_true', help='实盘模式（默认 dry-run）')
    parser.add_argument('--interval', type=int, default=4, help='运行间隔(小时)')
    args = parser.parse_args()

    # dry-run 保护：默认不下单，必须显式 --live
    if not args.live and not args.status and not args.positions:
        print("=" * 50)
        print("[DRY-RUN] 不会实际下单")
        print("  添加 --live 参数开启实盘")
        print("=" * 50)
        print()

    # 创建系统
    system = QuantSystem(dry_run=not args.live)

    if args.status:
        # 查看状态
        status = system.get_status()
        print(f"余额: ${status['equity']:,.2f}")
        print(f"持仓: {status['position']}")
        print(f"风控: {status['risk_status']}")
    elif args.positions:
        # 查看持仓详情
        summary = system.position_monitor.get_position_summary()
        print("=" * 50)
        print("  持仓详情")
        print("=" * 50)
        print(f"持仓数量: {summary['count']}")
        print(f"总盈亏: ${summary['total_pnl']:.2f}")
        print()
        for pos in summary['positions']:
            emoji = '🟢' if pos['side'] == 'long' else '🔴'
            print(f"{emoji} {pos['symbol']}: {pos['side']} {pos['size']:.2f}张")
            print(f"   均价: ${pos['avg_price']:.2f}")
            print(f"   杠杆: {pos['leverage']}x")
            print(f"   盈亏: ${pos['unrealized_pnl']:.2f}")
            print(f"   强平价: ${pos['liq_price']:.2f}")
            print()
    elif args.loop:
        # 持续运行
        system.run_loop(interval_hours=args.interval)
    else:
        # 单次运行
        system.run_once()


if __name__ == '__main__':
    main()
