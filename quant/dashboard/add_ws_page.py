"""
Add WebSocket data page to dashboard.
Run on server: python3 /tmp/add_ws_page.py
"""
import re

# 1. Add API endpoint to app.py
app_path = '/opt/xnlh/quant/dashboard/app.py'
content = open(app_path).read()

ws_endpoint = '''

@app.route('/api/ws_data')
def api_ws_data():
    """WebSocket real-time data."""
    try:
        conn = sqlite3.connect('/opt/xnlh/data/ws_realtime.db')
        conn.row_factory = sqlite3.Row
        stats = {}
        for table in ['trades', 'tickers', 'open_interest', 'funding_rate', 'liquidations']:
            try:
                r = conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()
                stats[table] = r[0]
            except:
                stats[table] = 0
        trades = [dict(r) for r in conn.execute('SELECT * FROM trades ORDER BY ts DESC LIMIT 20').fetchall()]
        tickers = [dict(r) for r in conn.execute('SELECT * FROM tickers ORDER BY ts DESC LIMIT 11').fetchall()]
        oi = [dict(r) for r in conn.execute('SELECT * FROM open_interest ORDER BY ts DESC LIMIT 11').fetchall()]
        conn.close()
    except:
        stats = {}; trades = []; tickers = []; oi = []
    return jsonify({
        'stats': stats, 'trades': trades, 'tickers': tickers, 'oi': oi,
        'timestamp': datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC'),
    })
'''

if 'api_ws_data' not in content:
    # Insert before __main__
    main_idx = content.find("if __name__ == '__main__':")
    if main_idx > 0:
        content = content[:main_idx] + ws_endpoint + '\n' + content[main_idx:]
    open(app_path, 'w').write(content)
    print('Added ws_data endpoint')
else:
    print('ws_data endpoint already exists')

# 2. Update template
tpl_path = '/opt/xnlh/quant/dashboard/templates/index.html'
tpl = open(tpl_path).read()

# Add nav item
if 'ws_data' not in tpl:
    tpl = tpl.replace(
        '<div class="nav-add">',
        '<div class="nav-item" onclick="loadView(\'ws_data\')"><span class="icon">\U0001f4e1</span><span class="label">实时数据</span></div>\n  <div class="nav-add">'
    )

# Add title
tpl = tpl.replace(
    "fomo_shadow:'FOMO Shadow'",
    "fomo_shadow:'FOMO Shadow', ws_data:'实时数据'"
)

# Add renderer before signals renderer
if 'ws_data:' not in tpl:
    ws_renderer = '''  ws_data(d) {
    let html = '<div class="stats-grid">';
    html += '<div class="stat-card"><div class="stat-label">Trades</div><div class="stat-value">' + (d.stats.trades||0).toLocaleString() + '</div></div>';
    html += '<div class="stat-card"><div class="stat-label">Tickers</div><div class="stat-value">' + (d.stats.tickers||0).toLocaleString() + '</div></div>';
    html += '<div class="stat-card"><div class="stat-label">OI</div><div class="stat-value">' + (d.stats.open_interest||0).toLocaleString() + '</div></div>';
    html += '<div class="stat-card"><div class="stat-label">Liquidations</div><div class="stat-value">' + (d.stats.liquidations||0).toLocaleString() + '</div></div>';
    html += '</div>';
    if (d.trades && d.trades.length > 0) {
      html += '<div class="card"><div class="card-header"><h3>最新成交</h3></div><div class="card-body"><table><tr><th>Time</th><th>Symbol</th><th>Price</th><th>Size</th><th>Side</th></tr>';
      d.trades.slice(0,15).forEach(t => {
        const side = t.side === 'buy' ? '<span class="positive">BUY</span>' : '<span class="negative">SELL</span>';
        html += '<tr><td>' + (t.ts||'').slice(11,19) + '</td><td>' + (t.symbol||'').split('-')[0] + '</td><td>' + t.price + '</td><td>' + t.size + '</td><td>' + side + '</td></tr>';
      });
      html += '</table></div></div>';
    }
    if (d.tickers && d.tickers.length > 0) {
      html += '<div class="card"><div class="card-header"><h3>实时行情</h3></div><div class="card-body"><table><tr><th>Symbol</th><th>Last</th><th>Bid</th><th>Ask</th><th>Vol24h</th></tr>';
      d.tickers.forEach(t => {
        html += '<tr><td>' + (t.symbol||'').split('-')[0] + '</td><td>' + t.last + '</td><td>' + t.bid + '</td><td>' + t.ask + '</td><td>' + (t.vol24h||0).toLocaleString() + '</td></tr>';
      });
      html += '</table></div></div>';
    }
    return html;
  },

  signals(d) {'''
    tpl = tpl.replace('  signals(d) {', ws_renderer)

open(tpl_path, 'w').write(tpl)
print('Updated template')
