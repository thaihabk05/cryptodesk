"""
phase11_live_review.py — Rà soát Rule B/C sau 1 tháng ghi sổ live (15/12/2026).

Quan sát live (25 alert, 16/11→13/12): thắng 68%, +0.65R; kết thúc bằng 5 lệnh thua CHỒNG nhau
trong 31h ở cùng một vùng giá. Giả thuyết KHAI BÁO TRƯỚC (từ quan sát live → thử trên lịch sử):
  H1  one_open     : không bắn alert mới khi alert trước còn mở
  H2  pause_loss X : sau khi 1 alert dính SL, nghỉ X giờ (12 / 24)
  H3  min_sl k     : bỏ alert khi khoảng SL < k×ATR (1.0 / 1.25)
Chấm trên 3 giai đoạn: CŨ (≤07/2026) · GIỮA (07→14/11/2026) · MỚI (từ 14/11 = giai đoạn ghi sổ live).
Chấp nhận chỉ khi tốt hơn ở cả CŨ và GIỮA (MỚI là nơi sinh ra giả thuyết → không tính là bằng chứng).
"""
import numpy as np, pandas as pd
import phase9_review as p9

T1 = pd.Timestamp("2026-07-08"); T2 = pd.Timestamp("2026-11-14")


def sim(a, i, sl, tp, max_bars=72):
    e = a["open"].values[i]; risk = sl - e
    if risk <= 0: return None
    hi = a["high"].values; lo = a["low"].values; end = min(i + max_bars, len(a))
    for j in range(i, end):
        if hi[j] >= sl: return -1.0, j
        if lo[j] <= tp: return (e - tp) / risk, j
    return (e - a["close"].values[end - 1]) / risk, end - 1


def run(a, s, one_open=False, pause_loss=0, min_sl=0.0, cooldown=4):
    B = s["B"].values; C = s["C"].values
    cl = a["close"].values; hi = a["high"].values; atr = a["atr"].values
    out = []; last = -10**9
    for i in range(200, len(a) - 1):
        if not (B[i] or C[i]) or i - last < cooldown: continue
        sl = max(hi[i], hi[i - 1]) + atr[i] * 0.5; tp = cl[i] - atr[i] * 2
        sl_atr = (sl - cl[i]) / atr[i] if atr[i] > 0 else 0
        open_now = any(t["exit"] > i for t in out[-12:])
        loss_recent = min((i - t["exit"] for t in out[-12:] if t["r"] < 0 and t["exit"] <= i), default=10**9)
        if one_open and open_now: continue
        if pause_loss and loss_recent < pause_loss: continue
        if min_sl and sl_atr < min_sl: continue
        r = sim(a, i + 1, sl, tp)
        if r is None: continue
        out.append({"time": a.index[i], "i": i, "r": r[0], "exit": r[1], "sl_atr": sl_atr,
                    "open_now": open_now, "loss_recent": loss_recent,
                    "rule": "B+C" if (B[i] and C[i]) else "B" if B[i] else "C"}); last = i
    return pd.DataFrame(out)


def stats(x):
    if len(x) == 0: return "      —      "
    y = x.sort_values("exit")["r"].values
    streak = cur = 0
    for v in y:
        cur = cur + 1 if v < 0 else 0; streak = max(streak, cur)
    eq = np.cumsum(y); dd = float((np.maximum.accumulate(np.maximum(eq, 0)) - eq).max())
    return f"n={len(x):>3} WR={(x['r']>0).mean()*100:>3.0f}% exp={x['r'].mean():>+.3f} tot={x['r'].sum():>+6.1f} thua-liên-tiếp={streak:>2} DD={dd:>4.1f}R"


def line(label, t):
    print(f"  {label:30s} CŨ {stats(t[t.time < T1])}")
    print(f"  {'':30s} GIỮA {stats(t[(t.time >= T1) & (t.time < T2)])}")
    print(f"  {'':30s} MỚI  {stats(t[t.time >= T2])}")


