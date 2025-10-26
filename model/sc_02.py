# Auto Scale-In Planner (Dataclass 기반)
# PyQt6 GUI Version
# Author: GPT-5

import sys
from dataclasses import dataclass
from typing import List, Optional, Literal
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QComboBox, QPushButton,
    QTableWidget, QTableWidgetItem, QMessageBox
)
from PyQt6.QtCore import Qt

Side = Literal["long", "short"]

@dataclass
class Leg:
    price: float
    weight: float
    leverage: float
    invest: float
    position_value: float
    contracts: float

@dataclass
class PlanSummary:
    side: Side
    avg_entry: float
    avg_leverage: float
    total_invest: float
    total_position_value: float
    legs: List[Leg]

def kelly_from_prr(p: float, rr: float) -> float:
    q = 1 - p
    f = (rr * p - q) / rr
    return max(0.0, f)

def make_weights(n: int, mode: Literal["increasing","decreasing","peak_center"]="increasing") -> List[float]:
    if n <= 0:
        raise ValueError("n>0 필요")
    if mode == "increasing":
        w = [i+1 for i in range(n)]
    elif mode == "decreasing":
        w = list(reversed([i+1 for i in range(n)]))
    else:
        mid = (n-1)/2
        w = [1 + (1 - abs(i - mid)/max(1,mid)) for i in range(n)]
    s = sum(w)
    return [x/s for x in w]

def auto_scale_in(side: Side,
                  total_balance: float,
                  kelly_ratio: Optional[float],
                  price_start: float,
                  price_end: float,
                  num_legs: int,
                  leverage_start: float,
                  leverage_end: float,
                  weight_mode="increasing") -> PlanSummary:

    ratios = make_weights(num_legs, weight_mode)
    step = (price_end - price_start) / (num_legs - 1)
    prices = [round(price_start + step * i, 4) for i in range(num_legs)]
    leverages = [
        round(leverage_start + (leverage_end - leverage_start) * (i / (num_legs - 1)), 2)
        for i in range(num_legs)
    ]

    total_invest = total_balance * kelly_ratio
    legs: List[Leg] = []
    total_pos = w_price = w_lev = 0

    for pr, r, lev in zip(prices, ratios, leverages):
        invest = total_invest * r
        position_value = invest * lev
        contracts = position_value / pr
        legs.append(Leg(pr, r, lev, invest, position_value, contracts))
        total_pos += position_value
        w_price += pr * r
        w_lev += lev * r

    return PlanSummary(side, round(w_price,4), round(w_lev,4), round(total_invest,4), round(total_pos,4), legs)


class ScaleInGUI(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Auto Scale-In Planner (Kelly 기반)")
        self.setGeometry(200, 200, 950, 520)
        layout = QVBoxLayout()

        # ---------------- 입력부 ----------------
        input_layout = QHBoxLayout()

        self.total_balance = QLineEdit("10000")
        self.kelly_ratio = QLineEdit("0.042")
        self.price_start = QLineEdit("193.2")
        self.num_legs = QLineEdit("6")
        self.leverage_start = QLineEdit("15")
        self.leverage_end = QLineEdit("100")
        self.side = QComboBox()
        self.side.addItems(["long", "short"])
        self.weight_mode = QComboBox()
        self.weight_mode.addItems(["increasing", "decreasing", "peak_center"])

        for label, widget in [
            ("총자산", self.total_balance),
            ("켈리비율", self.kelly_ratio),
            ("시작가", self.price_start),
            ("분할수", self.num_legs),
            ("레버리지 시작", self.leverage_start),
            ("레버리지 끝", self.leverage_end),
            ("방향", self.side),
            ("가중모드", self.weight_mode),
        ]:
            box = QVBoxLayout()
            box.addWidget(QLabel(label))
            box.addWidget(widget)
            input_layout.addLayout(box)

        layout.addLayout(input_layout)

        # ---------------- 버튼 ----------------
        self.btn_calc = QPushButton("계산하기")
        self.btn_calc.clicked.connect(self.calculate)
        layout.addWidget(self.btn_calc)

        # ---------------- 결과 테이블 ----------------
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels([
            "가격(USDT)", "가중치(%)", "레버리지",
            "투입금(USDT)", "포지션가치(USDT)", "계약수량"
        ])
        layout.addWidget(self.table)

        # ---------------- 요약 ----------------
        self.summary = QLabel("")
        self.summary.setAlignment(Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.summary)

        self.setLayout(layout)

    def calculate(self):
        try:
            side = self.side.currentText()
            total_balance = float(self.total_balance.text())
            kelly_ratio = float(self.kelly_ratio.text())
            price_start = float(self.price_start.text())
            num_legs = int(self.num_legs.text())
            lev_start = float(self.leverage_start.text())
            lev_end = float(self.leverage_end.text())
            weight_mode = self.weight_mode.currentText()

            # 방향에 따라 종료가 자동 설정
            if side == "long":
                price_end = price_start * 1.1
            else:
                price_end = price_start * 0.9

            plan = auto_scale_in(
                side=side,
                total_balance=total_balance,
                kelly_ratio=kelly_ratio,
                price_start=price_start,
                price_end=price_end,
                num_legs=num_legs,
                leverage_start=lev_start,
                leverage_end=lev_end,
                weight_mode=weight_mode
            )

            self.table.setRowCount(len(plan.legs))
            for i, lg in enumerate(plan.legs):
                values = [
                    f"{lg.price:.2f}",
                    f"{lg.weight*100:.2f}",
                    f"{lg.leverage:.1f}",
                    f"{lg.invest:.2f}",
                    f"{lg.position_value:.2f}",
                    f"{lg.contracts:.4f}",
                ]
                for j, val in enumerate(values):
                    self.table.setItem(i, j, QTableWidgetItem(val))

            text = (
                f"방향: {plan.side.upper()} | 총 투자금(켈리): {plan.total_invest:.2f} USDT\n"
                f"평균 진입가: {plan.avg_entry:.4f} | 평균 레버리지: {plan.avg_leverage:.2f}배\n"
                f"총 포지션 가치: {plan.total_position_value:.2f} USDT "
                f"(총자산 대비 약 {plan.total_position_value/float(self.total_balance.text())*100:.1f}%)\n"
                f"시작가: {price_start} | 종료가(손절·익절 자동): {price_end:.2f}"
            )
            self.summary.setText(text)

        except Exception as e:
            QMessageBox.critical(self, "에러", str(e))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    gui = ScaleInGUI()
    gui.show()
    sys.exit(app.exec())
