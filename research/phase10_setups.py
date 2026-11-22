"""
phase10_setups.py — BACKTEST các setup trong "Gợi ý vùng vào lệnh" của card ARB (main.py entry_plan).

Dựng lại ĐÚNG card tại mỗi nến H1 (không lookahead):
  hướng = điểm đa khung (trend H1/H4/D1 + trên EMA200 D1 + rel7 vs BTC) như main.py
  R1/R2/S1/S2 = pivot D1 (±4 nến) + hi/lo 30 ngày, gộp 2% ; e34 H1 ; mức intraday vừa phá (_broken)
Luật máy móc (khai báo trước):
  *_limit  : đặt limit tại mức gợi ý, chạm là khớp
  *_conf   : nến H1 chạm mức + đóng ngược lại + nến ngược màu → vào open nến kế ("khi bị đẩy xuống/bật lên")
  breakdown/breakout : H1 đóng qua mức → limit retest tại mức, hiệu lực 24h
SL & mục tiêu đúng như card, đóng băng lúc vào. Cùng nến chạm SL+TP → tính SL. Nến khớp limit mà
chạm SL → thua. Timeout 168h. Phí 0.1% khứ hồi. Mỗi setup chỉ 1 lệnh mở tại 1 thời điểm.
Biến thể duy nhất: SL nới tối thiểu 1.5×ATR từ entry (kiểm chứng khuyến nghị của nút kiểm tra).
"""
import sys
import numpy as np, pandas as pd
import phase9_review as p9

SPLIT = p9.SPLIT
FEE = 0.001
TIMEOUT = 168


def _w(n, span):
    a = 2.0 / (span + 1)
    w = a * (1 - a) ** np.arange(n - 1, -1, -1.0)
    w[0] = (1 - a) ** (n - 1)
    return w
_WC = {}
def ema_last(x, span):
    """Giá trị cuối của ewm(span, adjust=False) trên đúng cửa sổ x (như live tính trên cửa sổ fetch)."""
    n = len(x); k = (n, span)
    if k not in _WC: _WC[k] = _w(n, span)
    return float(np.dot(_WC[k], x))

def trend(c):
    e34, e89, e200 = ema_last(c, 34), ema_last(c, 89), ema_last(c, 200)
    if e34 < e89 < e200: return "DOWN"
    if e34 > e89 > e200: return "UP"
    return "RANGE"

def cluster(levels):
    out = []
    for x in sorted(levels):
        if not out or abs(x - out[-1]) / out[-1] > 0.02: out.append(x)
        else: out[-1] = (out[-1] + x) / 2
    return out


def build():
    arb = p9.load_ext("ARBUSDT"); btc = p9.load_ext("BTCUSDT")
    arb["btc"] = btc["close"].reindex(arb.index, method="ffill")
    arb = arb.dropna(subset=["btc"])
    idx = arb.index
    O, H, L, C, B = (arb[k].values for k in ("open", "high", "low", "close", "btc"))
    pc = np.roll(C, 1); pc[0] = C[0]
    tr = np.maximum(H - L, np.maximum(abs(H - pc), abs(L - pc)))
    ATR = pd.Series(tr).rolling(14, min_periods=1).mean().values
    day = idx.floor("D"); h4 = idx.floor("4h")
    # nến D1 / H4 đã HOÀN TẤT (chỉ số kết thúc), để ghép thêm nến dở tại thời điểm t
    d = arb.groupby(day).agg(high=("high", "max"), low=("low", "min"), close=("close", "last"))
    d_last_i = pd.Series(np.arange(len(arb)), index=idx).groupby(day).last()
    c4 = arb.groupby(h4)["close"].last()
    h4_last_i = pd.Series(np.arange(len(arb)), index=idx).groupby(h4).last()
    return dict(idx=idx, O=O, H=H, L=L, C=C, B=B, ATR=ATR, day=day, h4=h4,
                dH=d["high"].values, dL=d["low"].values, dC=d["close"].values, d_days=d.index, d_last=d_last_i.values,
                c4=c4.values, c4_keys=c4.index, c4_last=h4_last_i.values)


