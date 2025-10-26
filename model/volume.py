# Volume Profile - Supply/Demand GUI (H4 default)
# Req: pip install PyQt6 ccxt pandas numpy matplotlib

import sys, os
from datetime import datetime
import numpy as np
import pandas as pd
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QFileDialog, QMessageBox, QCheckBox, QTextEdit, QSpinBox, QDoubleSpinBox
)
from PyQt6.QtCore import Qt
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

# ---------------- Data loaders ----------------
def fetch_ohlcv_binance(symbol="BTC/USDT", timeframe="4h", limit=500):
    import ccxt, pandas as pd
    ex = ccxt.binance()
    raw = ex.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    df = pd.DataFrame(raw, columns=["ts","open","high","low","close","volume"])
    df["time"] = pd.to_datetime(df["ts"], unit="ms")

    df = df[["time","open","high","low","close","volume"]]
    num = ["open","high","low","close","volume"]
    df[num] = df[num].astype("float64")          # 숫자만 캐스팅
    return df

def load_csv(path):
    import pandas as pd
    df = pd.read_csv(path)
    if "time" not in df.columns and "timestamp" in df.columns:
        df["time"] = pd.to_datetime(df["timestamp"], unit="ms")
    if "time" not in df.columns:
        raise ValueError("CSV에 time 또는 timestamp(ms) 필요")

    need = ["time","open","high","low","close","volume"]
    df = df[need].copy()
    df["time"] = pd.to_datetime(df["time"], errors="coerce")
    num = ["open","high","low","close","volume"]
    df[num] = df[num].astype("float64")
    return df

# ---------------- Volume Profile core ----------------
def volume_profile_ohlcv(df: pd.DataFrame, bins: int = 80):
    """캔들 고저 범위를 가격 구간으로 나누고, 각 구간에 캔들 볼륨을 '겹친 길이 비율'로 분배."""
    lo = df["low"].min()
    hi = df["high"].max()
    if hi <= lo:
        hi = lo + 1e-6
    edges = np.linspace(lo, hi, bins+1)
    centers = (edges[:-1] + edges[1:]) / 2.0
    vol = np.zeros(bins, dtype=float)

    for _, row in df.iterrows():
        c_lo, c_hi = float(row["low"]), float(row["high"])
        v = float(row["volume"])
        if c_hi <= c_lo or v <= 0:
            # range 0 → 가장 가까운 bin에 전량
            idx = np.argmin(np.abs(centers - float(row["close"])))
            vol[idx] += v
            continue
        # 각 bin 구간과 캔들 구간의 overlap 길이를 구해 가중 분배
        for i in range(bins):
            seg_lo, seg_hi = edges[i], edges[i+1]
            ol_lo = max(seg_lo, c_lo)
            ol_hi = min(seg_hi, c_hi)
            overlap = max(0.0, ol_hi - ol_lo)
            if overlap > 0:
                vol[i] += v * (overlap / (c_hi - c_lo))
    return centers, vol

def value_area_from_poc(centers, vol, value_area_ratio=0.70):
    """POC에서 시작해 양방향으로 높은 볼륨 bin을 추가하며 누적 비중이 설정값에 도달할 때 경계 산출."""
    total = vol.sum()
    if total <= 0:
        return None, None, None
    poc_idx = int(np.argmax(vol))
    used = np.zeros_like(vol, dtype=bool)
    used[poc_idx] = True
    cum = vol[poc_idx]
    l = poc_idx - 1
    r = poc_idx + 1
    while cum / total < value_area_ratio and (l >= 0 or r < len(vol)):
        left_v = vol[l] if l >= 0 else -1
        right_v = vol[r] if r < len(vol) else -1
        if right_v >= left_v:
            if r < len(vol): used[r] = True; cum += vol[r]; r += 1
        else:
            if l >= 0: used[l] = True; cum += vol[l]; l -= 1
    poc = centers[poc_idx]
    vah = centers[np.where(used)[0].max()]
    val = centers[np.where(used)[0].min()]
    return poc, vah, val

def hln_detection(vol, k=1.0):
    """HVN/LVN 간단 검출: 평균±k*표준편차 기준 상·하 구간."""
    m = vol.mean()
    s = vol.std() if vol.std() > 0 else 1e-9
    hvn_idx = np.where(vol >= m + k*s)[0]
    lvn_idx = np.where(vol <= m - k*s)[0]
    return hvn_idx, lvn_idx

def supply_demand_zones(centers, vol, hvn_idx, lvn_idx, n=3):
    """수급적 관점 힌트: LVN은 주로 '반전 경계(공급/수요)'. 상단 LVN → 공급, 하단 LVN → 수요."""
    if len(lvn_idx) == 0:
        return [], []
    # 상단/하단 구간 분리
    mid_price = np.median(centers)
    demand = centers[lvn_idx[centers[lvn_idx] <= mid_price]]
    supply = centers[lvn_idx[centers[lvn_idx] > mid_price]]
    demand = np.sort(demand)[:n].tolist()          # 하단부 LVN n개
    supply = np.sort(supply)[-n:].tolist()[::-1]   # 상단부 LVN n개
    return supply, demand

