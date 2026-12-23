# 공식 규정 원문 감사 리포트 (Google Quantum AI VQCC & BNB Chain Privacy)

> 작성일: 2026-12-23 (KST)
> 원칙: **1차 공식 페이지에서 직접 원문 확인한 사실만 기재.** 미열람·로그인 필요·페이지 미명시 항목은 추정하지 않고 **`미확인`**으로 표기.

---

## 1. Google Quantum AI — Verifiable Quantum Circuit Compilation (`$150,000`)

- **공식 URL:** https://www.kaggle.com/competitions/google-verifiable-quantum-circuit-compilation
  *(참고: 구 슬러그 `/competitions/verifiable-quantum-circuit-compilation`은 `HTTP 404`)*
- **스폰서:** Google LLC (`1600 Amphitheatre Parkway, Mountain View, CA 94043`)
- **열람 상태:** `/rules` 전문(35,621자) 원문 확인 완료. 서버 재시작 후 웹뷰 단절로 `/overview`, `/overview/evaluation`, `/overview/prizes`, `/overview/timeline`, `/data`, `/leaderboard`는 **미열람(`미확인`)**.

### 1-1. `/rules` 원문 확인 항목
| 항목 | 원문 확인 내용 |
| --- | --- |
| **참가 자격 (대한민국)** | 미국 및 전 세계 거주자 참가 가능. 제외 지역: `"Crimea, so-called Donetsk People's Republic (DNR) or Luhansk People's Republic (LNR), Cuba, Iran, North Korea, or are subject to U.S. export controls or sanctions"` → **대한민국 거주자 참가·수상 가능** (현지 법령 준수 단서 포함). |
| **연령·계정** | 만 18세 이상 또는 거주지 성년 연령 이상. Kaggle 가입 필수, **다중 계정 금지**(`multiple accounts` 금지). |
| **팀 / 개인 규정** | **1인(Solo) 참가 가능**, 최대 팀원 **5명**, 팀 병합 허용 (일일 제출 한도×경과 일수 이하). |
| **제출 한도** | 일일 최대 **5회**, 최종 평가용 선택 최대 **2개**. |
| **총 상금 (`$150,000`)** | 본상 `$100,000`: 1등 `$50,000` / 2등 `$25,000` / 3등 `$10,000` / 4~6등 각 `$5,000`. 추가 상금 `$50,000`: Mid-Competition Milestone `$10,000`, Longest Leader `$10,000`, **Single Task Performance Prizes `$30,000`**. 포인트·메달 부여. |
| **상금 지급 절차·세금** | 이메일 통지 후 **1주 내 응답**, **2주 내 서류 제출**(`W-8BEN` 해외 거주자 세금 양식, 자격 확인서, 라이선스 합의서). 서류 수령 후 **약 30일 이내 지급**. 세금은 수상자 본인 부담. |
| **코드 공개·라이선스** | **`WINNER LICENSE TYPE: Apache 2.0`**, **`DATA ACCESS AND USE: Apache 2.0`** (대회 외 제3자 재배포 금지). 저작권 양도 없음(`sole and exclusive owner`). 수상자는 재현 가능한 소스 코드·환경·방법론·레포 링크 제출 필수. 상업적 사용을 제한하지 않는 OSI 라이선스 필수. |
| **외부 데이터·AI 에이전트** | 무료·동일 접근 가능 또는 Reasonableness Standard 충족 시 허용. 자동화 ML/AI 도구(`AMLT`)는 라이선스 준수 하에 허용. **수동 라벨링/인간 예측 금지**. |
| **대회 기간 중 비공개 공유** | 팀 외부로 코드/데이터 비공개 공유 금지 (공식 포럼 전체 공개는 허용). |
| **현재 참가 팀 수** | 검색 카드 표기 **`5,469 Teams`** (상세 순위표는 미확인). |

