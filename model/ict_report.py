# ICT/SMC 4H Report Generator - PyQt6 GUI (Text Output Only)
# Req: pip install PyQt6 ccxt pandas

import sys, os
from datetime import datetime
import pandas as pd
import numpy as np
from PyQt6.QtGui import QTextCharFormat, QColor, QTextCursor
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QFileDialog, QMessageBox, QCheckBox, QTextEdit
)
from PyQt6.QtCore import Qt

def append_color(edit, text, color="#22aa22"):
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color))
    c = edit.textCursor()
    c.movePosition(QTextCursor.MoveOperation.End)
    c.insertText(text, fmt)
    c.insertText("\n")
    edit.setTextCursor(c)

# -------- Data --------
def fetch_ohlcv_binance(symbol="BTC/USDT", timeframe="4h", limit=500):
    import ccxt
    ex = ccxt.binance()
    raw = ex.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    df = pd.DataFrame(raw, columns=["ts","open","high","low","close","volume"])
    df["time"] = pd.to_datetime(df["ts"], unit="ms")
    df = df[["time","open","high","low","close","volume"]]
    num = ["open","high","low","close","volume"]
    df[num] = df[num].astype("float64")
    return df

def load_csv(path):
    df = pd.read_csv(path)
    if "time" not in df.columns and "timestamp" in df.columns:
        df["time"] = pd.to_datetime(df["timestamp"], unit="ms")
    if "time" not in df.columns:
        raise ValueError("CSV에 time 또는 timestamp(ms) 필요")
    need = ["time","open","high","low","close","volume"]
    for c in need:
        if c not in df.columns: raise ValueError(f"CSV 컬럼 누락: {c}")
    df = df[need].copy()
    df["time"] = pd.to_datetime(df["time"], errors="coerce")
    num = ["open","high","low","close","volume"]
    df[num] = df[num].astype("float64")
    return df

# -------- SMC --------
def detect_swings(df, left=2, right=2):
    hh = np.full(len(df), False)
    ll = np.full(len(df), False)
    for i in range(left, len(df)-right):
        if df["high"].iloc[i] == max(df["high"].iloc[i-left:i+right+1]): hh[i] = True
        if df["low"].iloc[i]  == min(df["low"].iloc[i-left:i+right+1]):  ll[i] = True
    out = df.copy(); out["HH"], out["LL"] = hh, ll
    return out

def market_bias(df):
    sw = df[(df["HH"]) | (df["LL"])].tail(10)
    if len(sw) < 4: return "neutral"
    last_high = sw[sw["HH"]]["high"].tail(2).values
    last_low  = sw[sw["LL"]]["low"].tail(2).values
    up = len(last_high)>=2 and last_high[-1]>last_high[-2] and len(last_low)>=2 and last_low[-1]>last_low[-2]
    down = len(last_high)>=2 and last_high[-1]<last_high[-2] and len(last_low)>=2 and last_low[-1]<last_low[-2]
    if up and not down: return "bullish"
    if down and not up: return "bearish"
    return "neutral"

def find_liquidity_sweeps(df):
    out = []
    for i in range(2, len(df)):
        ph, pl = df["high"].iloc[i-1], df["low"].iloc[i-1]
        if df["high"].iloc[i] > ph and df["close"].iloc[i] < ph:
            out.append(("상단 SWEEP", df["time"].iloc[i], float(df["high"].iloc[i])))
        if df["low"].iloc[i] < pl and df["close"].iloc[i] > pl:
            out.append(("하단 SWEEP",  df["time"].iloc[i], float(df["low"].iloc[i])))

    return out

def find_fvg(df):
    zones = []
    for i in range(2, len(df)):
        if df["low"].iloc[i] > df["high"].iloc[i-2]:
            zones.append(("상승", float(df["high"].iloc[i-2]), float(df["low"].iloc[i])))
        if df["high"].iloc[i] < df["low"].iloc[i-2]:
            zones.append(("하락", float(df["high"].iloc[i]), float(df["low"].iloc[i-2])))
    return zones

def propose_trades(fvg_zones, bias):
    if not fvg_zones: return []
    z = fvg_zones[-6:]
    entries = []
    for kind, a, b in z:
        hi, lo = (max(a,b), min(a,b))
        mid = (hi+lo)/2; size = hi-lo
        if kind=="bearish":
            entries.append({"type":"Short","entry":mid,"sl":hi,"tp1":lo-size*0.5,"tp2":lo-size*1.0,"ref":"Bearish FVG mid"})
        else:
            entries.append({"type":"Long","entry":mid,"sl":lo,"tp1":hi+size*0.5,"tp2":hi+size*1.0,"ref":"Bullish FVG mid"})
    if bias=="bearish": entries.sort(key=lambda x: 0 if x["type"]=="Short" else 1)
    elif bias=="bullish": entries.sort(key=lambda x: 0 if x["type"]=="Long" else 1)
    return entries
# -------- BOS & Order Block 추가 --------
def detect_bos(df, swing_lookback=20):
    """간단 BOS: 최근 swing high/low 돌파 후 종가가 돌파 방향 유지."""
    bos = []
    for i in range(swing_lookback, len(df)):
        window = df.iloc[i-swing_lookback:i]
        sh = window["high"].max()
        sl = window["low"].min()
        # 상방 BOS
        if df["high"].iloc[i] > sh and df["close"].iloc[i] > sh:
            bos.append(("bullish_bos", i, df["time"].iloc[i], float(sh)))
        # 하방 BOS
        if df["low"].iloc[i] < sl and df["close"].iloc[i] < sl:
            bos.append(("bearish_bos", i, df["time"].iloc[i], float(sl)))
    return bos

