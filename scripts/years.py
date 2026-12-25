"""시작 연도별 누적 성적. 2025년 말까지는 data/past.csv(한 번 계산해 둔 일간 수익률, %), 그 뒤는 매일 받은 시세로 잇는다."""
import pathlib

import numpy as np
import pandas as pd

from mix import simulate

PAST = pathlib.Path(__file__).resolve().parent.parent / "data" / "past.csv"
FIRST_YEAR, FIRST_DAY = 2001, "2001-06-02"  # 공포지수(VXN)의 50일 평균까지 갖춰진 뒤
POINTS = 240


def join(full):
    """과거 일간 수익률 뒤에 새로 받은 자료를 붙인다."""
    past = pd.read_csv(PAST, index_col="date", parse_dates=True) / 100
    cut = past.index[-1]
    if cut not in full.index:
        raise ValueError(f"새 자료에 {cut.date()} 시세가 없어 이을 수 없습니다")
    live = pd.DataFrame({"r": full["r"], **{k: full[k + "_adj"].ffill().pct_change() for k in ("qqq", "gld", "bill")}})
    d = pd.concat([past, live[live.index > cut]])
    out = (1 + d[["qqq", "gld", "bill"]]).cumprod().add_suffix("_adj")
    out["r"] = d["r"]
    return out


def _stat(eq, days):
    """[누적 수익률, 최대 낙폭, 연평균 수익률] %"""
    end = eq.iloc[-1]
    return [round(float(v) * 100, 1) for v in (end - 1, (eq / eq.cummax().clip(lower=1) - 1).min(), end ** (365.25 / days) - 1)]


def compute_years(full):
    df = join(full)
    years = {}
    for y in range(FIRST_YEAR, df.index[-1].year + 1):
        start = FIRST_DAY if y == FIRST_YEAR else f"{y}-01-01"
        first = int(df.index.searchsorted(pd.Timestamp(start)))
        days = (df.index[-1] - df.index[first - 1]).days
        eq = {"mix": simulate(df, start)[0], "vxn": (1 + df["r"].iloc[first:]).cumprod(),
              "qqq": df["qqq_adj"].iloc[first:] / df["qqq_adj"].iloc[first - 1]}
        pick = np.unique(np.linspace(0, len(df) - first - 1, POINTS).astype(int))
        years[str(y)] = {**{k: _stat(e, days) for k, e in eq.items()},
                         "c": {k: [1] + [float(f"{v:.4g}") for v in e.iloc[pick]] for k, e in eq.items()}}
    return {"as_of": df.index[-1].strftime("%Y-%m-%d"), "years": years}
