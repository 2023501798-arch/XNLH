"""
Test OKX WebSocket on server
"""
import json
import websocket
import ssl
import time

WS_URL = "wss://ws.okx.com:8443/ws/v5/public"

subscribe_msg = {
    "op": "subscribe",
    "args": ["trades:BTC-USDT-SWAP", "trades:ETH-USDT-SWAP"]
}

count = 0
max_count = 30

def on_message(ws, message):
    global count
    data = json.loads(message)
    if 'event' in data:
        print(f'  Event: {data}')
        return
    if 'data' in data:
        for trade in data['data']:
            count += 1
            inst = trade.get('instId', '?')
            px = trade.get('px', '?')
            sz = trade.get('sz', '?')
            side = trade.get('side', '?')
            ts = trade.get('ts', '?')
            print(f'  [{count:3d}] {inst:<18} px={px:<12} sz={sz:<12} side={side:<4} ts={ts}')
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
    print(f'Subscribed to: {subscribe_msg["args"]}')

if __name__ == '__main__':
    print(f'Connecting to {WS_URL}...')
    ws = websocket.WebSocketApp(
        WS_URL,
        on_open=on_open,
        on_message=on_message,
        on_error=on_error,
        on_close=on_close,
    )
    ws.run_forever(
        sslopt={"cert_reqs": ssl.CERT_NONE},
        ping_interval=15,
        ping_timeout=10,
    )
