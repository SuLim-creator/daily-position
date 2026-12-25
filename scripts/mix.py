"""나스닥·금·공포지수 전략 계산. 공포지수 칸은 strategy.compute 가 만든 일간 수익률(r)을 그대로 쓴다.

- 나스닥(QQQ)과 금(GLD): 월말 종가가 200일 평균보다 위면 보유, 아니면 초단기 미국채 ETF.
  신호가 바뀌었거나 비중이 5%p 넘게 벗어났을 때만 다음 거래일 종가에 맞춘다.
- 공포지수 칸: 분기 말에 20%를 넘은 만큼만 나스닥·금 칸으로 옮긴다. 줄어들어도 채우지 않는다.
  고점 대비 -50%면 중단하고, 1년 뒤부터 월말마다 최근 1년 계산 수익이 플러스면 재개한다.
"""
import numpy as np
import pandas as pd
from pandas.tseries.holiday import (AbstractHolidayCalendar, GoodFriday, Holiday, USLaborDay, USMartinLutherKingJr,
                                    USMemorialDay, USPresidentsDay, USThanksgivingDay, nearest_workday,
                                    sunday_to_monday)
from pandas.tseries.offsets import CustomBusinessDay

from strategy import A_SIZE, B_SIZE, HISTORY_START, _r

W_QQQ, W_GLD, W_VXN = 0.55, 0.25, 0.20
TREND_DAYS = 200
BAND = 0.05
COST = 0.0015
STOP, YEAR = 0.50, 252
SHARE_Q = W_QQQ / (W_QQQ + W_GLD)  # 공포지수 칸을 뺀 나머지에서 나스닥이 차지하는 몫


class NYSE(AbstractHolidayCalendar):
    rules = [
        Holiday("새해", month=1, day=1, observance=sunday_to_monday), USMartinLutherKingJr, USPresidentsDay, GoodFriday,
        USMemorialDay, Holiday("준틴스", month=6, day=19, start_date="2022-01-01", observance=nearest_workday),
        Holiday("독립기념일", month=7, day=4, observance=nearest_workday), USLaborDay, USThanksgivingDay,
        Holiday("성탄절", month=12, day=25, observance=nearest_workday),
    ]


TRADING_DAY = CustomBusinessDay(calendar=NYSE())


def next_day(d):
    return pd.Timestamp(d) + TRADING_DAY


def next_check(d):
    """d 다음에 오는 첫 월말 거래일."""
    d = next_day(d)
    while next_day(d).month == d.month:
        d = next_day(d)
    return d


def simulate(df, start, log=None):
    """start 뒤 첫 거래일부터 55 / 25 / 20으로 새로 시작해 하루씩 계산한다.

    df 에는 qqq_adj, gld_adj, bill_adj, r 열이 있어야 한다. log 에 리스트를 주면 하루하루의 상태를 담는다.
    """
    idx, n = df.index, len(df)
    avg = {k: df[k + "_adj"].rolling(TREND_DAYS).mean() for k in ("qqq", "gld")}
    up_q, up_g = ((df[k + "_adj"] > avg[k]).to_numpy() for k in ("qqq", "gld"))
    rq, rg, rb = (df[k + "_adj"].pct_change().fillna(0).to_numpy() for k in ("qqq", "gld", "bill"))
    rv = df["r"].to_numpy()
    paper = np.cumprod(1 + rv)  # 중단 중에도 계속 계산하는 공포지수 전략 성적
    mon = idx.month.to_numpy()
    month_end = np.append(mon[1:] != mon[:-1], next_day(idx[-1]).month != mon[-1])

    first = int(idx.searchsorted(pd.Timestamp(start)))
    base = first - 1
    last_check = np.flatnonzero(month_end[:base + 1])[-1]
    want_q, want_g = bool(up_q[last_check]), bool(up_g[last_check])  # 월말에 정한 신호
    q, g = W_QQQ * want_q, W_GLD * want_g
    c, v = 1 - W_VXN - q - g, W_VXN
    have_q, have_g = want_q, want_g  # 실제로 들고 있는지 (다음 거래일 종가에 바뀐다)
    vxn_on, off, nav, peak, order = True, None, 1.0, 1.0, False
    side_q = side_g = 1.0  # 칸별 성적
    eq, adjusts = [], 0

    for i in range(first, n):
        q, g, c = q * (1 + rq[i]), g * (1 + rg[i]), c * (1 + rb[i])
        side_q *= 1 + (rq[i] if have_q else rb[i])
        side_g *= 1 + (rg[i] if have_g else rb[i])
        memo = []
        if vxn_on:
            v, nav = v * (1 + rv[i]), nav * (1 + rv[i])
            peak = max(peak, nav)
            if nav / peak - 1 <= -STOP:
                c, v, vxn_on, off = c + v, 0.0, False, i
                memo.append("공포지수 칸 중단")

        if order:  # 전날 월말 확인에서 정한 대로 맞춘다
            core = q + g + c
            fee = COST * (abs(core * SHARE_Q * want_q - q) + abs(core * (1 - SHARE_Q) * want_g - g))
            core -= fee
            q, g = core * SHARE_Q * want_q, core * (1 - SHARE_Q) * want_g
            c = core - q - g
            side_q *= 1 - COST * (have_q != want_q)
            side_g *= 1 - COST * (have_g != want_g)
            have_q, have_g, order, adjusts = want_q, want_g, False, adjusts + 1
            memo.append("비중 조정")

        act_q, act_g = ("보유" if have_q else "대기"), ("보유" if have_g else "대기")
        if month_end[i]:
            total, moved = q + g + c + v, False
            if vxn_on and mon[i] % 3 == 0 and v > W_VXN * total:
                c, v, moved = c + v - W_VXN * total, W_VXN * total, True
                memo.append("공포지수 이익 옮김")
            elif not vxn_on and i - off >= YEAR and paper[i] > paper[i - YEAR]:
                keep = 1 - W_VXN * total / (q + g + c)
                q, g, c, v = q * keep, g * keep, c * keep, W_VXN * total
                vxn_on, nav, peak = True, 1.0, 1.0
                memo.append("공포지수 칸 재개")
            want_q, want_g = bool(up_q[i]), bool(up_g[i])
            if want_q != have_q:
                act_q = "매수" if want_q else "매도"
            if want_g != have_g:
                act_g = "매수" if want_g else "매도"
            core = q + g + c
            gap = max(abs(q - core * SHARE_Q * want_q), abs(g - core * (1 - SHARE_Q) * want_g)) / total
            order = moved or gap > BAND or want_q != have_q or want_g != have_g

        total = q + g + c + v
        eq.append(total)
        if log is not None:
            log.append({"i": i, "q": act_q, "g": act_g, "vxn_on": vxn_on, "w": [round(k / total * 100) for k in (q, g, v)],
                        "total": total, "memo": ", ".join(memo)})

    return pd.Series(eq, idx[first:]), {
        "base": base, "avg": avg, "up_q": bool(up_q[-1]), "up_g": bool(up_g[-1]), "want_q": want_q, "want_g": want_g,
        "q": q, "g": g, "c": c, "v": v, "vxn_on": vxn_on, "off": off, "drawdown": nav / peak - 1, "order": order,
        "adjusts": adjusts, "side_q": side_q, "side_g": side_g, "paper": paper[-1] / paper[base],
    }