### 1-2. 미확인 항목 (`미확인` — 추측 금지)
- **정확한 마감 시각(UTC/KST):** `/rules` 본문에 날짜 미기재(`Overview > Timeline` 참조). 검색 요약에는 Entry/Merge `2027-01-13`, Final `2027-01-20 23:59 UTC`(`2027-01-21 08:59 KST`)로 언급되나 **1차 `/overview/timeline` 원문은 `미확인`**.
- **실제 송금 수단(Wire/ACH/PayPal 등):** `/rules` 미기재 → **`미확인`**.
- **Single Task Performance Prizes `$30,000` 세부 배분(`invsqrt`/`dqi`/`dfthcsos` 각 `$10,000` 여부):** `/rules` 미기재(`Overview` 참조) → **`미확인`**.
- **공식 `verifiers/`·`sample_submission/` 파일 목록, 용량, 실행 제한:** Kaggle 규칙 동의(`Accept Rules`) + `/data` 열람 필요 → **`미확인`**.
- **공식 `invsqrt` 기준 비용(Reference Cost) 및 현재 리더보드 상위 10위 점수:** **`미확인`**.
- **최종 평가용 `invsqrt` 공식 검증 스크립트(`verify_submission_invsqrt.py`)의 난수 시드·정확한 허용오차 세부 분기:** Kaggle 데이터 다운로드 전 **`미확인`**. *(본 프로젝트의 벤치마크는 공개된 `kickmix==1.0.0` 공식 라이브러리 + `arXiv`/공개 사양(`x ∈ [1, 3,133,452]`, 22-qubit `x`, `2^-24 / sqrt(x)` turns, `qubits × (Toffoli + T/4)`)으로 재현 가능하게 구현·검증함.)*

---

## 2. 병행 확인 — BNB Chain Privacy Hackathon (1인 2개 프로젝트 복수 제출 여부)

- **공식 URL:** https://www.hackquest.io/hackathons/BNB-Privacy-Hackathon
- **열람 상태:** 비로그인 상태에서 이벤트 페이지 전체 탭(`Overview`, `Prizes & Judging`, `Schedule`, `Resource`, `Privacy Stack`, `Project Gallery` 1페이지) 원문 확인 완료. 로그인 후 `"Start Register"` 내부 제출 폼 및 BNB Chain 공식 블로그 본문은 웹뷰 단절로 **`미확인`**.

### 2-1. 복수 제출 규정 원문 확인 결과
- **명시적 허용/금지 문구:** **페이지 내 미명시 (`NOT SPECIFIED ON PAGE`)**.
  - `"one project"`, `"multiple projects"`, `"more than one"`, `"per team"`, `"per user"`, `"per builder"`, `"multiple tracks"` 관련 문구 **0건**.
  - 단수형 안내 문구만 존재: `"Choose a partner track and read its requirements."` / `"Submit on HackQuest by your track's deadline."` / `"Every HackQuest submission must include all four links below, along with any requirements for the selected track."`
- **플랫폼 일반 FAQ(웹 검색 요약):** HackQuest 일반 안내는 서로 다른 독립 유스케이스와 요건을 충족하면 복수 프로젝트 제출이 통상 허용되나 **개별 호스트 규정 우선**으로 안내.
- **조치 결정:** 대표님 지시대로 **`CloakIntent BNB v2.0`은 제출 보류 유지.** 로그인된 `"Start Register"` 제출 폼 또는 주최측 Discord/Telegram에서 1계정 2개 제출(AnomaPay: `ShieldVault` + NEAR Intents: `CloakIntent`) 가능 여부를 최종 확인하기 전까지 제출하지 않음.

### 2-2. 공식 일정 & 필수 제출물 원문 확인
- **일정 (KST 기준 표시, UTC+9):** 등록·제출 `Dec 15, 2026 21:00 – Jan 16, 2027 08:59 KST` (`Jan 15, 2027 23:59 UTC`), 수상 발표 `Jan 23, 2027 08:59 KST`.
- **필수 4종 링크:** `Project codebase`, `App website`, `X post introducing the product`, `Video pitch`.
- **NEAR Intents (`$10,000`) & AnomaPay (`$10,000`) 심사 기준:** 두 트랙 모두 공식 페이지상 **온체인 TX 해시 제출 필수 문구 미명시 (`NOT SPECIFIED ON PAGE`)**.
  - NEAR Intents: `Originality`, `Real-world applicability`, `Production readiness` (`"Show a working flow and explain what is ready to use today."`).
  - AnomaPay: `AnomaPay integration or use`, `Real user value`, `Ease of use`, `Quality of the result` (`"Technical builds, LLM-assisted projects and non-code entries are welcome."`).
