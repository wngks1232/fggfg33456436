from dataclasses import dataclass, asdict
from typing import List, Optional, Literal, Dict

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
    """
    켈리비율 f* = (b*p - q)/b, 여기서 b=R:R, q=1-p
    p: 승률(0~1), rr: 보상/위험(R:R)
    """
    if not (0 < p < 1) or rr <= 0:
        raise ValueError("p는 (0,1), rr는 >0 이어야 함")
    q = 1 - p
    f = (rr * p - q) / rr
    return max(0.0, f)

def make_weights(n: int, mode: Literal["increasing","decreasing","peak_center"]="increasing") -> List[float]:
    """스케일-인 가중치 벡터 생성"""
    if n <= 0:
        raise ValueError("n>0 필요")
    if mode == "increasing":
        w = [i+1 for i in range(n)]                # 앞 작게 → 뒤 크게
    elif mode == "decreasing":
        w = list(reversed([i+1 for i in range(n)])) # 앞 크게 → 뒤 작게
    else:  # peak_center: 중앙에 최대
        mid = (n-1)/2
        w = [1 + (1 - abs(i - mid)/max(1,mid)) for i in range(n)]
    s = sum(w)
    return [x/s for x in w]

def auto_scale_in(
        side: Side,
        total_balance: float,
        # 켈리 입력: 직접 또는 p+R:R로 계산
        kelly_ratio: Optional[float] = None,
        win_prob: Optional[float] = None,
        reward_risk: Optional[float] = None,
        # 가격 라더(등간격)
        price_start: float = 193.2,
        price_end: float = 193.5,
        num_legs: int = 6,
        # 레버리지 범위
        leverage_start: float = 10.0,
        leverage_end: float = 30.0,
        # 가중치 모드
        weight_mode: Literal["increasing","decreasing","peak_center"] = "increasing",
        # 티커 명목가치(계약수량 계산용): 현물은 1, 선물도 가격/수량 직산이면 1
        face_value: float = 1.0,
) -> PlanSummary:
    """
    매수·매도 공용 스케일-인 플래너.
    - side: "long" or "short"
    - kelly_ratio 직접 주거나, win_prob+reward_risk로 켈리 계산
    - weight_mode:
        increasing  : 진행 방향 끝으로 갈수록 비중↑
        decreasing  : 진행 초반 비중↑
        peak_center : 중앙 비중↑
    """
    if kelly_ratio is None:
        if win_prob is None or reward_risk is None:
            raise ValueError("kelly_ratio가 없으면 win_prob와 reward_risk 필요")
        kelly_ratio = kelly_from_prr(win_prob, reward_risk)

    if total_balance <= 0 or kelly_ratio < 0:
        raise ValueError("total_balance>0, kelly_ratio>=0 필요")

    if num_legs < 1:
        raise ValueError("num_legs>=1 필요")

    # 등간격 가격 레벨
    if price_end < price_start:
        # 내림차순도 허용
        step = (price_start - price_end) / (num_legs - 1) if num_legs > 1 else 0
        prices = [round(price_start - i*step, 4) for i in range(num_legs)]
    else:
        step = (price_end - price_start) / (num_legs - 1) if num_legs > 1 else 0
        prices = [round(price_start + i*step, 4) for i in range(num_legs)]

    # 가중치, 레버리지
    ratios = make_weights(num_legs, weight_mode)
    leverages = [
        round(leverage_start + (leverage_end - leverage_start) * (i/(num_legs-1 if num_legs>1 else 1)), 4)
        for i in range(num_legs)
    ]

    total_invest = total_balance * kelly_ratio
    legs: List[Leg] = []
    total_pos_value = 0.0
    w_price = 0.0
    w_lev = 0.0

    for pr, r, lev in zip(prices, ratios, leverages):
        invest = total_invest * r               # 마진 투입금
        position_value = invest * lev           # 시장 익스포저
        # 계약수량: 명목 * 수량 * 가격 = position_value → 수량 = position_value / (price*face_value)
        contracts = position_value / (pr * face_value)

        legs.append(Leg(
            price=pr,
            weight=r,
            leverage=lev,
            invest=round(invest, 8),
            position_value=round(position_value, 8),
            contracts=round(contracts, 8),
        ))
        total_pos_value += position_value
        w_price += pr * r
        w_lev += lev * r

    summary = PlanSummary(
        side=side,
        avg_entry=round(w_price, 6),
        avg_leverage=round(w_lev, 6),
        total_invest=round(total_invest, 6),
        total_position_value=round(total_pos_value, 6),
        legs=legs
    )
    return summary

def print_plan(plan: PlanSummary, ticker: str = "SYMBOL"):
    print(f"\n[Auto Scale-In Plan] side={plan.side} | ticker={ticker}")
    print(f"총 투자금(켈리): {plan.total_invest:,.4f}")
    print(f"총 포지션 가치(익스포저): {plan.total_position_value:,.4f}")
    print(f"평균 진입가: {plan.avg_entry:.6f} | 평균 레버리지: {plan.avg_leverage:.4f}")
    print("-"*90)
    print(f"{'레그':<4} {'가격':>10} {'가중치%':>10} {'레버리지':>10} {'투입금':>14} {'포지션가치':>16} {'계약수량':>14}")
    print("-"*90)
    for i, lg in enumerate(plan.legs, 1):
        print(f"{i:<4} {lg.price:>13,.2f} {lg.weight*100:>8,.0f}% {lg.leverage:>11,.0f} "
              f"{lg.invest:>14.4f} {lg.position_value:>16.4f} {lg.contracts:>14.6f}")
    print("-"*90)

# -----------------------
# 사용 예시
if __name__ == "__main__":
    # 예시 1) 매도(Short), 켈리 고정 4.2%, 193.2→193.5, 10→30배, 증가형 가중치
    total_balance_ = 180     # 총자산
    start = 194.18          # 진입가
    leverage = 50            # 예시 레버리지
    risk_percent = -0.03    # 자본 -6%

    # 가격 변동률 = 자본 손실률 / 레버리지
    price_move_ratio = risk_percent / leverage

    # 매수/매도 방향 고려
    side = "short"  # 또는 "short"

    if side == "long":
        end = start * (1 + price_move_ratio)
    else:
        end = start * (1 - price_move_ratio)

    num_legs = 6


    plan_short = auto_scale_in(
        side=side,
        total_balance=total_balance_,
        kelly_ratio=0.042,          # 직접 지정
        price_start=start,
        price_end=end,
        num_legs=num_legs,
        leverage_start=15,
        leverage_end=50,
        weight_mode="increasing",   # 진행 끝으로 갈수록 비중↑
        face_value=1.0
    )
    print_plan(plan_short, ticker="SOLUSDT")

    # # 예시 2) 매수(Long), 켈리 = p=0.55, R:R=1.2 로 계산, 192.8→193.1, 8→18배, 중앙 피크
    # plan_long = auto_scale_in(
    #     side="long",
    #     total_balance=20_000,
    #     kelly_ratio=None,           # None이면 p, R:R로 계산
    #     win_prob=0.55,
    #     reward_risk=1.2,
    #     price_start=193.12,
    #     price_end=193.12 +(193.12 * 0.1),
    #     num_legs=5,
    #     leverage_start=15,
    #     leverage_end=30,
    #     weight_mode="peak_center",  # 중앙 레그 비중 최대
    #     face_value=1.0
    # )
    # print_plan(plan_long, ticker="SOLUSDT")
