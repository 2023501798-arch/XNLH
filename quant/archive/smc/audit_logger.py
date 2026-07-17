"""
交易审计日志模块

功能:
1. 记录每笔交易详情
2. 记录风控决策
3. 记录信号生成
4. 支持查询和导出
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger('quant.audit')


class AuditLogger:
    """交易审计日志"""

    def __init__(self, log_dir: str = None):
        self.log_dir = Path(log_dir) if log_dir else Path(__file__).parent / 'logs'
        self.log_dir.mkdir(parents=True, exist_ok=True)

        # 审计日志文件
        self.audit_file = self.log_dir / 'audit.jsonl'

    def _write(self, record: Dict):
        """写入审计记录"""
        record['timestamp'] = datetime.now().isoformat()
        with open(self.audit_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')

    def log_signal(self, signal_type: str, symbol: str, direction: str,
                   entry_price: float, stop_loss: float, take_profit: float,
                   confidence: float = 0, reason: str = ''):
        """记录信号"""
        self._write({
            'type': 'signal',
            'signal_type': signal_type,
            'symbol': symbol,
            'direction': direction,
            'entry_price': entry_price,
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'confidence': confidence,
            'reason': reason,
        })

    def log_order(self, action: str, symbol: str, side: str, size: float,
                  price: float = 0, order_id: str = '', status: str = '',
                  error: str = ''):
        """记录订单"""
        self._write({
            'type': 'order',
            'action': action,
            'symbol': symbol,
            'side': side,
            'size': size,
            'price': price,
            'order_id': order_id,
            'status': status,
            'error': error,
        })

    def log_position(self, action: str, symbol: str, side: str, size: float,
                     entry_price: float = 0, exit_price: float = 0,
                     pnl: float = 0, pnl_pct: float = 0):
        """记录持仓"""
        self._write({
            'type': 'position',
            'action': action,
            'symbol': symbol,
            'side': side,
            'size': size,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
        })

    def log_risk(self, check_type: str, allowed: bool, reason: str,
                 equity: float = 0, drawdown: float = 0, consecutive_losses: int = 0):
        """记录风控决策"""
        self._write({
            'type': 'risk',
            'check_type': check_type,
            'allowed': allowed,
            'reason': reason,
            'equity': equity,
            'drawdown': drawdown,
            'consecutive_losses': consecutive_losses,
        })

    def log_system(self, event: str, details: str = ''):
        """记录系统事件"""
        self._write({
            'type': 'system',
            'event': event,
            'details': details,
        })

    def get_recent(self, limit: int = 100) -> List[Dict]:
        """获取最近的审计记录"""
        records = []
        try:
            with open(self.audit_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()
                for line in lines[-limit:]:
                    records.append(json.loads(line.strip()))
        except FileNotFoundError:
            pass
        return records

    def get_trades(self, limit: int = 50) -> List[Dict]:
        """获取交易记录"""
        records = self.get_recent(limit * 2)
        return [r for r in records if r.get('type') == 'position'][:limit]


# 全局单例
_audit = None


def get_audit(log_dir: str = None) -> AuditLogger:
    """获取审计日志单例"""
    global _audit
    if _audit is None:
        _audit = AuditLogger(log_dir)
    return _audit
