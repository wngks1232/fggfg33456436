# risk_manager.py
def position_risk(total_balance, entry, stop, risk_pct=0.02, leverage=10):
    risk_amount = total_balance * risk_pct
    stop_dist = abs(entry - stop)
    position_size = (risk_amount * leverage) / stop_dist
    liquidation_buffer = stop_dist / entry * 100
    return {
        "risk_amount": risk_amount,
        "position_size": position_size,
        "liq_buffer(%)": round(liquidation_buffer, 2)
    }

if __name__ == "__main__":
    print(position_risk(10000, 100, 90))
