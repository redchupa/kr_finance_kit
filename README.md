# Finance Kit

**[English](README.en.md)** · 한국어

거실 태블릿이나 휴대폰 Home Assistant에서 국내·미국 주식, 코인, 환율, 보유 종목 손익, 공시까지 한눈에 확인하세요.
대시보드를 직접 꾸밀 필요도, 증권사 계정을 연결할 필요도 없습니다.

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5?style=flat-square&logo=homeassistantcommunitystore&logoColor=white)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.6%2B-03A9F4?style=flat-square&logo=home-assistant&logoColor=white)](https://www.home-assistant.io)
[![Releases](https://img.shields.io/github/v/release/redchupa/kr_finance_kit?style=flat-square)](https://github.com/redchupa/kr_finance_kit/releases)

---

## 왜 Finance Kit인가요

- **설치하자마자 바로 쓰는 전용 화면** — 설치하면 Home Assistant 왼쪽 메뉴에 `Finance Kit` 화면이 생깁니다. 복잡한 대시보드 설정 없이 코스피·나스닥·관심 종목·코인·보유 현황·공시를 한곳에서 볼 수 있습니다.
- **코드를 몰라도 쉽게 종목 추가** — 국내 대형주·코스닥·ETF, 미국 빅테크·ETF, 주요 코인, 금·원유·환율까지 카테고리에서 골라 클릭 한 번으로 추가할 수 있습니다. OpenDart 무료 키를 넣으면 국내 상장사 전체(2,600여 개)를 한글 이름으로 바로 검색할 수 있습니다.
- **보유 종목 손익과 목표가·손절가 알림** — 종목을 눌러 수량과 평단가, 원하는 목표가·손절가를 적어두면 총 평가금액과 수익률을 원화로 합산해 보여주고, 설정한 가격에 도달하면 화면과 휴대폰 알림으로 알려줍니다.
- **김치 프리미엄 자동 계산** — 비트코인 원화(`BTC-KRW`)와 달러(`BTC-USD`)를 함께 추가해 두면 현재 김치 프리미엄이 상단에 자동으로 표시됩니다.
- **내 취향대로 꾸미는 화면** — 13가지 카드 테마, 6가지 레이아웃(카드·리스트·컴팩트·빅넘버·히트맵·티커테이프), 상승 색상(한국식 빨강 / 글로벌 초록), 섹션 순서와 미니 차트까지 클릭으로 바꿀 수 있습니다.
- **음성 비서와 자동화 알림** — "삼성전자 지금 얼마야?"처럼 말로 물어보거나, 장 마감 요약·급등락 알림·신규 공시 알림을 휴대폰으로 받아볼 수 있습니다.
- 기본 설정은 공개 시세를 사용합니다. 키움을 선택하면 인증과 현재가 조회만 수행합니다. 주문과 잔고 조회는 지원하지 않습니다.

<table>
<tr>
<td width="33%"><img src="docs/screenshots/보유종목현황.png" alt="보유 종목 현황"></td>
<td width="33%"><img src="docs/screenshots/지수.png" alt="지수 및 환율"></td>
<td width="33%"><img src="docs/screenshots/종목.png" alt="관심 종목 시세"></td>
</tr>
</table>

---

## 키움증권 시세 연결 (선택)

키움증권 REST API로 국내·미국 주식 **현재가**를 받아옵니다(국내 종목은 같은 응답의 상세 정보 포함). 주문과 잔고 조회는 하지 않습니다. 연결하지 않아도 모든 기능은 Yahoo 공개 시세로 동작합니다.

**1. 키움에서 준비하기**

1. 키움증권 계좌를 개설합니다.
2. [키움 OpenAPI 포털](https://openapi.kiwoom.com/main/home)에 로그인해 REST API 사용을 신청하고 앱을 등록합니다.
3. 앱 설정의 허용 IP에 **Home Assistant가 인터넷에 접속하는 공인 IP**를 등록합니다. 공유기 관리 화면의 WAN IP를 보거나, HA와 같은 네트워크에서 'what is my ip'를 검색하면 나옵니다.
4. **실전투자용** App Key와 Secret Key를 확인합니다. 모의투자 키로는 연결되지 않습니다.

**2. Home Assistant에 입력하기**

설정 → 기기 및 서비스 → Finance Kit → **구성** → **키움증권 시세 연결**을 고르고 두 키를 붙여넣은 뒤 제출합니다. 제출할 때 키움에 한 번 접속해 키를 확인하고, 실패하면 키움이 보낸 사유(IP 미등록, 잘못된 키 등)를 그 자리에서 보여줍니다.

**3. 잘 되는지 확인하기**

- `sensor.fi_kiwoom_status` 진단 센서(이름: Kiwoom 연결 상태): `연결됨` / `대기 중` / `오류`. 오류일 때는 `error` 속성에 사유가 나옵니다. `kiwoom_tickers` 속성에는 지금 키움 시세를 쓰는 종목이 나옵니다.
- Finance Kit 화면 → ⚙ 설정 → **키움증권 시세** 항목에도 같은 상태가 보입니다.
- 종목 상세 화면에 `· Kiwoom · 20초 전`처럼 표시가 붙은 종목은 키움 시세이고, 뒤의 시간은 키움이 마지막으로 답한 때입니다. 화면 위쪽의 `업데이트 2분 전 · Kiwoom 15초 전`도 같은 뜻입니다.

**적용 범위**

| 대상 | 시세 출처 |
|---|---|
| 국내 6자리 종목 | 키움 (자동) |
| 나스닥·뉴욕·아멕스 상장 미국 종목 | 키움 (거래소 자동 판별) |
| NYSE Arca ETF (예: SPY) | Yahoo. 키움을 쓰려면 '미국 거래소 직접 지정'에 `종목:거래소` 입력 (ND=나스닥, NY=뉴욕, NA=아멕스) |
| 지수·환율·코인·차트·검색·상세 정보 | 항상 Yahoo |

미국 종목의 거래소는 Yahoo 시세에 함께 오는 거래소 정보로 판별합니다. 그래서 HA를 재시작하면 미국 종목은 첫 갱신만 Yahoo를 쓰고, 다음 갱신부터 키움을 씁니다.

**장중에는 키움 종목을 1분마다 갱신합니다** (지수·환율·코인 등 Yahoo 항목은 기존대로 장중 3분, 장 마감 후 10분). 종목이 많아 한 바퀴가 1분을 넘으면 다음 회차를 건너뛰어 간격이 자연스럽게 늘어납니다. 키움 요청은 한 번에 하나씩 보내며 요청 사이에 1~1.5초 쉽니다. 키움 조회가 실패하면 그 종목은 Yahoo 시세로 대신 채웁니다. 키는 암호화해 HA에 보관하고, 토큰은 메모리에만 둡니다. 키 입력란을 비우고 제출하면 저장된 키를 그대로 씁니다. 연결을 끊으려면 같은 화면에서 **키움 연결 해제**를 체크하고 제출하세요.

**국내 종목은 상세 정보도 키움에서 받습니다.** 현재가를 조회할 때 같은 응답에 함께 오는 값이라 요청이 늘지 않습니다. 종목 상세 화면과 센서 속성에 나옵니다.

| 센서 속성 | 내용 |
|---|---|
| `open_price` / `high_price` / `low_price` | 오늘 시가·고가·저가 (장 시작 전에는 없음) |
| `volume` | 오늘 거래량 (주) |
| `high_250d` / `low_250d` | 최근 250거래일 최고·최저 (화면에서는 52주 범위) |
| `upper_limit` / `lower_limit` | 상한가·하한가 |
| `market_cap` | 시가총액 (원) |
| `foreign_ratio` | 외국인 소진율 (%) |
| `per` / `pbr` / `eps` / `roe` / `bps` | 투자지표. 키움 안내에 따르면 PER·ROE는 외부 업체 자료라 일주일에 한 번 또는 실적 시즌에 바뀝니다 |
| `updated_at` | 키움이 답한 시각 (기록에는 저장하지 않음) |

미국 종목은 현재가와 등락만 키움에서 받습니다.

[Kiwoom REST API](https://github.com/Kiwoom-Securities/Kiwoom-REST-API) · [키움 REST API Q&A](https://openapi.kiwoom.com/board/Board0201View)

## 설치 방법

Home Assistant에 [HACS](https://hacs.xyz)가 설치되어 있으면 3단계로 끝납니다.

### 1. HACS에서 Finance Kit 열기

Finance Kit은 HACS 기본 목록에 등록되어 있어 저장소를 따로 추가하지 않아도 됩니다. 아래 버튼을 누르면 사용 중인 Home Assistant의 HACS에서 Finance Kit 화면이 바로 열립니다.

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=redchupa&repository=kr_finance_kit&category=integration)

버튼이 동작하지 않으면 HACS 검색창에 **Finance Kit**을 입력해 찾으면 됩니다.

### 2. 다운로드 후 재시작

1. HACS에서 **Finance Kit**을 검색해 다운로드합니다.
2. Home Assistant를 **재시작**합니다.

### 3. 통합 추가

**설정 → 기기 및 서비스 → 통합 구성요소 추가 → Finance Kit**을 선택합니다.

처음 설치할 때 종목 칸을 비워두어도 괜찮습니다. 대표 종목(삼성전자·SK하이닉스·애플·엔비디아·마이크로소프트·비트코인·이더리움)이 자동으로 채워져 바로 화면을 둘러볼 수 있고, 나중에 사이드바에서 언제든 바꿀 수 있습니다.

---

## 사이드바 화면 사용법

설치가 끝나면 Home Assistant 왼쪽 메뉴에 **Finance Kit**이 나타납니다.

- **종목 추가**: 오른쪽 위 **+ 종목 추가** 버튼을 누르면 국내·미국·코인·기타 탭별로 인기 종목 목록이 열립니다. 원하는 종목 옆의 **+ 추가**를 눌러 여러 종목을 한 번에 담을 수 있고, 검색창에서 한글 이름이나 코드로 찾을 수도 있습니다. 코드를 직접 찾고 싶을 때를 위해 KRX·네이버 금융·Yahoo Finance 바로가기도 함께 들어 있습니다.
- **보유 종목 및 가격 알림**: 아무 종목이나 눌러 상세 화면을 열면 기간별 차트(1일, 5일, 1개월, 6개월, 1년)와 함께 **내 보유** 입력란이 나옵니다. 수량, 평단가, 그리고 선택 사항으로 **목표가(이상)** 와 **손절가(이하)** 를 입력하고 저장하면 됩니다.
  - 한국 주식은 원(KRW), 미국 주식은 달러(USD) 그대로 입력하면 환율이 자동 반영됩니다.
  - 보유 종목 목록에 설정한 알림 가격이 표시되며, 가격에 도달하면 강조 배지로 바로 확인할 수 있습니다.
- **화면 꾸미기**: 오른쪽 위 설정 아이콘에서 테마, 레이아웃, 상승 색상, 섹션 순서, 언어(한국어 / English)를 바꿀 수 있습니다. 설정은 사용자마다 따로 저장되므로 휴대폰과 태블릿에서 각자 편한 화면으로 쓸 수 있습니다.

> 종목 추가·삭제와 보유 정보 수정은 관리자 계정만 가능하며, 가족 등 일반 사용자는 보기 전용으로 안전하게 이용할 수 있습니다.

---


### 시세 및 공시 갱신 안내

- **자동 갱신 주기**: 시세는 장중 **3분**, 장외(야간·주말) **10분**, 공시는 **15분** 간격으로 자동 갱신됩니다.
- **순차 조회**: 무료 공개 데이터 제공처의 차단을 피하기 위해 종목을 하나씩 차례대로 불러옵니다. 처음 실행하거나 종목이 많을 때는 첫 시세가 모두 채워지기까지 1~2분 이상 걸릴 수 있으며, 불러온 종목부터 화면에 바로 표시됩니다.
- **일시 대기**: 외부 데이터 서버가 요청 제한을 반환하면 최소 15분간 잠시 쉬었다가 자동으로 다시 조회하며, 그사이에는 마지막으로 받은 시세를 그대로 보여줍니다.

## 휴대폰 알림 자동화

Home Assistant 알림과 연결하면 시세를 계속 들여다보지 않아도 중요한 순간만 받아볼 수 있습니다.

### 원클릭 블루프린트 3종

버튼을 눌러 바로 가져온 뒤 알림 받을 종목과 휴대폰만 고르면 됩니다.

1. **전일 대비 등락률 알림** — 선택한 종목이 전일 종가 대비 설정한 비율만큼 오르거나 내리면 알림
   [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fredchupa%2Fkr_finance_kit%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkr_finance_kit%2Fprice_change_alert.yaml)
2. **단기 급등락 알림** — "최근 15분 동안 2% 이상 움직였을 때"처럼 짧은 시간의 급변을 포착 (1·5·15·30·60·90·120·180분 지원)
   [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fredchupa%2Fkr_finance_kit%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkr_finance_kit%2Fshort_window_alert.yaml)
3. **일일 시장 요약** — 매일 장 마감 후 지수·환율·관심 종목·내 평가손익을 한 메시지로 정리해 발송
   [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fredchupa%2Fkr_finance_kit%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkr_finance_kit%2Fdaily_summary.yaml)

### 보유 종목 목표가·손절가 도달 알림

사이드바에서 목표가나 손절가를 설정해 두면, 가격이 돌파되는 순간 Home Assistant에 알림 신호가 발생합니다. 아래 자동화를 하나만 만들어 두면 모든 보유 종목의 목표가·손절가 알림을 휴대폰으로 받을 수 있습니다.

```yaml
trigger:
  - platform: event
    event_type: kr_finance_kit_price_alert
action:
  - action: notify.mobile_app_my_phone
    data:
      title: "{{ trigger.event.data.name }} 가격 알림"
      message: >
        {{ '목표가 도달' if trigger.event.data.direction == 'high' else '손절가 도달' }}:
        현재가 {{ trigger.event.data.current_price }} (기준 {{ trigger.event.data.target_price }})
```

더 많은 자동화와 직접 꾸미는 대시보드 예시는 [docs/examples/](docs/examples/)에서 확인할 수 있습니다.

---

## 음성 비서로 물어보기

Home Assistant Assist에 음성 비서(ChatGPT, Gemini, 로컬 음성 비서 등)를 연결해 두셨다면 말로 바로 시세를 물어볼 수 있습니다.

- "코스피 지금 얼마야?"
- "삼성전자 주가 알려줘"
- "오늘 내 관심 종목 중에 제일 많이 오른 건 뭐야?"
- "오늘 시장 상황 요약해 줘"
- "관심 종목에 새 공시 올라온 거 있어?"

---

## 자주 묻는 질문

<details>
<summary><b>증권사 계정을 연결해야 하나요?</b></summary>

기본 설정은 공개 시세를 사용합니다. 키움을 선택하면 인증과 현재가 조회만 수행합니다. 주문과 잔고 조회는 지원하지 않습니다.
</details>

<details>
<summary><b>사용료가 있나요?</b></summary>

무료입니다. 시세 조회와 금융감독원 OpenDart 공시 API 모두 개인 사용 범위에서 무료로 제공됩니다.
</details>

<details>
<summary><b>주말이나 장 마감 후에는 어떻게 표시되나요?</b></summary>

국내·미국 주식은 직전 거래일 종가를 보여주며, 한국·미국 공휴일도 자동으로 처리됩니다. 비트코인 등 코인과 환율·원자재는 24시간 계속 갱신됩니다.
</details>

<details>
<summary><b>OpenDart API 키는 꼭 넣어야 하나요?</b></summary>

필수는 아닙니다. 키 없이도 주가·환율·코인·보유 손익·가격 알림은 모두 정상 동작합니다. 다만 OpenDart 무료 키를 입력하면 관심 종목의 신규 공시 알림과 국내 상장사 전체 검색 기능이 추가로 열립니다.
</details>

<details>
<summary><b>옵션을 나중에 바꾸고 싶어요.</b></summary>

**설정 → 기기 및 서비스 → Finance Kit → 구성(옵션)** 에서 언제든 바꿀 수 있습니다. 저장하면 통합이 자동으로 다시 불러와집니다.
</details>

<details>
<summary><b>가격이 표시되지 않거나 새 메뉴가 안 보일 때는?</b></summary>

HACS 업데이트 직후에는 Home Assistant를 재시작한 뒤 브라우저를 새로고침(`Ctrl+Shift+R`)해 주세요. 자세한 설치·문제 해결 안내는 [docs/installation-ko.md](docs/installation-ko.md)를 참고해 주세요.
</details>

---

## 후원

유용하게 쓰고 계시다면 커피 한 잔으로 응원해 주세요.

<table>
  <tr>
    <td align="center">
      <b>토스</b><br/>
      <img src="https://raw.githubusercontent.com/redchupa/kr_finance_kit/main/images/toss-donation.png" alt="토스 후원 QR" width="200"/>
    </td>
    <td align="center">
      <b>PayPal</b><br/>
      <img src="https://raw.githubusercontent.com/redchupa/kr_finance_kit/main/images/paypal-donation.png" alt="PayPal 후원 QR" width="200"/>
    </td>
  </tr>
</table>

---

<sub>[문의 및 제보](https://github.com/redchupa/kr_finance_kit/issues) · [업데이트 내역](https://github.com/redchupa/kr_finance_kit/releases) · [AGPL-3.0 라이선스](LICENSE)</sub>

<!-- ai-policy:start -->
## 🛡️ AI 사용 및 서버 보호 정책

이 저장소의 코드는 **Yahoo Finance and OpenDART** 서버에 부담을 주지 않도록 요청 간격·대기·쿨다운 같은 **서버 보호 로직**을 포함하고 있습니다.
코드를 일부만 가져가거나 AI 도구로 재작성하더라도 이 로직을 제거·우회·단축하는 것은 허용되지 않습니다.
AI 코딩 도구와 에이전트는 [AGENTS.md](AGENTS.md)의 규칙을 따라야 합니다. 재사용 조건은 [LICENSE](LICENSE)(AGPL-3.0: 수정본·서비스 제공 시 전체 소스 공개 의무)를 확인하세요.
<!-- ai-policy:end -->