def compute_mix(df, start=HISTORY_START):
    """df: strategy.compute 가 돌려준 표에 gld, gld_adj, bill_adj 열을 더한 것."""
    df = df.copy()
    if df[["gld", "gld_adj", "bill_adj"]].iloc[-1].isna().any():
        raise ValueError("GLD 또는 미국채 ETF의 마지막 날 시세가 없습니다")
    df[["gld", "gld_adj", "bill_adj"]] = df[["gld", "gld_adj", "bill_adj"]].ffill()
    log = []
    eq, s = simulate(df, start, log)
    idx, end = df.index, eq.iloc[-1]

    rows, before = [], 1.0
    for d in log:
        x = df.iloc[d["i"]]
        rows.append({
            "date": idx[d["i"]].strftime("%Y-%m-%d"), "q": d["q"], "g": d["g"],
            "a": x["a_act"] if d["vxn_on"] else "중단", "b": x["b_act"] if d["vxn_on"] else "중단", "w": d["w"],
            "day": _r((d["total"] / before - 1) * 100), "cum": _r((d["total"] - 1) * 100, 1),
            "qqq": _r(x["qqq"]), "gld": _r(x["gld"]), "memo": d["memo"],
        })
        before = d["total"]

    t, core = df.iloc[-1], s["q"] + s["g"] + s["c"]
    qb = df["qqq_adj"].iloc[s["base"] + 1:] / df["qqq_adj"].iloc[s["base"]]

    def side(k, act, target, up):
        price, avg = t[k], s["avg"][k].iloc[-1]
        return {"action": act, "target": round(target * 100), "price": _r(price), "sma200": _r(avg),
                "gap": _r((t[k + "_adj"] / avg - 1) * 100, 1), "above": up}

    out = {
        "as_of": idx[-1].strftime("%Y-%m-%d"),
        "qqq": side("qqq", rows[-1]["q"], W_QQQ, s["up_q"]),
        "gld": side("gld", rows[-1]["g"], W_GLD, s["up_g"]),
        "vxn": {"on": s["vxn_on"], "target": round(W_VXN * 100), "tqqq": round(W_VXN * A_SIZE * 100),
                "soxs": round(W_VXN * B_SIZE * 100), "drawdown": _r(s["drawdown"] * 100, 1) if s["vxn_on"] else None,
                "stop": round(STOP * 100), "off_since": None if s["vxn_on"] else idx[s["off"]].strftime("%Y-%m-%d")},
        "now": {"qqq": _r(s["q"] / end * 100, 1), "gld": _r(s["g"] / end * 100, 1), "vxn": _r(s["v"] / end * 100, 1),
                "bill": _r(s["c"] / end * 100, 1)},
        # 월말 신호대로 맞출 때 전체 금액에서 차지할 비중
        "goal": {"qqq": round(core * SHARE_Q * s["want_q"] / end * 100), "gld": round(core * (1 - SHARE_Q) * s["want_g"] / end * 100)},
        "order": next_day(idx[-1]).strftime("%Y-%m-%d") if s["order"] else None,
        "check": next_check(idx[-1]).strftime("%Y-%m-%d"),
        "summary": {"start": eq.index[0].strftime("%Y-%m-%d"), "total": _r((end - 1) * 100, 1),
                    "mdd": _r((eq / eq.cummax().clip(lower=1) - 1).min() * 100, 1), "adjusts": s["adjusts"],
                    "qqq": _r((s["side_q"] - 1) * 100, 1), "gld": _r((s["side_g"] - 1) * 100, 1),
                    "vxn": _r((s["paper"] - 1) * 100, 1),
                    "hold": _r((qb.iloc[-1] - 1) * 100, 1), "hold_mdd": _r((qb / qb.cummax().clip(lower=1) - 1).min() * 100, 1)},
        "curve": {"strategy": [_r((k - 1) * 100, 1) for k in eq], "qqq": [_r((k - 1) * 100, 1) for k in qb]},
        "history": rows[::-1],
    }
    return out, eq
