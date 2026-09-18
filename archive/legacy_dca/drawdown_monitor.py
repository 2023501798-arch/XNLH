import os
import sys
import time
import json
import logging
import argparse
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

# 设置路径
BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))

# 导入 DCA 的 Notifier 和 AlertLevel
from notifier import Notifier, AlertLevel

# 加载 .env
load_dotenv(dotenv_path=BASE_DIR.parent / '.env')

# 日志配置
LOG_DIR = BASE_DIR / 'logs'
LOG_DIR.mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / 'drawdown_monitor.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger('DrawdownMonitor')

# 监控配置
MONITOR_ASSETS = {
    'SPY': 'SPY-USDT-SWAP',
}

ALERT_THRESHOLDS = [5.0, 8.0, 10.0, 12.0, 15.0, 18.0, 20.0, 25.0, 30.0]

STATE_FILE = BASE_DIR / 'state' / 'drawdown_state.json'

class DrawdownMonitor:
    def __init__(self):
        # 初始化通知器
        bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
        chat_id = os.getenv('TELEGRAM_CHAT_ID')
        proxy = os.getenv('HTTP_PROXY')
        self.notifier = Notifier(bot_token, chat_id, proxy)
        
        self.session = requests.Session()
        if proxy:
            self.session.proxies = {'http': proxy, 'https': proxy}
            
        self.state = self._load_state()

    def _load_state(self):
        if STATE_FILE.exists():
            try:
                with open(STATE_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"加载状态文件失败: {e}")
        
        # 默认状态
        state = {
            "last_daily_report_date": "",
            "assets": {}
        }
        for name in MONITOR_ASSETS:
            state["assets"][name] = {
                "ath": 0.0,
                "triggered_levels": []
            }
        return state

    def _save_state(self):
        try:
            STATE_FILE.parent.mkdir(exist_ok=True)
            with open(STATE_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.state, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"保存状态文件失败: {e}")

    def fetch_data(self, name, inst_id):
        """从 OKX 获取 1 年高点和最新价格"""
        # 1. 获取日 K 线 (365根)
        url_candles = "https://www.okx.com/api/v5/market/candles"
        params = {"instId": inst_id, "bar": "1D", "limit": "365"}
        
        try:
            # 增加重试机制
            for attempt in range(3):
                try:
                    r = self.session.get(url_candles, params=params, timeout=10)
                    data = r.json()
                    if data['code'] == '0' and data['data']:
                        break
                except Exception as ex:
                    if attempt == 2:
                        raise ex
                    time.sleep(2)
            
            # K线格式: [ts, o, h, l, c, ...]
            # 这里的 h 是最高价
            highs = [float(k[2]) for k in data['data']]
            ath = max(highs)
            
            # 2. 获取最新价格 (Ticker)
            url_ticker = "https://www.okx.com/api/v5/market/ticker"
            for attempt in range(3):
                try:
                    r_t = self.session.get(url_ticker, params={"instId": inst_id}, timeout=10)
                    data_t = r_t.json()
                    if data_t['code'] == '0' and data_t['data']:
                        break
                except Exception as ex:
                    if attempt == 2:
                        raise ex
                    time.sleep(2)
            
            last_price = float(data_t['data'][0]['last'])
            return ath, last_price
            
        except Exception as e:
            logger.error(f"获取 {name} ({inst_id}) 数据异常: {e}")
            return None, None

    def check_and_alert(self):
        """执行检查并发送警报"""
        logger.info("开始执行回撤扫描...")
        current_results = {}
        
        for name, inst_id in MONITOR_ASSETS.items():
            ath, last_price = self.fetch_data(name, inst_id)
            if not ath or not last_price:
                logger.warning(f"跳过 {name} 检查，数据获取失败")
                continue
                
            # 计算回撤百分比
            # P3 修复 (2026-08-22 回炉): ticker 领先 K 线创新高瞬间 last>ath 使 dd_pct>0,
            # 旧 abs() 会把它反转成"假回撤"误发抄底 CRITICAL。价格在高点上方 = 无回撤。
            dd_pct = min((last_price - ath) / ath, 0.0)
            dd_abs_pct = -dd_pct * 100.0  # 正数, 仅当低于 ATH 时非零
            
            logger.info(f"{name}: 当前价 ${last_price:.2f}, 1年高点 ${ath:.2f}, 当前回撤: -{dd_abs_pct:.2f}%")
            
            current_results[name] = {
                "ath": ath,
                "last_price": last_price,
                "dd_pct": dd_pct,
                "dd_abs_pct": dd_abs_pct
            }
            
            # 读取历史状态
            asset_state = self.state["assets"].setdefault(name, {"ath": 0.0, "triggered_levels": []})
            asset_state["ath"] = ath
            
            # 动态重置已反弹的阈值
            triggered = asset_state.get("triggered_levels", [])
            new_triggered = [lvl for lvl in triggered if lvl <= dd_abs_pct]
            if len(new_triggered) != len(triggered):
                logger.info(f"{name}: 价格反弹，重置已触发阈值: {set(triggered) - set(new_triggered)}")
                asset_state["triggered_levels"] = new_triggered
                self._save_state()
            
            # 检查是否触发了新的下跌警报阈值
            for lvl in ALERT_THRESHOLDS:
                if dd_abs_pct >= lvl:
                    if lvl not in asset_state["triggered_levels"]:
                        # 触发新警报
                        asset_state["triggered_levels"].append(lvl)
                        self._save_state()
                        
                        # 发送 Telegram 警报
                        title = f"美股大回调警报: {name} 跌破 -{lvl}%"
                        details = (
                            f"标的: {name} ({inst_id})\n"
                            f"最新价格: ${last_price:.2f}\n"
                            f"一年内高点: ${ath:.2f}\n"
                            f"当前总跌幅: -{dd_abs_pct:.2f}%\n\n"
                            f"提示: 回调已达带血筹码区间，请结合仓位及择时计划分批进场"
                        )
                        self.notifier.send(AlertLevel.CRITICAL, title, details)
                        logger.warning(f"触发警报: {title}")

        # 检查是否需要发送每日定时报告
        self._check_daily_report(current_results)

    def _check_daily_report(self, current_results):
        """每天 UTC 01:00 (美股收盘后/北京时间 09:00) 发送一次当前回撤状况总结"""
        now = datetime.now(timezone.utc)
        today_str = now.strftime('%Y-%m-%d')
        
        if self.state.get("last_daily_report_date") != today_str:
            should_send = False
            
            # 如果是 loop 模式，当前小时是 UTC 01:00 (美股盘后)
            if now.hour == 1:
                should_send = True
            # 如果是 once 模式
            elif getattr(self, '_is_once_mode', False):
                should_send = True
                
            if should_send and current_results:
                title = "美股回撤监控每日收盘报告"
                details_lines = []
                for name, res in current_results.items():
                    details_lines.append(
                        f"{name}:\n"
                        f"  最新价: ${res['last_price']:.2f}\n"
                        f"  1年高点: ${res['ath']:.2f}\n"
                        f"  当前回撤: -{res['dd_abs_pct']:.2f}%"
                    )
                
                details = "\n\n".join(details_lines)
                details += "\n\n主线状态: 保留现金，静待良机"
                
                success = self.notifier.send(AlertLevel.INFO, title, details)
                if success:
                    self.state["last_daily_report_date"] = today_str
                    self._save_state()
                    logger.info("每日回撤报告发送成功")

def main():
    parser = argparse.ArgumentParser(description='美股 Drawdown 监控系统')
    parser.add_argument('--once', action='store_true', help='执行一次扫描并退出')
    parser.add_argument('--loop', action='store_true', help='启动循环监控 (每 30 分钟扫描一次)')
    args = parser.parse_args()

    monitor = DrawdownMonitor()
    
    # 标记是否为单次运行模式，供日报判断使用
    if args.once or (not args.once and not args.loop):
        monitor._is_once_mode = True
        monitor.check_and_alert()
    elif args.loop:
        monitor._is_once_mode = False
        logger.info("已启动循环监控模式，每 30 分钟扫描一次，每天早上 09:00 发送总结日报...")
        
        # 启动时先扫描一次
        try:
            monitor.check_and_alert()
        except Exception as e:
            logger.error(f"初次扫描失败: {e}")
            
        while True:
            try:
                # 每 30 分钟 (1800秒) 扫描一次
                time.sleep(1800)
                monitor.check_and_alert()
            except KeyboardInterrupt:
                logger.info("监控系统被手动终止")
                break
            except Exception as e:
                logger.error(f"扫描异常: {e}")
                time.sleep(60)

if __name__ == '__main__':
    main()
