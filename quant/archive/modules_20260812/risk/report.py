"""
Risk Exposure Report v1

每天生成风险敞口报告
输出：Telegram + 文件日志
"""

import sys
sys.path.insert(0, 'D:/XNLH/quant/data')

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger('quant.risk_report')


class RiskReporter:
    """风险敞口报告"""

    def __init__(self, trader=None, notifier=None):
        self.trader = trader
        self.notifier = notifier
        self.report_dir = Path('D:/XNLH/quant/research/reports')
        self.report_dir.mkdir(parents=True, exist_ok=True)

    def generate_report(self, position: Dict = None, entry_price: float = 0,
                       stop_loss: float = 0, take_profit: float = 0) -> Dict:
        """
        生成风险报告

        Args:
            position: 当前持仓信息
            entry_price: 入场价
            stop_loss: 止损价
            take_profit: 止盈价

        Returns:
            报告字典
        """
        report = {
            'timestamp': datetime.now().isoformat(),
            'account': {},
            'position': {},
            'risk': {},
            'status': 'NORMAL',
        }

        # 1. 账户状态
        if self.trader:
            try:
                balance = self.trader.get_balance()
                usdt = balance.get('USDT', {})
                equity = usdt.get('eq', 0)
                frozen = usdt.get('frozen', 0)
                available = equity - frozen

                report['account'] = {
                    'equity': equity,
                    'available': available,
                    'frozen': frozen,
                }
            except Exception as e:
                logger.error(f'获取余额失败: {e}')

        # 2. 持仓暴露
        if position and position.get('size', 0) > 0:
            size = position.get('size', 0)
            side = position.get('side', '')
            avg_price = position.get('avg_price', 0)
            leverage = position.get('leverage', 1)

            # 计算名义价值
            notional = size * avg_price * 0.01  # BTC contract size
            exposure = notional / report['account'].get('equity', 1) if report['account'].get('equity', 0) > 0 else 0

            report['position'] = {
                'symbol': 'BTC',
                'side': side,
                'size': size,
                'avg_price': avg_price,
                'leverage': leverage,
                'notional': notional,
                'exposure': exposure,
            }

            # 3. 风险距离
            if entry_price > 0 and stop_loss > 0:
                # 止损距离
                if side == 'long':
                    sl_distance = (stop_loss - entry_price) / entry_price * 100
                else:
                    sl_distance = (entry_price - stop_loss) / entry_price * 100

                # 爆仓价格（简化计算）
                if leverage > 0:
                    liq_price = entry_price * (1 - 1/leverage) if side == 'long' else entry_price * (1 + 1/leverage)
                    liq_distance = abs(liq_price - entry_price) / entry_price * 100
                else:
                    liq_price = 0
                    liq_distance = 0

                # 当前最大损失
                max_loss = report['account'].get('equity', 0) * 0.04  # 4% of equity
                max_loss_pct = 4.0

                report['risk'] = {
                    'entry_price': entry_price,
                    'stop_loss': stop_loss,
                    'take_profit': take_profit,
                    'sl_distance': sl_distance,
                    'liq_price': liq_price,
                    'liq_distance': liq_distance,
                    'max_loss': max_loss,
                    'max_loss_pct': max_loss_pct,
                }

        # 4. 风控状态
        # 简化：基于账户状态判断
        equity = report['account'].get('equity', 0)
        if equity > 0:
            # 检查日亏损（简化）
            report['status'] = 'NORMAL'

        return report

    def format_report(self, report: Dict) -> str:
        """格式化报告为文本"""
        lines = []
        lines.append("=" * 50)
        lines.append("  Risk Exposure Report")
        lines.append("=" * 50)
        lines.append(f"时间: {report['timestamp']}")
        lines.append("")

        # 账户状态
        account = report.get('account', {})
        lines.append("账户状态:")
        lines.append(f"  权益: ${account.get('equity', 0):.2f}")
        lines.append(f"  可用: ${account.get('available', 0):.2f}")
        lines.append(f"  冻结: ${account.get('frozen', 0):.2f}")
        lines.append("")

        # 持仓暴露
        position = report.get('position', {})
        if position.get('size', 0) > 0:
            lines.append("持仓暴露:")
            lines.append(f"  {position.get('symbol', '')} {position.get('side', '')}")
            lines.append(f"  仓位: {position.get('size', 0):.2f}张")
            lines.append(f"  名义: ${position.get('notional', 0):.2f}")
            lines.append(f"  暴露: {position.get('exposure', 0):.1f}x")
            lines.append("")

            # 风险距离
            risk = report.get('risk', {})
            if risk:
                lines.append("风险距离:")
                lines.append(f"  止损: {risk.get('sl_distance', 0):.1f}%")
                lines.append(f"  爆仓: {risk.get('liq_distance', 0):.1f}%")
                lines.append(f"  最大亏损: ${risk.get('max_loss', 0):.2f} ({risk.get('max_loss_pct', 0):.1f}%)")
                lines.append("")
        else:
            lines.append("持仓: 空仓")
            lines.append("")

        # 风控状态
        lines.append(f"风控状态: {report.get('status', 'UNKNOWN')}")
        lines.append("=" * 50)

        return '\n'.join(lines)

    def save_report(self, report: Dict):
        """保存报告到文件"""
        # JSON 格式
        json_path = self.report_dir / f'risk_report_{datetime.now().strftime("%Y%m%d")}.json'
        with open(json_path, 'w') as f:
            json.dump(report, f, indent=2, default=str)

        # 文本格式
        txt_path = self.report_dir / f'risk_report_{datetime.now().strftime("%Y%m%d")}.txt'
        with open(txt_path, 'w') as f:
            f.write(self.format_report(report))

        logger.info(f'风险报告已保存: {json_path}')

    def send_report(self, report: Dict):
        """发送报告到 Telegram"""
        if self.notifier:
            text = self.format_report(report)
            self.notifier.send(
                level=self.notifier.AlertLevel.INFO,
                title='风险敞口报告',
                details=text[:4000]  # Telegram 限制
            )


def main():
    """测试"""
    reporter = RiskReporter()

    # 模拟持仓
    position = {
        'symbol': 'BTC',
        'side': 'short',
        'size': 1.0,
        'avg_price': 59800,
        'leverage': 4,
    }

    report = reporter.generate_report(
        position=position,
        entry_price=59800,
        stop_loss=60996,  # +2%
        take_profit=57408,  # -4%
    )

    print(reporter.format_report(report))


if __name__ == '__main__':
    main()