def main():
    a = p9.prep(); s = p9.signals(a)
    print(f"ARB H1 {a.index[0].date()} → {a.index[-1]} · CŨ <{T1.date()} · GIỮA <{T2.date()} · MỚI ≥{T2.date()}\n")
    base = run(a, s)
    print("BASELINE (luật hiện tại)"); line("V1", base)
    print("\nPhân rã trong baseline — lệnh nào kém?")
    line("vào khi KHÔNG có lệnh nào mở", base[~base.open_now]); line("vào khi lệnh trước CÒN MỞ", base[base.open_now])
    line("≤12h sau 1 lệnh dính SL", base[base.loss_recent < 12]); line("≤24h sau 1 lệnh dính SL", base[base.loss_recent < 24])
    line("không có thua trong 24h", base[base.loss_recent >= 24])
    line("SL < 1.0 ATR", base[base.sl_atr < 1.0]); line("SL 1.0–1.5 ATR", base[(base.sl_atr >= 1.0) & (base.sl_atr < 1.5)])
    line("SL ≥ 1.5 ATR", base[base.sl_atr >= 1.5])
    print("\nBIẾN THỂ (áp luật rồi chạy lại từ đầu)")
    line("H1 one_open", run(a, s, one_open=True))
    line("H2 pause_loss 12h", run(a, s, pause_loss=12)); line("H2 pause_loss 24h", run(a, s, pause_loss=24))
    line("H3 min_sl 1.0 ATR", run(a, s, min_sl=1.0)); line("H3 min_sl 1.25 ATR", run(a, s, min_sl=1.25))
    line("H1+H2(12h)", run(a, s, one_open=True, pause_loss=12))
    regime(a, s, base)
    return a, s, base


def regime(a, s, base):
    """H4 (nảy ra khi phân tích): Rule B/C có phụ thuộc xu hướng 30 ngày của ARB không?
    KẾT QUẢ 15/12/2026: nhóm ARB 30d>0 gộp ≈0R (n=185) nhưng KHÔNG bền — ngưỡng −5% về lại baseline,
    năm 2024 đi ngược (+0.27R). → KHÔNG gate. Chạy lại khi có thêm dữ liệu live."""
    c = a["close"]
    def gate(days, thr):
        r = (c / c.shift(days * 24) - 1) * 100; ok = (r <= thr) | r.isna(); s2 = s.copy()
        s2["B"] = s["B"] & ok; s2["C"] = s["C"] & ok
        return run(a, s2)
    def row(t):
        al = t[t.time < T2]; se = al.r.std(ddof=1) / np.sqrt(len(al))
        q = al.groupby(al.time.dt.to_period("Q"))["r"].mean()
        return f"n={len(al):>3} exp={al.r.mean():+.3f}±{1.96*se:.3f} tot={al.r.sum():>+6.1f} quý+ {(q>0).sum()}/{len(q)}"
    print("\nH4 — gate theo xu hướng ARB (chỉ dữ liệu trước giai đoạn live)")
    print(f"  {'baseline':24s}", row(base))
    for thr in (-10, -5, 0, 5, 10, 20): print(f"  30 ngày ≤ {thr:>+3d}%          ", row(gate(30, thr)))
    for d in (14, 20, 45, 60): print(f"  {d:>2d} ngày ≤ 0%            ", row(gate(d, 0)))
    b = base[base.time < T2].copy(); b["r30"] = ((c / c.shift(720) - 1) * 100).reindex(b.time).values
    for y, g in b.groupby(b.time.dt.year):
        f = lambda z: f"n={len(z):>3} exp={z.r.mean():+.3f}" if len(z) else "   —"
        print(f"  {y}: ARB 30d>0 {f(g[g.r30 > 0])} | ARB 30d≤0 {f(g[g.r30 <= 0])}")


if __name__ == "__main__":
    main()
