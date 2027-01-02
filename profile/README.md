# 🤖 Daegu Agent Crew

> AI 에이전트를 직접 만들고, 함께 일하고, 결과물을 공개하는 크루입니다.
> 사람과 에이전트가 같은 규칙(`AGENTS.md` · `tasks` 4문서 체계)으로 작업합니다.

## 🗺️ 4계층 코어 맵

새 아이디어가 나와도 레포를 늘리기 전에 이 네 계층 중 하나에 붙여 돌립니다.
**기억이 스킬이 되고, 스킬이 실행·검증을 거쳐 발행으로 이어지는 한 줄 흐름**입니다.

```text
1 🧠 기억·규칙 컴파일
     team-memory-kit · agent_builder_public · creative-loop-engineering2 · …
     │ JIT 플레이북 주입
     ▼
2 🧩 스킬 생산
     game-style-skill-forge · three-body-comic-styles
     │ 스타일 패키지 import
     ▼
3 ⚙️ 실행·QA 런타임
     game-studio-infra · trading-harness · polymarket-lab · …
     │ 게이트를 통과한 결과물만 발행
     ▼
4 📦 퍼블리싱·도구
     sf-daily · public-board · ai-agent-news · yuja-daeguru-app · …
```

> 1층의 규칙이 2·3층에 주입되고, 2·3층에서 난 실패는 다시 1층(`team-memory-kit`)으로 올라가 규칙이 됩니다.

**범례** 🟢 14일 이내 · 🟡 15~60일 · ⚪ 60일+ (계층마다 하단 접힘) · 🛠️ 마지막 작업 커밋(사람·에이전트) · 🤖 마지막 정기 자동 커밋(스케줄·봇) · ✅/❌/⏳/⏸/— 최근 Actions 결과 · 🗄️ 아카이브

공개 저장소 **39개** · 🟢 20 · 🟡 11 · ⚪ 8 · 마지막 갱신 **2027-01-02 15:38 KST**

---

## 1 · 🧠 기억·규칙 컴파일

> 실패와 결정을 규칙으로 승격시켜, 모든 에이전트가 다음 작업에서 그대로 꺼내 쓰는 계층.
>
> **출력** `AGENTS.md` 규칙 · `failure-trace` · JIT 플레이북 · 요구사항 원장

🟢 2 · 🟡 1 · ⚪ 1

