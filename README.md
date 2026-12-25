# 오늘의 포지션

공포지수(VXN) TQQQ·SOXS 전략의 하루 단위 포지션을 보여주는 웹페이지입니다.

## 규칙 (미국장 종가 기준)

| | 진입·보유 | 청산 |
|---|---|---|
| **A. TQQQ 매수** (계좌 100%) | VXN < 50일 평균 × 0.95 그리고 QQQ > 200일선 | 하나라도 깨지면 그날 전량 매도 |
| **B. SOXS 공매도** (계좌 20%) | QQQ 0.5% 이상 하락 그리고 VXN ≥ 5일 평균 × 0.95 | +4% 익절, -20% 손절, 최장 5거래일 |

QQQ 200일선은 배당을 반영한 가격으로 계산하므로 증권사 차트와 조금 다를 수 있습니다.

## 방송 화면

주소 끝에 `?live=1`을 붙이면 16:9 방송 화면만 나옵니다. OBS에서는 브라우저 소스에 이 주소를 넣고 너비 1920, 높이 1080으로 정합니다. 자료는 5분마다 다시 확인합니다.

## 구성

- `index.html`: 웹페이지. `data.json`을 읽어 보여줍니다.
- `scripts/strategy.py`: 전략 계산
- `scripts/update.py`: 시세(Yahoo Finance)와 VXN(Cboe)을 받아 `data.json` 갱신
- `.github/workflows/daily.yml`: 평일 자동 실행

## 켜는 방법

1. **Settings → Pages**에서 Source를 `Deploy from a branch`, 브랜치를 `main`, 폴더를 `/ (root)`로 정합니다.
2. **Actions** 탭에서 `매일 포지션 갱신`을 한 번 직접 실행합니다.

직접 실행: `pip install -r requirements.txt && python scripts/update.py`

과거 성과가 미래 수익을 보장하지 않으며, 투자 자문이 아닌 참고 자료입니다.
