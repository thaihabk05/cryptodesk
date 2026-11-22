"""
setup_tracker.py — Phát hiện LIVE setup "Rejection kháng cự D1 có nến xác nhận" để GHI SỔ đo forward.

Vì sao: phase10 backtest các setup của card → đây là ứng viên duy nhất đáng theo dõi
(25 lệnh, thắng 64%, +0.73R) nhưng MẪU NHỎ và lãi dồn vào 2024 → chưa tin được. Ghi sổ để đo.

Luật (đúng như backtest S_rejection_conf):
  • Tại nến H1 t (đã đóng): card nghiêng SHORT, có kháng cự R1 (pivot D1) và hỗ trợ S1.
  • Nến kế j (đã đóng): high ≥ R1, close < R1, nến đỏ  → vào ngay sau khi j đóng.
  • SL = R1 × 1.015 · mục tiêu = S1 · timeout 168h.
card_levels() dựng lại hướng/R1/S1 y như main.py api_arb_status (và research/phase10 Planner —
có test đối chiếu). Thuần pandas, không gọi mạng. KHÔNG đặt lệnh.
"""
import pandas as pd

MAX_HOLD_H = 168


def _trend(c):
    e = lambda p: float(c.ewm(span=p, adjust=False).mean().iloc[-1])
    e34, e89, e200 = e(34), e(89), e(200)
    if e34 < e89 < e200: return "DOWN"
    if e34 > e89 > e200: return "UP"
    return "RANGE"


def _cluster(levels):
    out = []
    for x in sorted(levels):
        if not out or abs(x - out[-1]) / out[-1] > 0.02: out.append(x)
        else: out[-1] = (out[-1] + x) / 2
    return out


def card_levels(a1, a4, aD, b1):
    """
    a1: ARB H1 — các nến ĐÃ ĐÓNG, nến cuối = thời điểm t (index UTC naive; open/high/low/close)
    a4, aD: ARB H4 / D1 như fetch (có thể chứa nến sau t — sẽ bị cắt về đúng thời điểm t)
    b1: BTC H1
    Trả {direction, R1, R2, S1, S2, close} tại lúc nến t đóng. None nếu thiếu dữ liệu.
    """
    if a1 is None or len(a1) < 200: return None
    t = a1.index[-1]; close = float(a1["close"].iloc[-1])
    c1 = a1["close"].iloc[-220:]
    # H4 tại t: các nến 4h tới bucket của t, close nến cuối = close_t
    a4 = a4[a4.index <= t.floor("4h")]
    c4 = a4["close"].iloc[-250:].copy()
    if len(c4) < 60: return None
    c4.iloc[-1] = close
    # D1 tại t: ngày đã hoàn tất + nến hôm nay (dở) ghép từ H1
    day0 = t.floor("D")
    done = aD[aD.index < day0].iloc[-299:]
    today = a1[a1.index >= day0]
    if len(done) < 60 or len(today) == 0: return None
    dC = pd.concat([done["close"], pd.Series([close])], ignore_index=True)
    dH = list(done["high"].astype(float)) + [float(today["high"].max())]
    dL = list(done["low"].astype(float)) + [float(today["low"].min())]
    th1, th4, tD = _trend(c1), _trend(c4), _trend(dC)
    above_d1 = close > float(dC.ewm(span=200, adjust=False).mean().iloc[-1])
    if len(a1) < 169: return None
    t7 = a1.index[-169]
    bt = b1["close"].reindex([t7, t], method="ffill")
    if bt.isna().any(): return None
    rel7 = (close / float(a1["close"].iloc[-169]) - 1) * 100 - (float(bt.iloc[1]) / float(bt.iloc[0]) - 1) * 100
    score = sum(1 if x == "UP" else -1 if x == "DOWN" else 0 for x in (th1, th4, tD))
    score += 1 if above_d1 else -1
    score += 1 if rel7 > 0 else (-1 if rel7 < 0 else 0)
    direction = "LONG" if score >= 2 else "SHORT" if score <= -2 else "RANGE"
    W = 4; n = len(dH)
    piv_hi = [dH[i] for i in range(W, n - W) if dH[i] == max(dH[i - W:i + W + 1])]
    piv_lo = [dL[i] for i in range(W, n - W) if dL[i] == min(dL[i - W:i + W + 1])]
    hi30 = max(dH[-30:]); lo30 = min(dL[-30:])
    res = sorted(_cluster([x for x in piv_hi if x > close * 1.005] + [hi30]))[:3]
    sup = sorted(_cluster([x for x in piv_lo if x < close * 0.995] + [lo30]), reverse=True)[:3]
    return {"direction": direction, "close": close, "time": t,
            "R1": res[0] if res else None, "R2": res[1] if len(res) > 1 else None,
            "S1": sup[0] if sup else None, "S2": sup[1] if len(sup) > 1 else None}


def rejection_signal(arb1, arb4, arbD, btc1):
    """
    arb1/arb4/arbD/btc1: khung dữ liệu NHƯ FETCH (nến cuối của arb1 là nến đang hình thành).
    Trả dict tín hiệu nếu nến H1 vừa đóng là nến rejection tại R1 của card, ngược lại None.
    """
    if arb1 is None or len(arb1) < 205: return None
    closed = arb1.iloc[:-1]                     # bỏ nến dở
    j = closed.iloc[-1]; a_t = closed.iloc[:-1]  # j = nến vừa đóng ; plan tính tại t = nến trước j
    lv = card_levels(a_t, arb4, arbD, btc1)
    if not lv or lv["direction"] != "SHORT" or not lv["R1"] or not lv["S1"]: return None
    R1 = float(lv["R1"])
    if not (float(j["high"]) >= R1 and float(j["close"]) < R1 and float(j["close"]) < float(j["open"])):
        return None
    entry = float(arb1["close"].iloc[-1])       # giá hiện tại (≈ open nến kế trong backtest)
    stop = R1 * 1.015; tgt = float(lv["S1"])
    if stop <= entry or tgt >= entry: return None
    return {"level": R1, "entry": entry, "sl": stop, "tp": tgt, "bar": str(closed.index[-1]),
            "rr": round((entry - tgt) / (stop - entry), 2)}