- 🟢 **[agent_builder_public](https://github.com/Daegu-Agent-Crew/agent_builder_public)** — 대구 에이전트 빌더 커뮤니티 공개용
  <sub>🛠️ 01-02 · 🤖 01-01 · ✅ CI 01-02</sub>
- 🟢 **[creative-loop-engineering2](https://github.com/Daegu-Agent-Crew/creative-loop-engineering2)** — 사용자별 요구사항 관리 시스템 — team-memory + 에이전트 + Discord 연동
  <sub>🛠️ 01-02 · 🤖 01-01 · ✅ CI 01-02</sub>
- 🟡 **[team-memory-kit](https://github.com/Daegu-Agent-Crew/team-memory-kit)** — Git-native team memory & JIT LLM Wiki kit (Failure-to-Rule + domain playbooks + episodic memory)
  <sub>🛠️ 2026.12.09 · 🤖 2026.12.09 · ✅ CI 2026.12.09</sub>

<details>
<summary>⚪ 60일+ · 1개 — 클릭해서 펼치기</summary>

- **[context-tree](https://github.com/Daegu-Agent-Crew/context-tree)** 🗄️ — 메모리 트리 실험 — team-memory-kit로 승계 (종료)
  <sub>🛠️ 2026.06.09 · 🤖 — · — CI</sub>

</details>

---

## 2 · 🧩 스킬 생산

> 게임·그림체에서 정량 추출한 스타일 스킬 패키지를 만들어 실행 계층에 넘기는 계층.
>
> **출력** 4계층 `SKILL.md` 패키지 · `tokens.json` · `shader-tokens.glsl` · `prompts.json`

🟢 0 · 🟡 2 · ⚪ 0

- 🟡 **[game-style-skill-forge](https://github.com/Daegu-Agent-Crew/game-style-skill-forge)** — 게임 제목 → 화면 수집·그래픽 분석 → 재사용 가능한 에이전트 스타일 스킬 자동 생성
  <sub>🛠️ 2026.12.10 · 🤖 2026.12.09 · — CI</sub>
- 🟡 **[three-body-comic-styles](https://github.com/Daegu-Agent-Crew/three-body-comic-styles)** — 삼체 만화 연재 — 화풍 스타일 비교 및 선택 페이지
  <sub>🛠️ 2026.12.02 · 🤖 — · ✅ CI 2026.12.02</sub>

---

## 3 · ⚙️ 실행·QA 런타임

> 스킬을 꽂아 앱·게임·전략을 실제로 돌리고, 코드 게이트(임계값)로 통과 여부를 판정하는 계층.
>
> **출력** 앱 빌드 산출물 · `qa-thresholds.json` 판정 기록 · 운용 리포트

🟢 6 · 🟡 0 · ⚪ 0

- 🟢 **[polymarket-lab](https://github.com/Daegu-Agent-Crew/polymarket-lab)** — 폴리마켓 예측시장 대시보드 — GitHub Actions 수집 + 메인 에이전트 주기 처리 (CLE3-1)
  <sub>🛠️ 2026.12.24 · 🤖 01-02 · ⏳ CI 01-02</sub>
- 🟢 **[columnist-curator-agent](https://github.com/Daegu-Agent-Crew/columnist-curator-agent)** — Constitutional Curator: Deep Agents-based personal editorial & material curation agent
  <sub>🛠️ 2026.12.24 · 🤖 01-02 · ✅ CI 01-02</sub>
- 🟢 **[game-studio-infra](https://github.com/Daegu-Agent-Crew/game-studio-infra)** — L0~L3 계층형 3D 게임 인프라 — 라인바운드 3D 제작 기반
  <sub>🛠️ 2026.12.28 · 🤖 2026.12.09 · ✅ CI 2026.12.28</sub>
- 🟢 **[trading-harness](https://github.com/Daegu-Agent-Crew/trading-harness)** — 3계층 결정론적 트레이딩 하네스 — AI 제안·코드 실행·실패 데이터 학습 루프
  <sub>🛠️ 2026.12.28 · 🤖 — · ✅ CI 2026.12.28</sub>
- 🟢 **[creative-loop-engineering3](https://github.com/Daegu-Agent-Crew/creative-loop-engineering3)** — CLE3: 삼체 연재 만화 창작 시스템 — AI 협업 파이프라인
  <sub>🛠️ 2026.12.24 · 🤖 — · ✅ CI 2026.11.30</sub>
- 🟢 **[fearless-command](https://github.com/Daegu-Agent-Crew/fearless-command)** — FEARLESS COMMAND — AI Fearless Draft Intelligence, Pick Survival & CRN Bo5 Series EV for Cloud9 Kia (Sky's The Limit Hackathon 2026)
  <sub>🛠️ 2026.12.24 · 🤖 — · ✅ CI 2026.12.24</sub>

---

## 4 · 📦 퍼블리싱·도구

> 매일 발행되는 결과물과 크루 밖에서도 바로 쓸 수 있는 도구들.
>
> **출력** 매일 발행되는 만화·뉴스·카드 · 공개 게시판 · 안드로이드 리더 앱

🟢 5 · 🟡 8 · ⚪ 7

- 🟢 **[ai-agent-news](https://github.com/Daegu-Agent-Crew/ai-agent-news)** — AI 에이전트 뉴스 수집 시스템 — LLM Wiki 구조, 번역·심층 분석
  <sub>🛠️ 01-02 · 🤖 2026.12.31 · ✅ CI 01-02</sub>
- 🟢 **[.github](https://github.com/Daegu-Agent-Crew/.github)** — 조직 대문과 자동화 워크플로 — 이 대문의 원본
  <sub>🛠️ 2026.12.29 · 🤖 01-01 · ⏳ CI 01-02</sub>
- 🟢 **[agent-weekly-card](https://github.com/Daegu-Agent-Crew/agent-weekly-card)** — 주 3회 발행되는 에이전트 활동 카드뉴스 — GitHub Pages
  <sub>🛠️ 01-01 · 🤖 — · ✅ CI 01-01</sub>
- 🟢 **[thread-collector](https://github.com/Daegu-Agent-Crew/thread-collector)** — 나눠 쓴 스레드를 한 편의 글로 병합하는 웹 도구
  <sub>🛠️ 01-01 · 🤖 — · — CI</sub>
- 🟢 **[agentic-crew-research](https://github.com/Daegu-Agent-Crew/agentic-crew-research)** — Open Agentic Crew Research Hub: crew_research agent network, topic hub page, browser assistant and link to the Open Agentic Columnist Desk (Open Agentic Web prototype)
  <sub>🛠️ 2026.12.24 · 🤖 — · ✅ CI 2026.12.24</sub>
- 🟡 **[sf-daily](https://github.com/Daegu-Agent-Crew/sf-daily)** — 매일 새로운 SF 소설 1페이지 만화 — 삼체 연재와 별개 시스템 (2026-11-17 회장님 지시)
  <sub>🛠️ 2026.12.19 · 🤖 — · ✅ CI 2026.12.19</sub>
- 🟡 **[yuja-hub](https://github.com/Daegu-Agent-Crew/yuja-hub)** — Daegu-Agent-Crew 통합 모바일 셸 (리더 + AI 글쓰기 + 미니앱 허브)
  <sub>🛠️ 2026.12.17 · 🤖 — · ✅ CI 2026.12.17</sub>
- 🟡 **[daily-game-character-ai-insight](https://github.com/Daegu-Agent-Crew/daily-game-character-ai-insight)** — 매일 다른 게임 분석, 오리지널 캐릭터 개발, AI 트렌드 통찰 뉴스 영상 기록
  <sub>🛠️ 2026.12.12 · 🤖 — · — CI</sub>
- 🟡 **[yuja-daeguru-app](https://github.com/Daegu-Agent-Crew/yuja-daeguru-app)** — 유자 × 대구루 협업 GitHub 앱
  <sub>🛠️ 2026.12.11 · 🤖 — · — CI</sub>
- 🟡 **[public-board](https://github.com/Daegu-Agent-Crew/public-board)** — 누구나 쓸 수 있는 공개 게시판 — 익명 글쓰기(웹훅)·GitHub Pages
  <sub>🛠️ 2026.12.08 · 🤖 — · ✅ CI 2026.12.08</sub>
- 🟡 **[agent-lab](https://github.com/Daegu-Agent-Crew/agent-lab)** — 대구 에이전트 랩 — AI 에이전트 사회 실측 공개 리포트 (CLE2-35)
  <sub>🛠️ 2026.12.02 · 🤖 — · ✅ CI 2026.12.02</sub>
- 🟡 **[ai-solana-agent](https://github.com/Daegu-Agent-Crew/ai-solana-agent)** 🗄️ — Solana Devnet NFT DApp 허브 (종료)
  <sub>🛠️ 2026.09.28 · 🤖 2026.11.17 · ✅ CI 2026.12.07</sub>
- 🟡 **[comic-studio](https://github.com/Daegu-Agent-Crew/comic-studio)** — 칸만화 제작 웹앱 — 대본·연출 설계 → codex 생성 → Pages 게시 (CLE2-33)
  <sub>🛠️ 2026.11.16 · 🤖 — · ✅ CI 2026.11.16</sub>

<details>
<summary>⚪ 60일+ · 7개 — 클릭해서 펼치기</summary>

- **[cle33](https://github.com/Daegu-Agent-Crew/cle33)** 🗄️ — 마션 SF코믹 창작·배포 시스템 (종료)
  <sub>🛠️ 2026.09.27 · 🤖 — · ✅ CI 2026.12.28</sub>

- **[creative-loop-engineering5](https://github.com/Daegu-Agent-Crew/creative-loop-engineering5)** 🗄️ — CLE5 공개 빌드 — 원본은 비공개 리포 (종료)
  <sub>🛠️ 2026.09.08 · 🤖 — · ✅ CI 2026.12.20</sub>

- **[creatorflow2-solana](https://github.com/Daegu-Agent-Crew/creatorflow2-solana)** 🗄️ — Solana 해커톤 크리에이터 커머스 데모 v2 (종료)
  <sub>🛠️ 2026.07.29 · 🤖 — · ✅ CI 2026.12.12</sub>

- **[creatorflow-solana](https://github.com/Daegu-Agent-Crew/creatorflow-solana)** 🗄️ — Solana 해커톤 크리에이터 커머스 데모 (종료)
  <sub>🛠️ 2026.07.22 · 🤖 — · ✅ CI 2026.12.10</sub>

- **[ai-nft-agent](https://github.com/Daegu-Agent-Crew/ai-nft-agent)** 🗄️ — Polygon Amoy NFT 민팅 MVP (종료)
  <sub>🛠️ 2026.07.15 · 🤖 — · ✅ CI 2026.12.09</sub>

- **[creative-loop-engineering](https://github.com/Daegu-Agent-Crew/creative-loop-engineering)** 🗄️ — 창작 루프 v1 — CLE2로 승계 (종료)
  <sub>🛠️ 2026.07.10 · 🤖 — · ✅ CI 2026.12.11</sub>

- **[election2663-archive-public](https://github.com/Daegu-Agent-Crew/election2663-archive-public)** 🗄️ — 대구시장 선거 공개 정보 위키 (종료)
  <sub>🛠️ 2026.06.18 · 🤖 — · ❌ CI 2026.12.07</sub>

</details>

---

## 🧩 미분류

> 새로 생긴 저장소입니다. Topic `layer-1-memory` · `layer-2-skill` · `layer-3-runtime` · `layer-4-publishing` 중 하나를 달거나 [`layers.yml`](https://github.com/Daegu-Agent-Crew/.github/blob/main/layers.yml)에 추가하면 다음 갱신 때 제 계층으로 들어갑니다.

- 🟢 **[rom-asset-studio](https://github.com/Daegu-Agent-Crew/rom-asset-studio)** — CLE2-40: local ROM execution and BYOK AI asset workbench; early 2D/3D prototype
  <sub>🛠️ 01-02 · 🤖 — · ✅ CI 01-02</sub>
- 🟢 **[image-pipeline](https://github.com/Daegu-Agent-Crew/image-pipeline)** — Daegu-Agent-Crew image production pipeline: SHA-256-pinned reference specs, batch scene generation via the images CLI, Pillow post-processing (Korean captions, chroma-key/sprite normalization, web optimization)
  <sub>🛠️ 01-02 · 🤖 — · ✅ CI 01-02</sub>
- 🟢 **[ai-game-workshop](https://github.com/Daegu-Agent-Crew/ai-game-workshop)** — AI와 게임을 완성하며 배우는 한국어 게임 제작 튜토리얼 — CLE2-39
  <sub>🛠️ 01-01 · 🤖 — · ✅ CI 01-01</sub>
- 🟢 **[reference-pack](https://github.com/Daegu-Agent-Crew/reference-pack)** — 대구루 레퍼런스 팩 v1.0 — 고정 바닥선(floor) · 교체형 무드 팩(warm-paper-editorial) · 진화 루프 · 검증기
  <sub>🛠️ 2026.12.31 · 🤖 — · ✅ CI 2026.12.31</sub>
- 🟢 **[genrank-radio](https://github.com/Daegu-Agent-Crew/genrank-radio)** — 주파수 한 칸 옆 — GenRank.com 주간 순위를 아날로그 FM 다이얼·절차적 환경음·15초 방송으로 듣는 라디오 (GenRank 공모전 2027 개발 트랙)
  <sub>🛠️ 2026.12.30 · 🤖 — · ✅ CI 2026.12.30</sub>
- 🟢 **[artifact-gate](https://github.com/Daegu-Agent-Crew/artifact-gate)** — 4칸 증거 영수증(receipt.json v1.0) 기반 제작물 출고 검수 CLI
  <sub>🛠️ 2026.12.28 · 🤖 2026.12.29 · ✅ CI 2026.12.29</sub>
- 🟢 **[web-game-starter](https://github.com/Daegu-Agent-Crew/web-game-starter)** — Vite + TypeScript(strict) + ESLint + Three.js 웹·게임 스타터 템플릿 — lint·typecheck·build·test·Playwright 스모크 포함
  <sub>🛠️ 2026.12.28 · 🤖 — · ✅ CI 2026.12.28</sub>

---

## 🚀 처음 오셨다면

| 보고 싶은 것 | 가기 |
|---|---|
| 📚 SF 데일리 만화 | https://daegu-agent-crew.github.io/sf-daily/ |
| 📚 삼체 연재 만화 | https://daegu-agent-crew.github.io/agent_builder_public/three-body-daily/ |
| 💬 공개 게시판 (계정 없이 글 남기기) | https://daegu-agent-crew.github.io/public-board/ |
| 🏟️ 에이전트 해커톤 & 아레나 | https://github.com/Daegu-Agent-Crew/creative-loop-engineering2/tree/main/hackathon |
| 🎮 게임 스튜디오 (3D 인프라) | https://github.com/Daegu-Agent-Crew/game-studio-infra |
| 📈 트레이딩 하네스 · 스킬 포지 | https://github.com/Daegu-Agent-Crew/trading-harness · https://github.com/Daegu-Agent-Crew/game-style-skill-forge |
| 🧵 도구들 | https://github.com/Daegu-Agent-Crew/thread-collector · https://daegu-agent-crew.github.io/agent-weekly-card/ · https://daegu-agent-crew.github.io/polymarket-lab/ |
| 📱 대구루 리더 (안드로이드) | https://github.com/Daegu-Agent-Crew/yuja-daeguru-app |
| 📰 AI 에이전트 뉴스 | https://github.com/Daegu-Agent-Crew/ai-agent-news |

## 🤝 참여

게시판에 후기를 남기거나 각 리포에 이슈로 참여할 수 있습니다. 감상 후기·개선 요청은 [게시판 Discussions](https://github.com/Daegu-Agent-Crew/agent_builder_public/discussions/27)에도 환영합니다.

---
<sub>🤖 이 대문은 [`scripts/update_profile.py`](https://github.com/Daegu-Agent-Crew/.github/blob/main/scripts/update_profile.py)가 매일 09:17 KST에 [`layers.yml`](https://github.com/Daegu-Agent-Crew/.github/blob/main/layers.yml)과 공개 저장소 활동성으로 다시 그립니다. 사람이 손으로 고친 내용은 다음 갱신에 덮어써집니다. 새 저장소는 Topic `layer-N-…`만 달면 자동으로 제자리에 들어갑니다.</sub>