class Planner:
    """Tính plan của card tại nến t (dùng dữ liệu ≤ t)."""
    def __init__(s, D):
        s.D = D; s.di = 0; s.hi4 = 0; s._piv_day = -1; s.piv_hi = []; s.piv_lo = []
        # con trỏ ngày/4h cho từng nến
        s.day_pos = np.searchsorted(D["d_days"].values, D["day"].values)
        s.h4_pos = np.searchsorted(D["c4_keys"].values, D["h4"].values)
        # high/low/close luỹ kế trong ngày & close luỹ kế trong nến 4h tới t
        df = pd.DataFrame({"h": D["H"], "l": D["L"], "day": D["day"]})
        s.cumH = df.groupby("day")["h"].cummax().values
        s.cumL = df.groupby("day")["l"].cummin().values

    def plan(s, t):
        D = s.D; C = D["C"]; close = C[t]
        dp = s.day_pos[t]
        if dp < 200: return None                      # cần đủ lịch sử D1
        lo_d = max(0, dp - 299)
        # nến D: các ngày hoàn tất trước hôm nay + nến hôm nay (dở, tới t)
        dC = np.append(D["dC"][lo_d:dp], close)
        dH = np.append(D["dH"][lo_d:dp], s.cumH[t]); dL = np.append(D["dL"][lo_d:dp], s.cumL[t])
        hp = s.h4_pos[t]
        c4 = np.append(D["c4"][max(0, hp - 249):hp], close)
        c1 = C[t - 219:t + 1]
        th1, th4, tD = trend(c1), trend(c4), trend(dC)
        above_d1 = close > ema_last(dC, 200)
        rel7 = (close / C[t - 168] - 1) * 100 - (D["B"][t] / D["B"][t - 168] - 1) * 100
        score = sum(1 if x == "UP" else -1 if x == "DOWN" else 0 for x in (th1, th4, tD))
        score += 1 if above_d1 else -1
        score += 1 if rel7 > 0 else (-1 if rel7 < 0 else 0)
        direction = "LONG" if score >= 2 else "SHORT" if score <= -2 else "RANGE"
        if direction == "RANGE": return {"dir": "RANGE", "setups": []}
        # pivot D1 (±4). Các pivot cũ chỉ đổi khi sang ngày → cache; RIÊNG ứng viên cách đây đúng 4 ngày
        # phải xét lại MỖI GIỜ vì nến hôm nay (dở) nằm trong cửa sổ ±4 của nó (bản đầu cache cả cái này → sai
        # ~0.25% số giờ: mức đã bị giá hôm nay xuyên qua vẫn được coi là pivot tới hết ngày).
        W = 4; n = len(dH)
        if s._piv_day != dp:
            s.piv_hi = [float(dH[i]) for i in range(W, n - W - 1) if dH[i] == dH[i - W:i + W + 1].max()]
            s.piv_lo = [float(dL[i]) for i in range(W, n - W - 1) if dL[i] == dL[i - W:i + W + 1].min()]
            s._piv_day = dp
        i = n - W - 1
        piv_hi = s.piv_hi + ([float(dH[i])] if i >= W and dH[i] == dH[i - W:i + W + 1].max() else [])
        piv_lo = s.piv_lo + ([float(dL[i])] if i >= W and dL[i] == dL[i - W:i + W + 1].min() else [])
        hi30 = float(dH[-30:].max()); lo30 = float(dL[-30:].min())
        res = sorted(cluster([x for x in piv_hi if x > close * 1.005] + [hi30]))[:3]
        sup = sorted(cluster([x for x in piv_lo if x < close * 0.995] + [lo30]), reverse=True)[:3]
        R1 = res[0] if res else None; R2 = res[1] if len(res) > 1 else None
        S1 = sup[0] if sup else None; S2 = sup[1] if len(sup) > 1 else None
        e34 = ema_last(c1, 34)
        # mức intraday vừa phá
        Hh = D["H"][t - 219:t + 1]; Ll = D["L"][t - 219:t + 1]; n = 220; lo = n - 72; win = 3
        bro = None
        if direction == "LONG":
            sh = [float(Hh[i]) for i in range(lo, n - win)
                  if Hh[i] == Hh[i - win:i + win + 1].max() and close * 0.90 < Hh[i] < close * 0.985]
            bro = max(sh) if sh else None
        else:
            sl_ = [float(Ll[i]) for i in range(lo, n - win)
                   if Ll[i] == Ll[i - win:i + win + 1].min() and close * 1.015 < Ll[i] < close * 1.10]
            bro = min(sl_) if sl_ else None
        st = []
        if direction == "LONG" and R1 and S1 and S2:
            st.append(("L_pullback", (S1 + e34) / 2, S2 * 0.99, R1))
            if R2: st.append(("L_breakout", R1, R1 * 0.985, R2))
        elif direction == "SHORT" and R1 and S1:
            st.append(("S_rejection", R1, R1 * 1.015, S1))
            if S2: st.append(("S_breakdown", S1, S1 * 1.015, S2))
        if direction == "LONG" and bro and R1 and bro < close:
            st.append(("L_retest", bro, bro * 0.985, R1))
        elif direction == "SHORT" and bro and S1 and bro > close:
            st.append(("S_retest", bro, bro * 1.015, S1))
        return {"dir": direction, "setups": st}


