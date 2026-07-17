"""
Top 5 Factors Only
ret6h + H7 + BTC1H + H16 + ETH
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
import duckdb, pandas as pd, numpy as np
from backtest.engine import SLTPEngine

DB = 'D:/XNLH/data/market_data_server.duckdb'
con = duckdb.connect(DB, read_only=True)
btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts']); btc = btc.set_index('ts'); btc = btc[btc.index >= '2020-01-01']
btc_1h = con.execute("SELECT ts, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY TS").fetchdf()
btc_1h['ts'] = pd.to_datetime(btc_1h['ts']); btc_1h = btc_1h.set_index('ts'); btc_1h = btc_1h[btc_1h.index >= '2020-01-01']
eth_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='ETH-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
eth_1h['ts'] = pd.to_datetime(eth_1h['ts']); eth_1h = eth_1h.set_index('ts')
fng = con.execute('SELECT ts, value FROM fng_daily ORDER BY ts').fetchdf()
fng['ts'] = pd.to_datetime(fng['ts']); fng = fng.set_index('ts'); fng.columns = ['fng']
con.close()

close=btc['close']; vol=btc['vol']; ret=close.pct_change(); high=btc['high']; low=btc['low']
vol_ma=vol.rolling(20).mean(); vol_ratio=vol/vol_ma
fng_aligned=fng['fng'].reindex(btc.index,method='ffill').shift(1)

# 1. ret6h
s1=pd.Series(0,index=btc.index,dtype=int);i=100;le=-999
while i<len(btc)-5:
    if ret.iloc[i]<-0.03:
        if i-le>5:
            for j in range(5):s1.iloc[i+j]=1
        le=min(i+5,len(s1)-1);i+=5
    else:i+=1

# 2. H7: FNG<25 + 跌3%
s2=pd.Series(0,index=btc.index,dtype=int)
for i in range(100,len(btc)-6):
    if not np.isnan(fng_aligned.iloc[i]) and fng_aligned.iloc[i]<25 and ret.iloc[i]<-0.03:
        for j in range(5):s2.iloc[i+j]=1

# 3. BTC1H drop 3% lag8h
btc1h_ret=btc_1h['close'].pct_change()
btc1h_led=btc1h_ret.shift(8).reindex(btc.index,method='ffill')
s3=pd.Series(0,index=btc.index,dtype=int);i=100;le=-999
while i<len(btc)-5:
    if not np.isnan(btc1h_led.iloc[i]) and btc1h_led.iloc[i]<-0.03:
        if i-le>5:
            for j in range(5):s3.iloc[i+j]=1
        le=min(i+5,len(s3)-1);i+=5
    else:i+=1

# 4. H16: 下跌减速
ret_3=close.pct_change(3);ret_6=close.pct_change(6)
s4=pd.Series(0,index=btc.index,dtype=int)
for i in range(100,len(btc)-6):
    if ret_3.iloc[i]<-0.02 and ret_6.iloc[i]<-0.05:
        if abs(ret_3.iloc[i])<abs(ret_6.iloc[i]-ret_3.iloc[i])*0.5:
            for j in range(5):s4.iloc[i+j]=1

# 5. ETH crash 4% lag1h
eth_ret=eth_1h['close'].pct_change()
eth_led=eth_ret.shift(1).reindex(btc.index,method='ffill')
s5=pd.Series(0,index=btc.index,dtype=int);i=100;le=-999
while i<len(btc)-5:
    if not np.isnan(eth_led.iloc[i]) and eth_led.iloc[i]<-0.04:
        if i-le>5:
            for j in range(5):s5.iloc[i+j]=1
        le=min(i+5,len(s5)-1);i+=5
    else:i+=1

sigs={'ret6h':s1,'H7':s2,'BTC1H':s3,'H16':s4,'ETH':s5}

# Combos
sig_any=pd.Series(0,index=btc.index,dtype=int)
sig_maj2=pd.Series(0,index=btc.index,dtype=int)
for i in range(len(btc)):
    longs=sum(1 for s in sigs.values() if s.iloc[i]==1)
    if longs>=1:sig_any.iloc[i]=1
    if longs>=2:sig_maj2.iloc[i]=1

engine=SLTPEngine(fixed_sl=0,trailing_sl=0,take_profit=0,pos_size=0.5,fee=0.0002,slippage=0.0005,max_hold=6,leverage=4.0)

print('='*80)
print('  Top 5 Factors: ret6h + H7 + BTC1H + H16 + ETH')
print('='*80)

# Individual
print('\n  Individual:')
hdr='  {:<12} {:>8} {:>8} {:>6} {:>6} {:>7} {:>8}'.format('Factor','Ret%','MDD','PF','WR','N','Sharpe')
print(hdr); print('  '+'-'*65)
for name,sig in sigs.items():
    st,_,eq=engine.run(btc,sig)
    eq_m=eq.copy(); eq_m.index=pd.to_datetime(eq_m.index)
    d=eq_m.resample('D').last().pct_change().dropna()
    sh=d.mean()/d.std()*np.sqrt(365) if len(d)>5 else 0
    print('  {:<12} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}'.format(
        name,st['TotalRet%'],st['MDD%'],st['PF'],st['WR%'],st['Trades'],sh))

# Combos
print('\n  Combos:')
print(hdr); print('  '+'-'*65)
for name,sig in [('Any(>=1)',sig_any),('Majority(>=2)',sig_maj2)]:
    st,_,eq=engine.run(btc,sig)
    eq_m=eq.copy(); eq_m.index=pd.to_datetime(eq_m.index)
    d=eq_m.resample('D').last().pct_change().dropna()
    sh=d.mean()/d.std()*np.sqrt(365) if len(d)>5 else 0
    final=eq.iloc[-1]*470
    print('  {:<12} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}  ${:.0f}'.format(
        name,st['TotalRet%'],st['MDD%'],st['PF'],st['WR%'],st['Trades'],sh,final))

# Year-by-year for best
print('\n  Majority(>=2) Year-by-Year:')
hdr_y='  {:<6} {:>8} {:>8} {:>6} {:>6} {:>7} {:>8}'.format('Year','Ret%','MDD','PF','WR','N','Sharpe')
print(hdr_y); print('  '+'-'*60)
for year in range(2020,2027):
    start=f'{year}-01-01'; end=f'{year+1}-01-01' if year<2026 else '2027-01-01'
    btc_y=btc[(btc.index>=start)&(btc.index<end)]
    sig_y=sig_maj2[(sig_maj2.index>=start)&(sig_maj2.index<end)]
    if len(btc_y)==0 or sig_y.sum()==0:continue
    s,_,eq_y=engine.run(btc_y,sig_y)
    eq_y2=eq_y.copy(); eq_y2.index=pd.to_datetime(eq_y2.index)
    d=eq_y2.resample('D').last().pct_change().dropna()
    sh=d.mean()/d.std()*np.sqrt(365) if len(d)>5 else 0
    print('  {:<6} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}'.format(
        year,s['TotalRet%'],s['MDD%'],s['PF'],s['WR%'],s['Trades'],sh))

# Monthly
st,_,eq=engine.run(btc,sig_maj2)
eq_m=eq.copy(); eq_m.index=pd.to_datetime(eq_m.index)
print('\n  Monthly (Majority>=2):')
prev=1.0
for ts,val in eq_m.resample('ME').last().items():
    ret_pct=(val/prev-1)*100
    bar='+'*max(0,int(ret_pct/3)) if ret_pct>0 else '-'*max(0,int(-ret_pct/3))
    print(f'    {ts.strftime("%Y-%m")} {ret_pct:>+7.1f}%  {bar}')
    prev=val

# Factor contribution
print('\n  Factor Contribution:')
tdf=SLTPEngine.trades_to_df(engine.run(btc,sig_maj2)[1])
hdr_f='  {:<12} {:>6} {:>10} {:>8} {:>10}'.format('Factor','N','AvgRet%','WR%','TotalRet%')
print(hdr_f); print('  '+'-'*50)
for fname,fsig in sigs.items():
    ft=[]
    for _,t in tdf.iterrows():
        ei=int(t['entry_idx'])
        if ei>0 and ei-1<len(fsig) and fsig.iloc[ei-1]==1:ft.append(t['return_pct'])
    if ft:
        ft=np.array(ft)
        print('  {:<12} {:>6} {:>+9.2f}% {:>7.0f}% {:>+9.1f}%'.format(
            fname,len(ft),ft.mean(),(ft>0).mean()*100,ft.sum()))

final=eq.iloc[-1]*470; peak=eq.max()*470
print(f'\n  $470: Peak=${peak:.0f} Final=${final:.0f} Profit=${final-470:.0f} Multiple={final/470:.1f}x')
print('='*80)