# ---------------- GUI ----------------
class VPWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Volume Profile - Supply/Demand (H4)")
        self.setGeometry(200, 120, 1100, 680)

        root = QVBoxLayout()

        # Controls
        ctrl = QHBoxLayout()
        self.symbol = QLineEdit("SOL/USDT")
        self.tf = QComboBox(); self.tf.addItems(["4h","1h","15m","1d"])
        self.limit = QSpinBox(); self.limit.setRange(100, 2000); self.limit.setValue(500)
        self.bins = QSpinBox(); self.bins.setRange(20, 300); self.bins.setValue(80)
        self.va = QDoubleSpinBox(); self.va.setRange(0.5, 0.95); self.va.setSingleStep(0.01); self.va.setValue(0.70)
        self.std_k = QDoubleSpinBox(); self.std_k.setRange(0.1, 3.0); self.std_k.setSingleStep(0.1); self.std_k.setValue(1.0)
        self.use_csv = QCheckBox("CSV")
        self.csv_path = QLineEdit(""); self.csv_btn = QPushButton("열기")
        self.csv_btn.clicked.connect(self.pick_csv)
        self.run_btn = QPushButton("실행")
        self.run_btn.clicked.connect(self.run)

        items = [
            ("Symbol", self.symbol),
            ("TF", self.tf),
            ("Limit", self.limit),
            ("Bins", self.bins),
            ("VA%", self.va),
            ("σ-k", self.std_k),
            ("CSV", self.use_csv),
            ("", self.csv_path),
            ("", self.csv_btn),
            ("", self.run_btn),
        ]
        for lab, w in items:
            if lab:
                lbl = QLabel(lab); lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter); ctrl.addWidget(lbl)
            ctrl.addWidget(w)
        root.addLayout(ctrl)

        # Plot
        self.fig = Figure(figsize=(6,5))
        self.canvas = FigureCanvas(self.fig)
        root.addWidget(self.canvas)

        # Text summary
        self.out = QTextEdit(); self.out.setReadOnly(True)
        root.addWidget(self.out)

        self.setLayout(root)

    def pick_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "CSV 선택", "", "CSV (*.csv)")
        if path:
            self.csv_path.setText(path)
            self.use_csv.setChecked(True)

    def run(self):
        try:
            symbol = self.symbol.text().strip()
            tf = self.tf.currentText()
            limit = int(self.limit.value())
            bins = int(self.bins.value())
            va_ratio = float(self.va.value())
            std_k = float(self.std_k.value())

            if self.use_csv.isChecked():
                df = load_csv(self.csv_path.text())
            else:
                df = fetch_ohlcv_binance(symbol, tf, limit)

            if len(df) < 50:
                raise ValueError("캔들이 최소 50개 필요")

            df = df.sort_values("time").reset_index(drop=True)

            centers, vol = volume_profile_ohlcv(df, bins=bins)
            poc, vah, val = value_area_from_poc(centers, vol, value_area_ratio=va_ratio)
            hvn_idx, lvn_idx = hln_detection(vol, k=std_k)
            supply, demand = supply_demand_zones(centers, vol, hvn_idx, lvn_idx, n=3)

            # -------- Plot --------
            self.fig.clear()
            ax = self.fig.add_subplot(111)
            # 볼륨을 x축, 가격을 y축으로 barh
            ax.barh(centers, vol, height=(centers[1]-centers[0]) * 0.9)
            ax.set_xlabel("Volume")
            ax.set_ylabel("Price")
            ax.invert_yaxis()  # 가격축 위가 고가
            # POC/VAH/VAL 라인
            if poc is not None:
                ax.axhline(poc, linestyle="--", linewidth=1.2)
            if vah is not None:
                ax.axhline(vah, linestyle="--", linewidth=1.0)
            if val is not None:
                ax.axhline(val, linestyle="--", linewidth=1.0)
            # HVN/LVN 포인트 표시
            for i in hvn_idx[:50]:
                ax.plot(vol[i], centers[i], marker="s", markersize=5)
            for i in lvn_idx[:50]:
                ax.plot(vol[i], centers[i], marker="o", markersize=4)

            ax.set_title(f"Volume Profile ({symbol}, {tf})")
            self.fig.tight_layout()
            self.canvas.draw()

            # -------- Text summary --------
            lines = []
            lines.append(f"[Summary] {symbol} / {tf}")
            lines.append(f"Range: {df['time'].iloc[0]} → {df['time'].iloc[-1]}")
            if poc is None:
                lines.append("POC/VA 계산 불가(거래량=0)")
            else:
                lines.append(f"POC: {poc:.4f} | VAH: {vah:.4f} | VAL: {val:.4f} | VA Ratio: {va_ratio:.2f}")
            lines.append("")
            lines.append("[HVN] (상위 분산 구간)")
            if len(hvn_idx)==0: lines.append("- none")
            else:
                hvn_prices = [f"{centers[i]:.4f}" for i in hvn_idx]
                lines.append(", ".join(hvn_prices[:20]))
            lines.append("")
            lines.append("[LVN] (저유동성 경계)")
            if len(lvn_idx)==0: lines.append("- none")
            else:
                lvn_prices = [f"{centers[i]:.4f}" for i in lvn_idx]
                lines.append(", ".join(lvn_prices[:20]))
            lines.append("")
            lines.append("[수급 존 제안]")
            lines.append(f"- 공급(Supply) LVN 상단 n=3: {', '.join([f'{p:.4f}' for p in supply]) if supply else 'none'}")
            lines.append(f"- 수요(Demand) LVN 하단 n=3: {', '.join([f'{p:.4f}' for p in demand]) if demand else 'none'}")
            lines.append("")
            lines.append("[전략 힌트]")
            if poc is not None and val is not None and vah is not None:
                lines.append("- 포지션 빌드: POC 부근 관망, LVN 경계(수요/공급)에서 시그널 확인 후 진입.")
                lines.append("- 이탈 판단: VAL 하회 지속(롱 경계) 또는 VAH 상회 지속(숏 경계) 시 시나리오 수정.")
                lines.append("- 목표 설정: 반대편 VA 경계 또는 인접 HVN 클러스터.")

            self.out.setPlainText("\n".join(lines))

        except Exception as e:
            QMessageBox.critical(self, "에러", str(e))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = VPWindow()
    w.show()
    sys.exit(app.exec())