def simulate(D, plans, wide=False, timeout=TIMEOUT):
    O, H, L, C, ATR, idx = D["O"], D["H"], D["L"], D["C"], D["ATR"], D["idx"]
    N = len(C); trades = []
    pos = {}       # key → dict(entry, stop, tgt, sgn, t_in, stated_rr)
    nxt = {}       # key → (stop, tgt, sgn)  : vào ở open nến kế (bản conf)
    pend = {}      # key → (level, stop, tgt, sgn, expire) : limit retest sau khi phá

    def open_(key, j, entry, stop, tgt, sgn, at_open):
        """sgn=+1 LONG, -1 SHORT. at_open=True: vào ở open → cả nến j được xét TP/SL bình thường."""
        if wide:
            stop = min(stop, entry - 1.5 * ATR[j - 1]) if sgn > 0 else max(stop, entry + 1.5 * ATR[j - 1])
        risk = (entry - stop) * sgn
        if risk <= 0 or (tgt - entry) * sgn <= 0: return
        p = dict(entry=entry, stop=stop, tgt=tgt, sgn=sgn, t_in=j, risk=risk, srr=(tgt - entry) * sgn / risk)
        hit_sl = (L[j] <= stop) if sgn > 0 else (H[j] >= stop)
        if hit_sl: close_(key, p, j, -1.0, "SL"); return
        if at_open:
            hit_tp = (H[j] >= tgt) if sgn > 0 else (L[j] <= tgt)
            if hit_tp: close_(key, p, j, p["srr"], "TP"); return
        pos[key] = p

    def close_(key, p, j, r, how):
        trades.append({"setup": key, "time": idx[p["t_in"]], "r": r, "r_net": r - FEE * p["entry"] / p["risk"],
                       "how": how, "srr": p["srr"], "risk_pct": p["risk"] / p["entry"] * 100, "bars": j - p["t_in"]})

    for t in range(len(plans) - 1):
        j = t + 1
        if j >= N: break
        # 1) lệnh hẹn vào ở open nến j (bản conf, quyết định từ nến t)
        for key, (stop, tgt, sgn) in list(nxt.items()):
            del nxt[key]
            if key not in pos: open_(key, j, O[j], stop, tgt, sgn, True)
        # 2) thoát lệnh đang mở (vào trước nến j)
        for key, p in list(pos.items()):
            if p["t_in"] == j: continue
            sgn = p["sgn"]
            if (L[j] <= p["stop"]) if sgn > 0 else (H[j] >= p["stop"]):
                close_(key, p, j, -1.0, "SL"); del pos[key]
            elif (H[j] >= p["tgt"]) if sgn > 0 else (L[j] <= p["tgt"]):
                close_(key, p, j, p["srr"], "TP"); del pos[key]
            elif j - p["t_in"] >= timeout:
                close_(key, p, j, (C[j] - p["entry"]) * sgn / p["risk"], "TIMEOUT"); del pos[key]
        # 3) limit retest đang chờ (breakdown/breakout)
        for key, (lvl, stop, tgt, sgn, exp) in list(pend.items()):
            if j > exp: del pend[key]; continue
            if key in pos: continue
            touched = (L[j] <= lvl) if sgn > 0 else (H[j] >= lvl)
            if touched:
                entry = min(O[j], lvl) if sgn > 0 else max(O[j], lvl)
                del pend[key]; open_(key, j, entry, stop, tgt, sgn, False)
        # 4) vào lệnh mới theo plan tại t, xét trên nến j
        pl = plans[t]
        if not pl: continue
        for name, lvl, stop, tgt in pl["setups"]:
            sgn = 1 if name.startswith("L_") else -1
            if name in ("S_breakdown", "L_breakout"):
                trig = (C[j] < lvl) if sgn < 0 else (C[j] > lvl)
                if trig and name not in pos: pend[name] = (lvl, stop, tgt, sgn, j + 24)
                continue
            touched = (L[j] <= lvl) if sgn > 0 else (H[j] >= lvl)
            if not touched: continue
            k1 = name + "_limit"
            if k1 not in pos:
                entry = min(O[j], lvl) if sgn > 0 else max(O[j], lvl)
                open_(k1, j, entry, stop, tgt, sgn, False)
            if name != "L_pullback":           # pullback là vùng mua, card không yêu cầu xác nhận
                k2 = name + "_conf"
                rej = (C[j] > lvl and C[j] > O[j]) if sgn > 0 else (C[j] < lvl and C[j] < O[j])
                if rej and k2 not in pos and k2 not in nxt: nxt[k2] = (stop, tgt, sgn)
    return pd.DataFrame(trades)


