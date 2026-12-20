# Crypto Entry Scanner — Binance Edition v1.0

15분봉 방향 판별과 5분봉 진입 타점 후보를 결합한 무료 연구용 웹앱.
기존 Global Swing Scanner / Korea Swing Scanner와 독립된 프로젝트입니다.
**읽기 전용 공개 REST API를 사용하며 API Key·Secret·로그인·계좌·주문 권한이 필요하지 않습니다.**

## 태블릿 배포
1. ZIP 압축 해제. GitHub에서 https://github.com/new 열고 새 저장소 `crypto-entry-scanner` 생성.
2. 아래 **6개 파일**을 저장소 루트에 전부 업로드: app.py, engine.py, binance_api.py,
   requirements.txt, README.md, test_engine.py. Commit changes.
   ZIP 자체가 아니라 압축을 푼 개별 파일을 업로드합니다.
3. https://share.streamlit.io → GitHub 연결 → Create app.
4. Repository: 본인ID/crypto-entry-scanner / Branch: main / Main file path: app.py.
   Advanced settings에서 Python 3.12를 선택할 수 있으면 권장.
5. Deploy. 생성된 주소를 Android Chrome 또는 삼성 인터넷에서 엽니다.
   홈 화면에 추가할 수 있습니다. 기존 두 저장소는 변경하지 않습니다.

Streamlit Community Cloud 무료 호스팅에는 자원/수면 제한이 있습니다.
Binance는 지역 및 IP에 따라 API 접근을 제한할 수 있습니다. HTTP 403/451 또는 rate limit
(418/429) 발생 시 앱은 오류를 표시하고 스캔을 중단합니다. 기술적 우회는 하지 않습니다.
대신 CSV 가져오기와 가상 데이터 모드를 제공해 화면·엔진을 확인할 수 있습니다.
실제 이용 가능 여부, 거래소 정책 및 거주 지역 관련 규정을 확인하세요.

## 사용 순서
- 시장: USDT Spot 또는 USDT 선형 무기한 계약 (COIN-M/USDC/기타 계약 제외).
  Binance 종목 목록의 TRADING 상태와 quoteAsset을 확인하고 Perp에서는 PERPETUAL 및 USDT 증거금만 선택.
- 시장 스캔: 24시간 거래대금 상위 종목과 사용자 선택 목록을 5~30개씩 조회.
  Long/Short 후보, 현재 스프레드/호가 이격, 임박 상태, 봉 종료 시간을 표시.
  Spot은 Long만 표시. Short 후보는 무기한 계약에서만 연구합니다.
- 종목 분석: 5m/15m 캔들, EMA 9/21/50, 박스 고/저, CVD, 거래량, RSI, ATR, Taker 체결량,
  OI 변화, 최신 Funding Rate, Mark Price. EMA3/9는 독립 전략의 조건으로 사용합니다.
- 자동 갱신: 선택 종목 화면에서 30초 주기로 폴링(옵션, 기본 꺼짐). 브라우저 세션이 열린 동안만.
  시장 전체 스캔은 수동으로 실행. API 캐시 15~120초. WebSocket이나 상시 서버, 알림 기능은 미포함.
- 백테스트: 3/7/14/30일 설정. 4개 전략 × 가능한 방향을 각각 비중복 거래로 테스트.
  Spot은 Long만. 승률, 평균 R, 합계 R, 종료 거래 기준 R 낙폭 및 Profit Factor, 거래 CSV.
- 위험 계산기: 최근 4봉 구조적 저점/고점에 0.1 ATR 버퍼, 목표 R, 비용 반영 손익비.
  사용자 직접 입력 손실 한도(기본 0, 수량 미표시)와 선택적 총자금으로 이론상의 수량 상한,
  명목액, 명목액/총자금 비율을 계산. 실제 체결 수량이 아니며 거래소 주문 단위·청산·증거금 미반영.

## 전략 기준 (초기 연구 가설)
15분봉: 확정된 5분봉 3개를 결합. KST 표시, 내부는 UTC로 저장.
EMA9 > EMA21 > EMA50, EMA21 상승(3봉 전 비교), 종가 EMA21 위 → LONG bias. 반대 → SHORT.
최소 50연속 15분봉 필요. 5분봉도 50연속 유효 봉 필요.
진행 중 5분봉은 API의 close time을 확인해 제외합니다. 누락된 봉을 보간하지 않습니다.
15분봉 미완료 그룹 또는 3개 중 하나라도 누락되면 해당 15분봉은 사용하지 않습니다.
현재 거래소 서버 시간 기준 최근 확정봉 누락 및 호가 미확인 시 실시간 후보 판단 보류.

### A. Pullback
- 15m 방향 일치.
- 직전 3개 5m 봉이 EMA21 부근에 접근(가격과 EMA21 거리 0.2ATR 이내 또는 관통).
- 직전 종가 EMA9 반대쪽, 현재 종가 EMA9 및 직전 고가(Short는 저가)를 돌파.
- 방향성 양봉/음봉, 공통 필터 통과.

### B. Volatility Contraction Breakout
- 15m 방향 일치, 이전 6개 15m 봉 방향 변화가 최소 1 ATR.
- 현재 봉 제외 이전 12개 5m 봉의 박스. 후반 6봉 범위가 앞선 6봉의 90% 이하.
- 박스 상단/하단을 종가로 돌파, 피벗 이격 최대 0.65ATR.

