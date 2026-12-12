import urllib.request, urllib.parse, json, time, os, sys, threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from datetime import datetime

sys.stdout.reconfigure(line_buffering=True)
BASE, TOKEN, CHAT_ID = "https://fapi.binance.com", "9061084679:AAFBWmomCneTRndwCcUfViukqYAXQZmArGE", "1729860544"
sent_signals = {}

class KeepAlive(BaseHTTPRequestHandler):
    def do_GET(self): self.send_response(200); self.end_headers(); self.wfile.write(b"Binance Scanner is Running 24/7!")
    def do_HEAD(self): self.send_response(200); self.end_headers()

def get_json(url, params=None):
    if params: url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as res: return json.loads(res.read().decode("utf-8"))

def send_tg(msg):
    data = json.dumps({"chat_id": CHAT_ID, "text": msg, "parse_mode": "HTML"}).encode("utf-8")
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data, headers={"Content-Type": "application/json"})
    try: urllib.request.urlopen(req, timeout=10); print("Telegram message sent!")
    except Exception as e: print("TG Error:", e)

def ema(vals, p):
    k, res = 2 / (p + 1), [vals[0]]
    for v in vals[1:]: res.append(v * k + res[-1] * (1 - k))
    return res

def get_klines(sym, tf, limit=100):
    return get_json(f"{BASE}/fapi/v1/klines", {"symbol": sym, "interval": tf, "limit": limit})[:-1]

def calc_macd(closes):
    if len(closes) < 35: return None, None
    m = [a - b for a, b in zip(ema(closes, 12), ema(closes, 26))]
    return m, ema(m, 9)

def check_trendline(klines, is_long, max_lookback=60):
    recent, s = klines[-max_lookback:], (1 if is_long else -1)
    n = len(recent)
    if n < 15: return False
    pts, closes = [float(x[2 if is_long else 3]) for x in recent], [float(x[4]) for x in recent]
    pivots = [(i, pts[i]) for i in range(2, n - 2) if all(s * pts[i] >= s * pts[i + d] for d in (-2, -1, 1, 2))]
    for idx2 in range(len(pivots) - 1, 0, -1):
        i2, p2 = pivots[idx2]
        for idx1 in range(idx2 - 1, -1, -1):
            i1, p1 = pivots[idx1]
            if (i2 - i1) < 3 or s * p2 >= s * p1: continue
            slope = (p2 - p1) / (i2 - i1)
            l_prev, l_curr = p1 + slope * (n - 2 - i1), p1 + slope * (n - 1 - i1)
            if s * closes[-2] <= s * l_prev and s * closes[-1] > s * l_curr:
                if all(s * closes[k] <= s * (p1 + slope * (k - i1)) for k in range(i1 + 1, n - 1)): return True
    return False

def check(sym, is_long):
    s = 1 if is_long else -1
    m15, s15 = calc_macd([float(x[4]) for x in get_klines(sym, "15m")])
    if not m15 or not (s * m15[-1] > s * s15[-1] and s * m15[-1] > s * m15[-2]): return None
    k3 = get_klines(sym, "3m")
    if len(k3) < 35: return None
    c_time, sig_key = k3[-1][0], (sym, "LONG" if is_long else "SHORT")
    if sent_signals.get(sig_key) == c_time: return None
    m3, s3 = calc_macd([float(x[4]) for x in k3])
    if not m3: return None
    macd_x, tl_b = (s * m3[-2] <= s * s3[-2] and s * m3[-1] > s * s3[-1]), check_trendline(k3, is_long)
    if macd_x or tl_b:
        sent_signals[sig_key] = c_time
        return " + ".join([r for r, ok in [("3m MACD", macd_x), ("3m TRENDLINE", tl_b)] if ok])
    return None

def run():
    try:
        t = datetime.now().strftime("%H:%M:%S")
        print(f"\n[{t}] Scanning...")
        valid = {x["symbol"] for x in get_json(f"{BASE}/fapi/v1/exchangeInfo")["symbols"] if x["quoteAsset"] == "USDT" and x["contractType"] == "PERPETUAL" and x["status"] == "TRADING"}
        tickers = get_json(f"{BASE}/fapi/v1/ticker/24hr")
        longs = [x["symbol"] for x in tickers if x["symbol"] in valid and float(x["priceChangePercent"]) >= 12]
        shorts = [x["symbol"] for x in tickers if x["symbol"] in valid and float(x["priceChangePercent"]) <= -12]
        print(f"Watchlist -> Longs (+12%): {len(longs)} | Shorts (-12%): {len(shorts)}")
        fl, fs = [], []
        for syms, is_l, out in ((longs, True, fl), (shorts, False, fs)):
            for sym in syms:
                try:
                    if (r := check(sym, is_l)): out.append((sym, r))
                    time.sleep(0.2)
                except Exception: pass
        if fl or fs:
            msg = f"<b>BINANCE 3m SIGNAL</b>\nTime: {t} UTC\n\n"
            if fl: msg += "<b>LONG (15m UP):</b>\n" + "".join(f"- #{s} ({r})\n" for s, r in fl) + "\n"
            if fs: msg += "<b>SHORT (15m DOWN):</b>\n" + "".join(f"- #{s} ({r})\n" for s, r in fs)
            print(msg.replace("<b>", "").replace("</b>", "")); send_tg(msg)
        else: print("No new signal.")
    except Exception as e: print("ERROR:", e)

if __name__ == "__main__":
    threading.Thread(target=lambda: HTTPServer(("0.0.0.0", int(os.environ.get("PORT", 8080))), KeepAlive).serve_forever(), daemon=True).start()
    print("Scanner Started on Cloud Server!")
    send_tg("✅ <b>Binance Scanner Started!</b>\n15m MACD + 3m MACD / Dynamic Trendline Live 24/7.")
    while True:
        run()
        time.sleep(180 - (time.time() % 180) + 2)
