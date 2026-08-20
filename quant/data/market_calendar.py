# -*- coding: utf-8 -*-
"""
美股交易日历与无前视决策时钟引擎 (Market Calendar & Zero-Lookahead Clock)
=====================================================================
核心职责:
1. 识别美股夏令时 (EDT) 与冬令时 (EST) 切换:
   - 夏令时 (EDT, 3月第2个周日 ~ 11月第1个周日):
     * 纽交所开盘: 09:30 EDT = 13:30 UTC = 21:30 北京时间
     * 盘前决策时间: 08:59 EDT = 12:59 UTC = 20:59 北京时间
   - 冬令时 (EST, 11月第1个周日 ~ 次年3月第2个周日):
     * 纽交所开盘: 09:30 EST = 14:30 UTC = 22:30 北京时间
     * 盘前决策时间: 08:59 EST = 13:59 UTC = 21:59 北京时间
2. 严禁前视偏差: 在指定回测日期, 强制截断未来数据, 仅允许访问决策时刻 (NYSE_OPEN - 31min) 之前的历史数据。
"""

import pytz
import pandas as pd
from datetime import datetime, time, timedelta

NY_TZ = pytz.timezone('America/New_York')
UTC_TZ = pytz.utc
BJT_TZ = pytz.timezone('Asia/Shanghai')

class MarketCalendar:
    @staticmethod
    def is_us_trading_day(dt):
        """判断是否为美股交易日 (排除周六周日)"""
        return dt.weekday() < 5

    @staticmethod
    def get_session_times_utc(target_date):
        """
        根据日期自动计算当天开盘与决策时刻的 UTC 时间戳
        target_date: datetime.date 对象
        """
        # 构建纽约当地时间 09:30 开盘点
        ny_open_local = NY_TZ.localize(datetime.combine(target_date, time(9, 30)))
        # 构建纽约当地时间 08:59 决策截断点 (开盘前 31 分钟)
        ny_cutoff_local = NY_TZ.localize(datetime.combine(target_date, time(8, 59)))
        
        utc_open = ny_open_local.astimezone(UTC_TZ)
        utc_cutoff = ny_cutoff_local.astimezone(UTC_TZ)
        bjt_cutoff = ny_cutoff_local.astimezone(BJT_TZ)
        
        is_dst = bool(ny_open_local.dst())
        
        return {
            'date': target_date,
            'is_dst': is_dst,
            'tz_name': 'EDT' if is_dst else 'EST',
            'utc_open': utc_open,
            'utc_cutoff': utc_cutoff,
            'bjt_cutoff': bjt_cutoff
        }

    @staticmethod
    def filter_zero_lookahead_data(df, target_date, ts_col='ts'):
        """
        严格零前视数据过滤函数:
        只返回目标日期决策时刻 (NYSE_OPEN - 31min) 之前已产生的数据。
        """
        sess = MarketCalendar.get_session_times_utc(target_date)
        cutoff_utc = sess['utc_cutoff']
        
        if df[ts_col].dt.tz is None:
            df_filtered = df[df[ts_col] <= cutoff_utc.tz_localize(None)]
        else:
            df_filtered = df[df[ts_col] <= cutoff_utc]
            
        return df_filtered

if __name__ == '__main__':
    # 验证夏令时与冬令时自动切换
    summer_day = datetime(2026, 7, 15).date()
    winter_day = datetime(2026, 12, 15).date()
    
    s_info = MarketCalendar.get_session_times_utc(summer_day)
    w_info = MarketCalendar.get_session_times_utc(winter_day)
    
    print("=" * 80)
    print("           MARKET CALENDAR & TIMEZONE AUDIT")
    print("=" * 80)
    print(f"Summer Session ({s_info['date']}): {s_info['tz_name']}")
    print(f"  * Decision Cutoff : {s_info['utc_cutoff'].strftime('%H:%M UTC')} | {s_info['bjt_cutoff'].strftime('%H:%M BJT')}")
    print(f"  * Market Open     : {s_info['utc_open'].strftime('%H:%M UTC')}\n")
    
    print(f"Winter Session ({w_info['date']}): {w_info['tz_name']}")
    print(f"  * Decision Cutoff : {w_info['utc_cutoff'].strftime('%H:%M UTC')} | {w_info['bjt_cutoff'].strftime('%H:%M BJT')}")
    print(f"  * Market Open     : {w_info['utc_open'].strftime('%H:%M UTC')}")
    print("=" * 80)