def detect_order_blocks(df, bos_list, back=15):
    """
    Bullish OB: 상방 BOS 직전 마지막 음봉 → 영역 [open, low]
    Bearish OB: 하방 BOS 직전 마지막 양봉 → 영역 [high, open]
    """
    obs = []
    for kind, idx, t, ref in bos_list:
        start = max(0, idx-back)
        pre = df.iloc[start:idx]
        if kind == "bullish_bos":
            # 마지막 음봉
            candidates = pre[pre["close"] < pre["open"]]
            if len(candidates) == 0: continue
            last = candidates.iloc[-1]
            zone_lo = float(min(last["open"], last["low"]))   # 보수적
            zone_hi = float(max(last["open"], last["low"]))
            obs.append({
                "type":"상승 OB", "time": t,
                "zone_low": round(zone_lo,4), "zone_high": round(zone_hi,4),
                "ref":"last down candle before BOS"
            })
        else:
            # 마지막 양봉
            candidates = pre[pre["close"] > pre["open"]]
            if len(candidates) == 0: continue
            last = candidates.iloc[-1]
            zone_lo = float(min(last["high"], last["open"]))
            zone_hi = float(max(last["high"], last["open"]))
            obs.append({
                "type":"하락 OB", "time": t,
                "zone_low": round(zone_lo,4), "zone_high": round(zone_hi,4),
                "ref":"last up candle before BOS"
            })
    return obs

# -------- GUI --------
class App(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ICT/SMC 4H Report (Text Output)")
        self.setGeometry(200, 200, 900, 560)

        root = QVBoxLayout()

        r1 = QHBoxLayout()
        self.symbol = QLineEdit("SOL/USDT")
        self.timeframe = QComboBox(); self.timeframe.addItems(["4h"]); self.timeframe.addItems(["1h"])
        self.timeframe.addItems(["15m"]); self.timeframe.addItems(["5m"]); self.timeframe.addItems(["1m"])
        self.limit = QLineEdit("500")
        r1.addWidget(self._l("Symbol")); r1.addWidget(self.symbol)
        r1.addWidget(self._l("TF")); r1.addWidget(self.timeframe)
        r1.addWidget(self._l("Limit")); r1.addWidget(self.limit)
        root.addLayout(r1)

        r2 = QHBoxLayout()
        self.use_csv = QCheckBox("CSV 사용")
        self.csv_path = QLineEdit("")
        self.btn_browse = QPushButton("파일 선택"); self.btn_browse.clicked.connect(self.select_csv)
        r2.addWidget(self.use_csv); r2.addWidget(self.csv_path); r2.addWidget(self.btn_browse)
        root.addLayout(r2)

        self.run_btn = QPushButton("분석 실행"); self.run_btn.clicked.connect(self.run)
        root.addWidget(self.run_btn)

        self.out = QTextEdit(); self.out.setReadOnly(True)
        root.addWidget(self.out)

        self.setLayout(root)

    def _l(self, t):
        lab = QLabel(t); lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter); return lab

    def select_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "CSV 선택", "", "CSV Files (*.csv)")
        if path:
            self.csv_path.setText(path); self.use_csv.setChecked(True)

    def run(self):
        try:
            symbol = self.symbol.text().strip()
            tf = self.timeframe.currentText()
            limit = int(self.limit.text())
            if self.use_csv.isChecked():
                if not os.path.isfile(self.csv_path.text()): raise ValueError("CSV 경로 오류")
                df = load_csv(self.csv_path.text())
            else:
                df = fetch_ohlcv_binance(symbol, tf, limit)

            if len(df) < 10: raise ValueError("최소 10개 캔들 필요")

            df = df.sort_values("time").reset_index(drop=True)
            df = detect_swings(df)
            bias = market_bias(df)
            sweeps = find_liquidity_sweeps(df)
            fvgs = find_fvg(df)
            bos_list = detect_bos(df, swing_lookback=20)
            ob_list = detect_order_blocks(df, bos_list, back=15)

            trades = propose_trades(fvgs, bias)

            lines = []
            lines.append(f"ICT/SMC Report - {symbol} ({tf})")
            lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
            lines.append(f"Range: {df['time'].iloc[0]} → {df['time'].iloc[-1]}")
            lines.append(f"Market bias: {bias}")
            lines.append("")
            lines.append("[Liquidity Sweeps] (latest 10)")
            for t in sweeps[-3:]:
                lines.append(f"{t[0]} {t[2]:.4f}")
            if not sweeps: lines.append("- none")
            lines.append("")
            lines.append("[FVG Zones] (latest 10)")
            for k,a,b in fvgs[-3:]:
                lo, hi = min(a,b), max(a,b)
                lines.append(f"{k.upper()} FVG: {lo:.4f} ~ {hi:.4f}")
            if not fvgs: lines.append("- none")
            lines.append("")
            lines.append("[OB] (latest 6)")
            for ob in ob_list[-3:]:
                lines.append(f"{ob['type']}: {ob['zone_low']:.4f} ~ {ob['zone_high']:.4f} | at {ob['time']} | {ob['ref']}")
            if not ob_list: lines.append("- none")
            lines.append("")
            lines.append("[Proposed Entries / TP / SL]")
            for e in trades:
                lines.append(f"{e['type']}: 진입가격: {e['entry']:.4f} | TP1={e['tp1']:.4f} | TP2={e['tp2']:.4f} | SL={e['sl']:.4f} | {e['ref']}")
            if not trades: lines.append("- none")

            self.out.setPlainText("\n".join(lines))

        except Exception as e:
            QMessageBox.critical(self, "에러", str(e))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = App()
    w.show()
    sys.exit(app.exec())
