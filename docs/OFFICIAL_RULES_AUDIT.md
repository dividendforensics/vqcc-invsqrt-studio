# 공식 규정 원문 감사 리포트 (Google Quantum AI VQCC & BNB Chain Privacy)

> 최종 갱신일: 2026-12-23 (KST)
> 원칙: **1차 공식 페이지 및 공식 검증기에서 직접 원문 확인한 사실만 기재.** 미열람·페이지 미명시 항목은 추정하지 않고 **`미확인`**으로 표기.

---

## 1. Google Quantum AI — Verifiable Quantum Circuit Compilation (`$150,000`)

- **공식 URL:** https://www.kaggle.com/competitions/google-verifiable-quantum-circuit-compilation
- **스폰서:** Google LLC (`1600 Amphitheatre Parkway, Mountain View, CA 94043`)
- **열람·동의 상태:** 규칙 동의(`Accept Rules`) 완료 (`HTTP 200`), `/rules`·`/overview`·`/data`·`/leaderboard` 및 공식 `verifiers/`·`sample_submission/` 원문 확인 완료. *(대회 데이터는 `D:\Datasets\kaggle_vqcc\` 로컬 전용 격리 보관, GitHub·Drive·허브 미포함.)*

### 1-1. 1차 원문 확인 항목
| 항목 | 원문 확인 내용 |
| --- | --- |
| **참가 자격 (대한민국)** | 미국 및 전 세계 거주자 참가 가능. 제외 지역(Crimea, DNR, LNR, Cuba, Iran, North Korea, 미국 수출통제/제재 대상) 외 **대한민국 거주자 참가·수상 가능**. |
| **연령·계정** | 만 18세 이상(또는 거주지 성년), Kaggle 다중 계정 금지. |
| **팀 / 개인 규정** | **1인(Solo) 참가 가능**, 최대 팀원 **5명**, 팀 병합 허용. |
| **공식 일정 (UTC / KST)** | Entry/Team Merger: **`2027-01-13 23:59 UTC`** (`2027-01-14 08:59 KST`) · Final & Longest Leader: **`2027-01-20 23:59 UTC`** (`2027-01-21 08:59 KST`). |
| **제출 한도** | 일일 최대 **5회**, 최종 평가용 선택 최대 **2개**. |
| **총 상금 (`$150,000`)** | 본상 `$100,000` (1등 `$50k` / 2등 `$25k` / 3등 `$10k` / 4~6등 `$5k`) + Mid-Competition Milestone `$10,000` + Longest Leader `$10,000` + **Single Task Performance Prizes `$30,000` (`invsqrt` `$10k` / `dqi` `$10k` / `dfthcsos` `$10k`)**. |
| **상금 지급 절차·세금** | 이메일 통지 후 1주 내 응답, 2주 내 서류(`W-8BEN`, 자격 확인서, 라이선스 합의서) 제출, 수령 후 약 30일 이내 지급. 세금 본인 부담. |
| **코드 공개·라이선스** | **`Apache-2.0`** (수상 시 재현 가능한 생성기·환경 공개 필수; 나머지 2개 태스크는 공식 레퍼런스 생성기 사용 허용). 저작권 양도 없음. |
| **허용 명령어·파일 제한** | `ALLOWED_INSTRUCTIONS`: `X, CX, CCX, Z, CZ, CCZ, Z_POW, NEG, SWAP, CSWAP, R, HMR, BIT_INVERT, BIT_STORE0, BIT_STORE1, PUSH_CONDITION, POP_CONDITION, INFO_TAG, DEBUG_PRINT`. `MAX_NPZ_BYTES = 64 MiB` (`allow_pickle=False`), `MAX_QUBIT_OR_BIT_ID = 699,050`. |
| **공식 `invsqrt` 채점기 수식** | `score = Q * (Toffoli + T / 4)`, 여기서 임의 각도 `Z_POW`는 **mixed fallback synthesis (`arXiv:2203.10064`)**: `0.56 * log2(1/eps) + 5.3` T/gate로 계산 (`eps`는 잔여 허용오차를 `n_rot`에 균등 분배). |
| **공식 리더보드 스냅샷** | **`5,470`팀 / `13,275`명 / `99,251` 제출**. 종합 1위 `Z3C1onverG1ence = 37.02816`, 10위 `Unlimited Possibility = 35.45086`, 베이스라인 `1.00000`. |
| **공개 과제별 1위 (Discussion `771465`)** | `invsqrt`: `59,181.65` (`36Q`, **`35.09x`**) · `dqi`: `3.0463e11` (`900Q`, **`80.23x`**) · `dfthcsos`: `244,109,795` (`405Q`, **`13.75x`**). |

### 1-2. 미확인 항목 (`미확인`)
- **실제 송금 수단(Wire/ACH/PayPal 등):** `/rules` 본문 미기재 → **`미확인`**.

---

## 2. 병행 확인 — BNB Chain Privacy Hackathon (`CloakIntent BNB v2.0` 보류 유지)

- **공식 URL:** https://www.hackquest.io/hackathons/BNB-Privacy-Hackathon
- **열람 상태:** 비로그인 상태에서 이벤트 페이지 전체 탭 원문 확인 완료. 로그인 후 `"Start Register"` 내부 제출 폼은 **`미확인`**.
- **복수 제출 규정 원문 확인 결과:** **페이지 내 미명시 (`NOT SPECIFIED ON PAGE`)**.
  - `"one project"`, `"multiple projects"`, `"per team"`, `"per user"`, `"multiple tracks"` 관련 문구 **0건**.
- **조치 결정:** 대표님 지시대로 **`CloakIntent BNB v2.0`은 제출 보류(`HOLD`) 유지.** 로그인된 제출 폼 또는 주최측 채널에서 1계정 2개 제출(AnomaPay `ShieldVault` + NEAR Intents `CloakIntent`) 가능 여부를 확인하기 전까지 제출하지 않음.
- **일정 (KST):** `Dec 15, 2026 21:00 – Jan 16, 2027 08:59 KST` (`Jan 15, 2027 23:59 UTC`), 발표 `Jan 23, 2027 08:59 KST`.
- **필수 4종 링크:** `Project codebase`, `App website`, `X post introducing the product`, `Video pitch`. 온체인 TX 해시 필수 문구는 **두 트랙 모두 미명시**.
