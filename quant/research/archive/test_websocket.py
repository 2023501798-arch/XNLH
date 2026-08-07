"""
Test OKX WebSocket — 用requests库测试连通性
"""
import json
import websocket
import time
import ssl

WS_URL = "wss://ws.okx.com:8443/ws/v5/public"

subscribe_msg = {
    "op": "subscribe",
    "args": ["trades:BTC-USDT-SWAP"]
}

count = 0
max_count = 20

def on_message(ws, message):
    global count
    data = json.loads(message)
    if 'event' in data:
        print(f'  Event: {data}')
        return
    if 'data' in data:
        for trade in data['data']:
            count += 1
            print(f'  [{count}] {trade.get("instId","?")} px={trade.get("px","?")} sz={trade.get("sz","?")} side={trade.get("side","?")}')
            if count >= max_count:
                ws.close()
                return

def on_error(ws, error):
    print(f'Error: {error}')

def on_close(ws, close_status, close_msg):
    print(f'Closed')

def on_open(ws):
    print('Connected!')
    ws.send(json.dumps(subscribe_msg))
    print(f'Subscribed to trades:BTC-USDT-SWAP')

if __name__ == '__main__':
    print(f'Connecting to {WS_URL}...')
    ws = websocket.WebSocketApp(
        WS_URL,
        on_open=on_open,
        on_message=on_message,
        on_error=on_error,
        on_close=on_close,
        header=['User-Agent: XNLH/1.0'],
    )
    ws.run_forever(
        sslopt={"cert_reqs": ssl.CERT_NONE},
        ping_interval=15,
        ping_timeout=10,
    )
