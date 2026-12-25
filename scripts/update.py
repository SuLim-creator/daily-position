"""시세를 받아 data.json 을 만든다. GitHub Actions 가 매일 실행한다."""
import csv
import io
import json
import pathlib
import urllib.request
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from mix import compute_mix
from strategy import compute
from years import compute_years

CBOE = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VXN_History.csv"
OUT = pathlib.Path(__file__).resolve().parent.parent / "data.json"
YEARS = OUT.with_name("years.json")
DATA_START = "2024-06-03"  # 2026년 첫날의 200일 평균까지 계산할 수 있는 날
NY = ZoneInfo("America/New_York")


def yahoo(symbol):
    t = yf.Ticker(symbol)
    d = t.history(start=DATA_START, auto_adjust=False)
    if d.empty:
        raise RuntimeError(f"{symbol} 시세를 받지 못했습니다")
    d.index = pd.to_datetime(d.index.date)
    d = d[~d.index.duplicated(keep="last")]
    return fill_last(d, symbol, t.history_metadata or {})


def fill_last(d, symbol, meta):
    """야후가 마감 뒤에 마지막 날 일봉을 비워 둘 때가 있어, 같이 오는 정규장 종가로 채운다."""
    price, when = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if not price or not when:
        return d
    when = pd.Timestamp(when, unit="s", tz="UTC") if isinstance(when, (int, float)) else pd.Timestamp(when)
    day = pd.Timestamp((when if when.tzinfo else when.tz_localize("UTC")).tz_convert(NY).date())
    if day >= d.index[-1] and (day not in d.index or pd.isna(d.at[day, "Close"])):
        print(f"{symbol} {day.date()} 일봉이 비어 있어 정규장 종가 {price} 로 채움")
        d.loc[day, ["Close", "Adj Close"]] = float(price)
    return d


def vxn():
    parts = []
    try:
        req = urllib.request.Request(CBOE, headers={"User-Agent": "Mozilla/5.0"})
        text = urllib.request.urlopen(req, timeout=30).read().decode("utf-8-sig")
        rows = {}
        for r in csv.DictReader(io.StringIO(text)):
            r = {k.strip().upper(): v for k, v in r.items() if k}
            rows[pd.to_datetime(r["DATE"])] = float(r["CLOSE"])
        parts.append(pd.Series(rows))
    except Exception as ex:  # noqa: BLE001
        print("CBOE 실패, Yahoo 로 대체:", ex)
    try:
        parts.append(yahoo("^VXN")["Close"].dropna())
    except Exception as ex:  # noqa: BLE001
        print("Yahoo VXN 실패:", ex)
    if not parts:
        raise RuntimeError("VXN 자료를 받지 못했습니다")
    s = parts[0]
    for p in parts[1:]:
        s = s.combine_first(p)
    return s.sort_index()


def mix(full):
    """나스닥·금·공포지수 전략과 시작 연도별 성적. 실패하면 직전 값을 그대로 두고, 화면에는 그 값의 기준일이 나온다."""
    try:
        g = yahoo("GLD")
        try:
            b = yahoo("SGOV")
        except Exception as ex:  # noqa: BLE001
            print("SGOV 실패, BIL 로 대체:", ex)
            b = yahoo("BIL")
        full = full.assign(gld=g["Close"], gld_adj=g["Adj Close"], bill_adj=b["Adj Close"])
        out = compute_mix(full)[0]
    except Exception as ex:  # noqa: BLE001
        print("나스닥·금·공포지수 계산 실패, 직전 값 유지:", ex)
        return json.loads(OUT.read_text(encoding="utf-8")).get("mix") if OUT.exists() else None, None
    try:
        return out, compute_years(full)
    except Exception as ex:  # noqa: BLE001
        print("연도별 성적 계산 실패, 직전 값 유지:", ex)
        return out, None


def main():
    q, s, t = yahoo("QQQ"), yahoo("SOXS"), yahoo("TQQQ")
    df = pd.DataFrame({"qqq_adj": q["Adj Close"], "qqq": q["Close"], "soxs_adj": s["Adj Close"], "soxs": s["Close"], "tqqq": t["Close"]})
    df["vxn"] = vxn().reindex(df.index)
    now = datetime.now(NY)
    if now.time() < time(16, 20):  # 장중 값은 쓰지 않는다
        df = df[df.index.date < now.date()]
    out, full = compute(df)
    m, years = mix(full)
    out["mix"] = m
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if out["as_of"] < old.get("as_of", ""):  # 시세가 덜 온 날에는 이미 올린 더 최근 자료를 지킨다
        print(f"받은 시세가 {out['as_of']} 까지라 올려 둔 {old['as_of']} 자료를 그대로 둡니다")
        return
    out["updated_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if years:
        YEARS.write_text(json.dumps(years, separators=(",", ":")) + "\n", encoding="utf-8")
        print("연도별 성적:", ", ".join(f"{y}~ {v['mix'][0]}%/{v['vxn'][0]}%" for y, v in years["years"].items()))
    print(out["as_of"], "A:", out["a"]["action"], "B:", out["b"]["action"], "VXN 대기:", out["pending"])
    if m:
        print(m["as_of"], "QQQ:", m["qqq"]["action"], "GLD:", m["gld"]["action"], "누적", m["summary"]["total"], "다음 확인", m["check"])


if __name__ == "__main__":
    main()
