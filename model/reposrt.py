# ICT SMC Report Generator (4H Chart)
# Author: GPT-5

import pandas as pd
import numpy as np
import ccxt
from fpdf import FPDF
from datetime import datetime

# ======== 1. 데이터 불러오기 ========
def fetch_ohlcv(symbol="BTC/USDT", timeframe="4h", limit=200):
    exchange = ccxt.binance()
    data = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    df = pd.DataFrame(data, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["time"] = pd.to_datetime(df["timestamp"], unit="ms")
    return df

# ======== 2. SMC 분석 ========

def detect_structure(df):
    df["HH"] = (df["high"] > df["high"].shift(1)) & (df["high"] > df["high"].shift(-1))
    df["LL"] = (df["low"] < df["low"].shift(1)) & (df["low"] < df["low"].shift(-1))
    return df

def find_fvg(df):
    fvg_zones = []
    for i in range(2, len(df)):
        if df["low"][i] > df["high"][i-2]:
            fvg_zones.append(("bullish", df["high"][i-2], df["low"][i]))
        elif df["high"][i] < df["low"][i-2]:
            fvg_zones.append(("bearish", df["high"][i], df["low"][i-2]))
    return fvg_zones

def find_liquidity_sweeps(df):
    sweeps = []
    for i in range(2, len(df)):
        if df["high"][i] > df["high"][i-1] and df["close"][i] < df["high"][i-1]:
            sweeps.append(("high_sweep", df["time"][i], df["high"][i]))
        elif df["low"][i] < df["low"][i-1] and df["close"][i] > df["low"][i-1]:
            sweeps.append(("low_sweep", df["time"][i], df["low"][i]))
    return sweeps

# ======== 3. 진입 / 익절 포인트 ========

def entry_exit_points(df, fvg, sweeps):
    entries = []
    for t, zone in enumerate(fvg):
        kind, high, low = zone
        if kind == "bearish":
            entries.append({"type": "Short", "entry": (high+low)/2, "tp": low - (high-low), "sl": high})
        else:
            entries.append({"type": "Long", "entry": (high+low)/2, "tp": high + (high-low), "sl": low})
    return entries

# ======== 4. 리포트 생성 ========

def generate_pdf(symbol, entries, sweeps, fvg_zones):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)
    pdf.cell(200, 10, txt=f"ICT SMC Report ({symbol})", ln=True, align="C")
    pdf.cell(200, 10, txt=f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}", ln=True, align="C")

    pdf.ln(10)
    pdf.set_font("Arial", "B", 12)
    pdf.cell(200, 10, txt="[FVG Zones]", ln=True)
    pdf.set_font("Arial", size=11)
    for z in fvg_zones[-5:]:
        pdf.cell(200, 8, txt=f"{z[0].upper()} FVG: {z[1]} ~ {z[2]}", ln=True)

    pdf.ln(8)
    pdf.set_font("Arial", "B", 12)
    pdf.cell(200, 10, txt="[Liquidity Sweeps]", ln=True)
    pdf.set_font("Arial", size=11)
    for s in sweeps[-5:]:
        pdf.cell(200, 8, txt=f"{s[0]} at {s[1]} | price={s[2]}", ln=True)

    pdf.ln(8)
    pdf.set_font("Arial", "B", 12)
    pdf.cell(200, 10, txt="[Entry / Take-Profit / Stop-Loss]", ln=True)
    pdf.set_font("Arial", size=11)
    for e in entries[-5:]:
        pdf.cell(200, 8, txt=f"{e['type']} | Entry={e['entry']:.2f} | TP={e['tp']:.2f} | SL={e['sl']:.2f}", ln=True)

    pdf.output("ICT_SMC_Report.pdf")

# ======== 5. 실행 ========

if __name__ == "__main__":
    symbol = "SOL/USDT"
    df = fetch_ohlcv(symbol)
    df = detect_structure(df)
    fvg_zones = find_fvg(df)
    sweeps = find_liquidity_sweeps(df)
    entries = entry_exit_points(df, fvg_zones, sweeps)
    generate_pdf(symbol, entries, sweeps, fvg_zones)
    print("✅ ICT SMC Report 생성 완료: ICT_SMC_Report.pdf")
