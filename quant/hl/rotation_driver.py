"""
Hyperliquid 标的池自动轮换驱动器 (Universe Rotation Driver)
===========================================================
离线候选池实验工具，未接入生产调度。生产使用 universe/run_daily.py
与 scripts/_server_rotation_guard.py（周二 12:00 / 12:30 UTC）；
本文件的 00:00~04:00 实验窗口不是生产轮换节拍。执行四道硬门禁
(历史记录数、零成交量小时占比、滞后剔除、ATR/成交额双榜合成)，
产出 Top 5 / Top 15 生产标的池并计算换手差异。

核心功能:
  1. 周二时间窗口感知 (is_tuesday_window): 默认仅在周二 00:00~04:00 UTC 执行轮换，支持 --force 覆盖；
  2. 标的池平滑轮换: 比较新旧标的池，输出新入池 (+New) 与淘汰 (-Dropped) 清单；
  3. 配置持久化: 输出并落盘至 quant/config/universe_hyperliquid.json；
  4. 绝不下单: 仅做候选池遴选与配置落地，不向交易所发送任何调仓单。
"""

import os
import sys
import json
import logging
import argparse
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

try:
    from quant.universe.hyperliquid_selector import select_universe, write_universe_json
    from quant.config.paths import QUANT_DIR
except ModuleNotFoundError:
    from universe.hyperliquid_selector import select_universe, write_universe_json
    from config.paths import QUANT_DIR

logger = logging.getLogger(__name__)

_DEFAULT_OUTPUT = os.path.join(str(QUANT_DIR), "config", "universe_hyperliquid.json")


class RotationDriver:
    """Hyperliquid 标的池自动轮换驱动器"""

    def __init__(self, output_file: str = _DEFAULT_OUTPUT, target_pool_size: int = 5):
        self.output_file = output_file
        self.target_pool_size = target_pool_size

    def is_rotation_due(self, now: Optional[datetime] = None) -> bool:
        """检查当前时间是否处于周二轮换窗口 (UTC 00:00 - 04:00)"""
        cur = now or datetime.now(timezone.utc)
        # weekday 1 代表 Tuesday (Monday is 0, Sunday is 6)
        is_tuesday = cur.weekday() == 1
        is_morning = 0 <= cur.hour <= 4
        return is_tuesday and is_morning

    def load_current_pool(self) -> List[str]:
        """读取当前在用的标的池列表"""
        if not os.path.exists(self.output_file):
            return []
        try:
            with open(self.output_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            symbols = data.get("symbols", [])
            return [s.replace("XYZ-", "").replace("USDT", "").upper() for s in symbols]
        except Exception as e:
            logger.warning(f"[Rotation Driver] Failed to read current pool: {e}")
            return []

    def execute_rotation(self, force: bool = False, top_n: Optional[int] = None) -> Dict[str, Any]:
        """
        执行一轮标的池选拔与轮换。
        
        :param force: 是否强制执行 (无视周二时间窗口)
        :param top_n: 目标入池数量 (默认 5)
        :return: 包含新旧池对比、换手明细与淘汰原因的字典
        """
        now = datetime.now(timezone.utc)
        if not force and not self.is_rotation_due(now):
            return {
                "executed": False,
                "reason": f"当前时间 (UTC {now.strftime('%Y-%m-%d %H:%M:%S')}, 星期{now.weekday()+1}) 不在周二轮换窗口",
                "pool": self.load_current_pool(),
            }

        pool_size = top_n or self.target_pool_size
        old_pool = self.load_current_pool()

        logger.info(f"[Rotation Driver] Starting universe selection for Top {pool_size}...")
        # 运行底层 4 道门禁选拔器
        stats = select_universe(target_pool=pool_size)
        selected_entries = stats.get("selected", [])
        new_pool = [e["symbol"].replace("XYZ-", "").replace("USDT", "").upper() for e in selected_entries]

        # 截取前 Top N
        new_pool = new_pool[:pool_size]

        # 计算增量换手
        old_set = set(old_pool)
        new_set = set(new_pool)
        added = sorted(list(new_set - old_set))
        dropped = sorted(list(old_set - new_set))
        retained = sorted(list(old_set & new_set))

        # 落盘写入配置文件
        write_universe_json(stats, self.output_file)

        result = {
            "executed": True,
            "timestamp_utc": now.strftime("%Y-%m-%d %H:%M:%S"),
            "target_pool_size": pool_size,
            "old_pool": old_pool,
            "new_pool": new_pool,
            "added": added,
            "dropped": dropped,
            "retained": retained,
            "turnover_pct": round(len(added) / pool_size * 100.0, 1) if pool_size > 0 else 0.0,
            "stats": {
                "total_scanned": stats.get("total_scanned", 0),
                "qualified": stats.get("qualified", 0),
                "rejected": stats.get("rejected", 0),
            },
        }

        logger.info(
            f"[Rotation Driver] Rotation completed. Pool: {new_pool}. Added: {added}, Dropped: {dropped}"
        )
        return result


def main():
    parser = argparse.ArgumentParser(description="Hyperliquid 标的池自动轮换工具")
    parser.add_argument("--force", action="store_true", help="强制执行轮换 (忽略是否为周二)")
    parser.add_argument("--top", type=int, default=5, help="目标标的池大小 (默认 5)")
    parser.add_argument("--output", type=str, default=_DEFAULT_OUTPUT, help="输出配置文件路径")
    args = parser.parse_args()

    driver = RotationDriver(output_file=args.output, target_pool_size=args.top)
    res = driver.execute_rotation(force=args.force, top_n=args.top)

    print("\n==========================================================================================")
    print(f"  Hyperliquid 标的池自动轮换报告 (Universe Rotation Parity)")
    print(f"  执行状态: {'[SUCCESS 轮换成功]' if res.get('executed') else '[SKIPPED 跳过]'}")
    print("==========================================================================================")
    if not res.get("executed"):
        print(f"  跳过原因: {res.get('reason')}")
        print(f"  当前标的池 ({len(res.get('pool', []))} 标的): {', '.join(res.get('pool', []))}")
        print("  (提示: 若需立即轮换请加 --force 参数)")
    else:
        print(f"  轮换时间: {res.get('timestamp_utc')} UTC")
        print(f"  旧标的池: {', '.join(res.get('old_pool', []))}")
        print(f"  新标的池: {', '.join(res.get('new_pool', []))}")
        print(f"  - 新入池 (+New)    : {', '.join(res.get('added', [])) or '无变动'}")
        print(f"  - 淘汰出池 (-Drop) : {', '.join(res.get('dropped', [])) or '无变动'}")
        print(f"  - 留存标的 (Retain): {', '.join(res.get('retained', []))}")
        print(f"  - 换手率          : {res.get('turnover_pct')}%")
        print(f"  扫描标的: {res['stats']['total_scanned']} | 合格: {res['stats']['qualified']} | 门禁淘汰: {res['stats']['rejected']}")
        print(f"  配置已更新至: {args.output}")
    print("==========================================================================================\n")


if __name__ == "__main__":
    main()
