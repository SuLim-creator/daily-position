"""공포지수(VXN) TQQQ·SOXS 전략 계산. 입력과 출력만 다루고 네트워크는 쓰지 않는다."""
import math

import pandas as pd

A_VXN_DAYS, A_VXN_K, QQQ_DAYS = 50, 0.95, 200
B_DROP, B_VXN_DAYS, B_VXN_K = -0.005, 5, 0.95
B_TP, B_SL, B_MAX_DAYS = 0.04, 0.20, 5
HISTORY_START = "2026-01-01"
# 누적 수익 계산용 투입 비중과 비용 가정
A_SIZE, B_SIZE = 1.0, 0.3
A_COST, B_COST, B_BORROW = 0.0015, 0.003, 0.10


def _r(v, n=2):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), n)


def compute(df, start=HISTORY_START):
    """df: 날짜 인덱스, 열 qqq_adj, qqq, soxs_adj, soxs, tqqq, vxn(, vxn_est).

    신호는 배당 반영가(_adj), 표시는 실제 종가로 한다.
    VXN이 아직 없는 최근 날짜는 계산하지 않고 pending 으로 알린다.
    """
    df = df.sort_index().dropna(subset=["qqq_adj", "soxs_adj"])
    latest_price_day = df.index[-1]
    last_vxn = df["vxn"].last_valid_index()
    if last_vxn is None:
        raise ValueError("VXN 자료가 없습니다")
    pending = [d.strftime("%Y-%m-%d") for d in df.index[df.index > last_vxn]]
    df = df[df.index <= last_vxn].copy()
    df["vxn"] = df["vxn"].ffill(limit=2)  # 드문 휴장일 차이만 메움
    if len(df) < QQQ_DAYS + 5:
        raise ValueError("자료가 부족합니다")

    df["chg"] = df["qqq_adj"].pct_change()
    df["sma200"] = df["qqq_adj"].rolling(QQQ_DAYS).mean()
    df["v50"] = df["vxn"].rolling(A_VXN_DAYS).mean() * A_VXN_K
    df["v5"] = df["vxn"].rolling(B_VXN_DAYS).mean() * B_VXN_K
    df["a_vxn"] = df["vxn"] < df["v50"]
    df["a_qqq"] = df["qqq_adj"] > df["sma200"]
    df["a_on"] = df["a_vxn"] & df["a_qqq"]
    df["b_drop"] = df["chg"] <= B_DROP
    df["b_vxn"] = df["vxn"] >= df["v5"]
    df["b_sig"] = df["b_drop"] & df["b_vxn"]

    prev = df["a_on"].shift(1, fill_value=False)
    df["a_act"] = [("보유" if p else "매수") if on else ("매도" if p else "현금") for on, p in zip(df["a_on"], prev)]

    # A의 거래별 손익
    a_pnl, buy = [], None
    for act_a, c in zip(df["a_act"], df["tqqq"]):
        if act_a == "매수":
            buy = c
        a_pnl.append(c / buy - 1 if buy and act_a in ("보유", "매도") else None)
        if act_a == "매도":
            buy = None
    df["a_pnl"] = a_pnl

    act, entry, held, pnl, reason = [], [], [], [], []
    e = e_raw = None
    n = 0
    for c, raw, sig in zip(df["soxs_adj"], df["soxs"], df["b_sig"]):
        if e is None:
            if sig:
                e, e_raw, n = c, raw, 0
                act.append("진입"); entry.append(raw); held.append(0); pnl.append(0.0); reason.append("")
            else:
                act.append("대기"); entry.append(None); held.append(None); pnl.append(None); reason.append("")
            continue
        n += 1
        g = 1 - c / e
        why = "익절" if g >= B_TP else "손절" if g <= -B_SL else "기간 만료" if n >= B_MAX_DAYS else ""
        act.append("청산" if why else "보유"); entry.append(e_raw); held.append(n); pnl.append(g); reason.append(why)
        if why:
            e = None
    df["b_act"], df["b_entry"], df["b_held"], df["b_pnl"], df["b_reason"] = act, entry, held, pnl, reason

    # 계좌 기준 일간 수익률 (비용 반영)
    on = df["a_on"].astype(float)
    df["ra"] = A_SIZE * (on.shift(1, fill_value=0.0) * df["tqqq"].pct_change().fillna(0) - on.diff().abs().fillna(0) * A_COST)
    acct, val, curve, days = 1.0, 0.0, [], df.index
    s0 = None
    for i, (a_, g) in enumerate(zip(df["b_act"], df["b_pnl"])):
        if a_ == "진입":
            s0, val = days[i], 0.0
        elif a_ in ("보유", "청산"):
            val = B_SIZE * (g - B_BORROW * (days[i] - s0).days / 365)
            if a_ == "청산":
                acct, val = acct * (1 + val - B_SIZE * B_COST), 0.0
        curve.append(acct * (1 + val))
    df["rb"] = pd.Series(curve, days).pct_change().fillna(0)
    df["r"] = df["ra"] + df["rb"]

    t = df.iloc[-1]
    b_open = t["b_act"] in ("진입", "보유")
    s199 = df["qqq_adj"].iloc[-(QQQ_DAYS - 1):].sum()
    s49 = df["vxn"].iloc[-(A_VXN_DAYS - 1):].sum()
    s4 = df["vxn"].iloc[-(B_VXN_DAYS - 1):].sum()
    est = df["vxn_est"].fillna(False).astype(bool) if "vxn_est" in df else pd.Series(False, df.index)

    def row(d, x):
        return {
            "date": d.strftime("%Y-%m-%d"), "qqq": _r(x["qqq"]), "chg": _r(x["chg"] * 100), "sma200": _r(x["sma200"]),
            "vxn": _r(x["vxn"]), "vxn_est": bool(est[d]), "soxs": _r(x["soxs"]), "a": x["a_act"], "b": x["b_act"],
            "b_reason": x["b_reason"], "b_pnl": _r(x["b_pnl"] * 100, 1) if pd.notna(x["b_pnl"]) else None,
            "tqqq": _r(x["tqqq"]), "a_pnl": _r(x["a_pnl"] * 100, 1) if pd.notna(x["a_pnl"]) else None,
        }

    h = df[df.index >= start]
    tot = lambda s: _r(((1 + s).prod() - 1) * 100, 1)  # noqa: E731
    eq = (1 + h["r"]).cumprod()
    qb = h["qqq_adj"] / df["qqq_adj"].shift(1).reindex(h.index).iloc[0]
    b_done, a_done = h[h["b_act"] == "청산"], h[h["a_act"] == "매도"]

    return {
        "size": {"a": round(A_SIZE * 100), "b": round(B_SIZE * 100)},
        "summary": {"start": h.index[0].strftime("%Y-%m-%d"), "total": tot(h["r"]), "a": tot(h["ra"]), "b": tot(h["rb"]),
                    "mdd": _r((eq / eq.cummax().clip(lower=1) - 1).min() * 100, 1),
                    "a_trades": len(a_done), "a_wins": int((a_done["a_pnl"] > 0).sum()),
                    "b_trades": len(b_done), "b_wins": int((b_done["b_pnl"] > 0).sum())},
        "curve": {"strategy": [_r((v - 1) * 100, 1) for v in eq], "qqq": [_r((v - 1) * 100, 1) for v in qb]},
        "as_of": df.index[-1].strftime("%Y-%m-%d"),
        "latest_price_day": latest_price_day.strftime("%Y-%m-%d"),
        "pending": pending,
        "vxn_estimated": bool(est.iloc[-5:].any()),
        "price": {"qqq": _r(t["qqq"]), "tqqq": _r(t["tqqq"]), "soxs": _r(t["soxs"]), "vxn": _r(t["vxn"]), "chg": _r(t["chg"] * 100)},
        "a": {"action": t["a_act"], "on": bool(t["a_on"]), "qqq_ok": bool(t["a_qqq"]), "vxn_ok": bool(t["a_vxn"]),
              "sma200": _r(t["sma200"]), "vxn_limit": _r(t["v50"])},
        "b": {"action": t["b_act"], "open": b_open, "drop_ok": bool(t["b_drop"]), "vxn_ok": bool(t["b_vxn"]),
              "vxn_limit": _r(t["v5"]), "reason": t["b_reason"],
              "entry": _r(t["b_entry"]) if pd.notna(t["b_entry"]) else None,
              "pnl": _r(t["b_pnl"] * 100, 1) if pd.notna(t["b_pnl"]) else None,
              "held": int(t["b_held"]) if pd.notna(t["b_held"]) else None,
              "days_left": B_MAX_DAYS - int(t["b_held"]) if b_open else None,
              "tp": _r(t["b_entry"] * (1 - B_TP)) if b_open else None,
              "sl": _r(t["b_entry"] * (1 + B_SL)) if b_open else None},
        # 다음 거래일 종가가 넘어야 할 값. 그날 값이 평균에 들어가는 것까지 반영한다.
        "next": {"a_qqq_above": _r(s199 / (QQQ_DAYS - 1)),
                 "a_vxn_below": _r(A_VXN_K * s49 / (A_VXN_DAYS - A_VXN_K)),
                 "b_qqq_below": _r(t["qqq"] * (1 + B_DROP)),
                 "b_vxn_above": _r(B_VXN_K * s4 / (B_VXN_DAYS - B_VXN_K))},
        "history": [row(d, x) for d, x in h.iloc[::-1].iterrows()],
    }, df
