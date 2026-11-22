"""
setup_stats.py — Số liệu ĐO ĐƯỢC của các setup trong "Gợi ý vùng vào lệnh" (card ARB).

Nguồn: research/phase10_setups.py — dựng lại card từng nến H1, 02/2024→11/2026, SL & mục tiêu đúng
như card, net sau phí 0.1%, timeout 168h. Chạy lại script rồi cập nhật bảng này khi có data mới.
KẾT LUẬN CHUNG: chưa setup nào có khoảng tin cậy 95% nằm hẳn trên 0 với mẫu đủ lớn.
"""
PERIOD = "02/2024–11/2026"

SETUP_STATS = {
    # key: n lệnh, wr %, exp R/lệnh (net), CI95 — chạy phase10 ngày 22/11/2026
    "S_retest":    {"n": 210, "wr": 24, "exp": -0.08, "ci": (-0.33, 0.17)},
    "S_rejection": {"n": 186, "wr": 34, "exp": 0.20, "ci": (-0.10, 0.49),
                    "conf": {"n": 26, "wr": 65, "exp": 0.75}},
    "S_breakdown": {"n": 190, "wr": 29, "exp": 0.34, "ci": (-0.04, 0.73)},
    "L_retest":    {"n": 85, "wr": 24, "exp": 0.12, "ci": (-0.49, 0.73)},
    "L_pullback":  {"n": 61, "wr": 57, "exp": -0.04, "ci": (-0.25, 0.18)},
    "L_breakout":  {"n": 84, "wr": 20, "exp": -0.09, "ci": (-0.53, 0.36)},
}

# Nới SL tối thiểu 1.5 ATR (phase10 biến thể B): tỉ lệ thắng tăng nhưng kỳ vọng KHÔNG tăng.
WIDE_SL_NOTE = ("Backtest: nới SL ra ≥1.5 ATR làm tỉ lệ thắng tăng (vd 24%→34%) nhưng kỳ vọng không tăng — "
                "chỉ là đổi RR lấy tỉ lệ thắng, không bên nào hơn.")


def hist(key):
    """dict gọn cho card/JS: {n, wr, exp, text, short}. None nếu không có số."""
    s = SETUP_STATS.get(key)
    if not s:
        return None
    lo, hi = s["ci"]
    proven = lo > 0
    text = (f"Backtest {PERIOD}: {s['n']} lệnh · thắng {s['wr']}% · {s['exp']:+.2f}R/lệnh "
            f"(khoảng tin cậy {lo:+.2f}…{hi:+.2f}"
            + (")" if proven else " → chưa chứng minh có lời)"))
    c = s.get("conf")
    if c:
        text += (f". Bản CHỜ NẾN XÁC NHẬN: {c['n']} lệnh · thắng {c['wr']}% · {c['exp']:+.2f}R "
                 f"— mẫu nhỏ, đang ghi sổ đo live")
    return {"n": s["n"], "wr": s["wr"], "exp": s["exp"], "text": text + ".",
            "short": f"lịch sử thắng {s['wr']}%, {s['exp']:+.2f}R/lệnh (n={s['n']}, chưa chứng minh có lời)"}