### C. Trend Continuation
- 15m 방향/선행 움직임 일치.
- 직전 3봉에서 EMA9 얕은 접근, 모든 직전 종가 EMA21 방향 유지.
- 3봉 고점/저점 돌파, 깊은 EMA21 접근을 제외.
- 기존 포지션을 읽거나 실제 피라미딩하지 않습니다. 독립 신규 신호 후보로 검증.

### D. EMA 3/9 Cross (실험)
15분봉 EMA3 상향/하향 EMA9 교차가 발생한 봉 종료에만 발생.
A~C와 달리 15m 정배열 조건을 강제하지 않으며 기타 공통 필터를 적용합니다.

### 공통 필터
- 직전 20개 5m 평균 거래량 대비 1.3배 이상.
- Taker Buy Quote / Quote Volume: 방향 일치, Long 53% 이상, Short 47% 이하(설정 가능).
  Taker 자료가 없을 때 자동 통과시키지 않음. CSV에서 불가한 경우 사용자가 필터를 명시적으로 해제.
- 종가 EMA21 방향 이격 최대 2ATR, 예상 손절 거리 0.45~2.5ATR 및 가격 변동 1.2% 이내.
- 실시간 후보만 현재 bid/ask spread (기본 5bps) 및 현재 mid와 확정 종가 이격 검사.
  호가와 가격은 스냅샷이며 체결 가격 보장이 아님.
- CVD: quote 자산 기준 (2×TakerBuyQuote − QuoteVolume)의 누적. 집계 시작점에 따라 절대수준 달라짐.
- Funding/OI는 종목 상세 참고용. 역사적 OI/펀딩/스프레드를 신호나 백테스트에 소급 사용하지 않음.
- 모든 숫자는 실증적으로 최적화된 값이 아니라 조절 가능한 가설.

## 백테스트 방법과 주의
신호 5분봉 종료 이후 다음 봉 시가를 가상 진입 기준으로 사용하고 편도 불리한 슬리피지를 반영합니다.
신호봉 저점/고점 구조 손절 사용. 진입 갭이 너무 크거나 손절거리 범위 위반 시 거래 제외.
목표는 실제 가상 진입가 기준 초기 위험의 2배(변경 가능).
같은 봉에서 손절·목표가 모두 닿으면 손절 우선. 갭 손절은 불리한 시가 사용.
최대 보유기간 도달 시 확정 봉 종가 가상 청산. 편도 수수료 및 슬리피지 둘 다 입출 적용.
다른 전략/방향을 독립적으로 평가하므로 결과를 합산해서는 안 됩니다.
미청산 포지션과 데이터 누락으로 판정 불가인 거래는 제외/별도 집계합니다(결측 편향 가능).
현재 가격 데이터로 계산 가능한 기술 전략만 검증합니다. 실제 청산, 펀딩, 호가 깊이,
거래소 중단, 최소 주문 단위, 틱 크기, 계약별 유지증거금, 강제 청산 및 거래 집행 미반영.
합계 R 및 누적 R 낙폭은 레버리지 수익률/CAGR/실제 포트폴리오 MDD가 아닙니다.
고레버리지 사용 시 손절을 설정해도 예상 손실을 초과할 수 있습니다.

## CSV 모드
UTF-8 CSV:
```
End,Open,High,Low,Close,Volume,QuoteVolume,TakerBuyQuote
2025-01-01T00:05:00Z,100,102,99,101,5,500,300
```
End는 **5분봉 종료 시각** (UTC ISO8601), Open time 아님.
최소 150개 이상 연속 봉과 충분한 사전 데이터 필요. QuoteVolume/TakerBuyQuote 없으면 필터를 해제.
가상 데이터는 화면/엔진 테스트용이며 실제 가격이나 투자 신호가 아닙니다.
출력되는 분석 CSV의 End 컬럼을 그대로 재사용할 수 있습니다.

## 테스트/로컬 실행
```
python -m pip install -r requirements.txt
streamlit run app.py
python -m unittest -v test_engine.py
```
Python 컴파일 성공, 10개 계산 단위 테스트 통과:
- 미완료 API 봉 제거, 정확한 종료시각 및 Taker 필드 파싱
- 15분봉 3개 집계 및 누락봉 미보간
- 과거 신호 미래 봉 비참조 및 교차 신호 15분봉 종료시점
- Taker 자료 부재 처리 및 비용 반영 위험 계산
- 다음 봉 시가 진입 / 동시 손절 우선 / Short 갭 손절 / 누락 거래 제외

실제 Binance 공개 API 연결 검증 완료: Spot/USDT Perp 서버 시간, 거래 가능 종목 목록,
BTCUSDT 확정 5분봉 600개, 15분봉 집계 200개, bid/ask spread, Perp mark/funding/OI/OI 30분 변화.
Streamlit 1.68.0 AppTest로 초기 화면, 가상 종목 분석, 가상 백테스트, 실제 BTCUSDT 스캔 및
실제 BTCUSDT Perp 상세 화면까지 예외 없이 실행 확인. AppTest는 브라우저 렌더링과 별도입니다.
실제 Android 태블릿의 시각적 레이아웃, Streamlit Community Cloud 배포, 모든 종목 및 장시간 폴링은
미검증입니다. 무료 운영은 호스팅/거래소 정책에 따라 제한될 수 있습니다.
실제 투자 성과 및 실거래 체결은 검증하지 않았습니다.

공식 문서:
https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data
https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market
https://www.binance.com/en/support/faq/detail/360033525271