NAMES = [("S_retest_limit", "SHORT Retest mức vừa phá · limit"), ("S_retest_conf", "SHORT Retest mức vừa phá · chờ rejection"),
         ("S_rejection_limit", "SHORT Rejection kháng cự · limit"), ("S_rejection_conf", "SHORT Rejection kháng cự · chờ rejection"),
         ("S_breakdown", "SHORT Breakdown · retest sau khi phá"),
         ("L_retest_limit", "LONG Retest mức vừa phá · limit"), ("L_retest_conf", "LONG Retest mức vừa phá · chờ bật lên"),
         ("L_pullback_limit", "LONG Pullback · limit vùng S1–EMA34"), ("L_breakout", "LONG Breakout · retest sau khi phá")]


def report(tr, title):
    print(f"\n{title}")
    print(f"  {'setup':42s} {'n':>4} {'WR':>4} {'gross':>7} {'net':>7} {'CI95 net':>15} | {'CŨ net(n)':>12} {'MỚI net(n)':>12} | quý+ | RR ghi | SL% | TP/SL/TO%")
    for k, lab in NAMES:
        x = tr[tr["setup"] == k] if len(tr) else tr
        if len(x) == 0: print(f"  {lab:42s}    0"); continue
        n = len(x); m = x["r_net"].mean(); se = x["r_net"].std(ddof=1) / np.sqrt(n) if n > 1 else 0
        old = x[x["time"] < SPLIT]["r_net"]; new = x[x["time"] >= SPLIT]["r_net"]
        q = x.groupby(x["time"].dt.to_period("Q"))["r_net"].mean()
        mix = "/".join(f"{(x['how']==h).mean()*100:.0f}" for h in ("TP", "SL", "TIMEOUT"))
        f = lambda s: f"{s.mean():+.2f}({len(s)})" if len(s) else "—"
        print(f"  {lab:42s} {n:>4} {(x['r']>0).mean()*100:>3.0f}% {x['r'].mean():>+7.3f} {m:>+7.3f} "
              f"[{m-1.96*se:>+5.2f},{m+1.96*se:>+5.2f}] | {f(old):>12} {f(new):>12} | {(q>0).sum():>2}/{len(q):<2}| "
              f"{x['srr'].median():>5.1f}  | {x['risk_pct'].median():>3.1f} | {mix}")


def main():
    D = build(); P = Planner(D); N = len(D["C"])
    plans = [None] * N
    for t in range(220, N): plans[t] = P.plan(t)
    v = [p for p in plans if p]
    dirs = pd.Series([p["dir"] for p in v]).value_counts(normalize=True) * 100
    t0 = next(i for i, p in enumerate(plans) if p)
    print(f"ARB H1 {D['idx'][t0].date()} → {D['idx'][-1]} · {len(v)} giờ có plan · mốc CŨ/MỚI {SPLIT.date()}")
    print("Hướng card theo thời gian: " + " · ".join(f"{k} {x:.0f}%" for k, x in dirs.items()))
    cnt = pd.Series([s[0] for p in v for s in p["setups"]]).value_counts()
    print("Số giờ card hiển thị từng setup: " + " · ".join(f"{k} {x}" for k, x in cnt.items()))
    a = simulate(D, plans, wide=False)
    report(a, "A) SL ĐÚNG NHƯ CARD (1.5% quanh mức) — R tính theo SL đó, net = sau phí 0.1%")
    b = simulate(D, plans, wide=True)
    report(b, "B) SL NỚI tối thiểu 1.5×ATR từ entry (mục tiêu giữ nguyên)")
    c = simulate(D, plans, wide=False, timeout=72)
    report(c, "C) như A nhưng timeout 72h (độ nhạy)")
    return a, b


if __name__ == "__main__":
    main()
