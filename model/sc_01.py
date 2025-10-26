# Auto Scale-In Position Calculator (15x → 100x)
# Author: GPT-5

def auto_scale_in_extreme(
        total_balance=10000,       # 총자산 (USDT)
        kelly_ratio=0.042,         # 켈리비율 (4.2%)
        side="short",              # "short" 또는 "long"
        price_start=193.2,
        price_end=193.5,
        leverage_start=15,
        leverage_end=100,
):
    """
    193.2→193.5 구간, 레버리지 15→100배, 수익극대화 스케일-인 포지션 계산기
    """

    # 고정 비율 (수익 극대화 비율)
    ratios = [0.03, 0.07, 0.15, 0.25, 0.25, 0.25]
    prices = [193.20, 193.25, 193.30, 193.35, 193.40, 193.45]
    n = len(prices)

    # 레버리지 선형 증가
    leverages = [
        round(leverage_start + (leverage_end - leverage_start) * (i / (n - 1)), 2)
        for i in range(n)
    ]

    total_invest = total_balance * kelly_ratio
    print(f"\n[자동 스케일-인 포지션 계산기]")
    print(f"방향: {side.upper()} | 자산: {total_balance:,.2f} USDT | 켈리비율: {kelly_ratio*100:.2f}%")
    print(f"총 투자금: {total_invest:,.2f} USDT | 진입구간: {price_start} → {price_end}")
    print(f"레버리지 범위: {leverage_start}x → {leverage_end}x")
    print("-" * 80)
    print(f"{'구간(USDT)':<12}{'비중(%)':<10}{'레버리지':<12}"
          f"{'투입금(USDT)':<15}{'포지션 가치(USDT)':<18}{'계약수량':<12}")
    print("-" * 80)

    avg_price = 0
    avg_lev = 0
    total_position = 0

    for price, ratio, lev in zip(prices, ratios, leverages):
        invest = total_invest * ratio
        position_value = invest * lev
        contracts = position_value / price  # 단위 수량
        avg_price += price * ratio
        avg_lev += lev * ratio
        total_position += position_value

        print(f"{price:<12.2f}{ratio*100:<10.1f}{lev:<12.1f}"
              f"{invest:<15.2f}{position_value:<18.2f}{contracts:<12.4f}")

    print("-" * 80)
    print(f"평균 진입가 ≈ {avg_price:.2f} USDT | 평균 레버리지 ≈ {avg_lev:.2f}배")
    print(f"총 포지션 가치: {total_position:,.2f} USDT (총자산 대비 약 {total_position/total_balance*100:.1f}%)")
    print("-" * 80)
    print("익절: 191.75 | 손절: 194.9\n")


# 실행 예시
auto_scale_in_extreme(
    total_balance=10000,  # 총자산 (USDT)
    kelly_ratio=0.042,    # 켈리 비율
    side="short",         # 포지션 방향
    price_start=193.2,
    price_end=193.5,
    leverage_start=15,
    leverage_end=100
)
