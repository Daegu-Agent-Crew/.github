# factory-gate — 보안·권한·시크릿·워크플로 변경 전용 게이트

2026-12-29 제8회 대구루 전략 회의 3순위 합의대로, `factory-gate` 와 `artifact-gate` 의 검사 경계를 나눴습니다.
`artifact-gate` v1.1.1 이 이미 담당하는 **파일 존재·URL·신선도·전달 증거**는 `factory-gate` 에서 다시 검사하지 않고,
`factory-gate` 는 `artifact-gate` 가 덮지 않는 **보안·권한·시크릿·워크플로 변경**만 봅니다.
그 안에서 **경고(warn, 종료 코드 0)** 와 **차단(block, 종료 코드 1)** 을 분리했습니다.

| 파일 | 역할 |
|---|---|
| `factory/factory-gate.yml` | 정책 — 규칙 id 를 `block`(차단) / `warn`(경고) 중 어디에 두는지, 검사 제외 경로 |
| `factory/factory_gate.py` | 검사기 (Python 3 표준 라이브러리만 사용, `scripts/update_profile.py` 의 최소 YAML 파서 재사용) |
| `factory/rules.json` | 필수 규칙 원장 (지금은 비어 있음 — 규칙이 등록되면 `rule-coverage` 가 비교) |
| `factory/tests/test_factory_gate.py` | 단위 테스트 (네트워크 없음) |
| `factory/workflows/factory-gate-reusable.yml` | 재사용 워크플로 초안 — `.github/workflows/factory-gate.yml` 로 옮겨 푸시 필요 |
| `factory/workflows/factory-gate-caller.example.yml` | 앱 저장소 호출 예시 |
| `docs/factory-gate.md` | 이 문서 |

## 경계 분리 — 누가 무엇을 보나

| 영역 | 담당 | 검사 내용 | 심각도 |
|---|---|---|---|
| `files` · `url` · `freshness` · `delivery` | **artifact-gate v1.1.1** | 파일 존재·비어 있지 않음·크기, 실제 HTTP 도달·소프트 404, 최신성, 커밋·PR·워크플로 실행 전달 증거 | artifact-gate 규칙대로 (FAIL → 1) |
| 시크릿 (`secret-pattern`) | **factory-gate** | 추가·변경 파일의 자격 증명 평문 (GitHub PAT, `sk-`, AWS 키, Google API 키, Discord 웹훅, 개인키, `API_KEY=…` 할당) | **block** |
| 권한 (`workflow-write-permission`) | **factory-gate** | PR 트리거 워크플로의 `contents: write` 류 쓰기 권한, `permissions: write-all` | **block** |
| 워크플로 변경 (`workflow-*`) | **factory-gate** | `pull_request_target` 특권 트리거, 커밋 SHA 로 고정되지 않은 액션, `curl … \\| bash`, `run:` 안의 `${{ github.event.* }}` 스크립트 주입 | **block** |
| 일반 규칙 | **factory-gate** | `.factory.yml` 없음/해석 실패, `rules.json` 필수 규칙 누락, 병합 충돌 마커, `AGENTS.md` 없음 | **warn** |

- 신선도(template 30일 등 포함)와 파일 존재·URL·전달 증거는 `factory-gate` 정책에 아예 없습니다(중복 검사 제외).
- `docs/*`, `**/tests/*`, `**/*.md`, 잠금 파일은 시크릿 패턴 오탐을 줄이려 시크릿 검사에서 뺍니다(`ignore_paths.secret-scan`).
- 재사용 워크플로 호출(`…/.github/workflows/…@v1`)은 액션 SHA 고정 규칙에서 제외합니다(공장 코어는 `@v1` 태그로 부르는 설계).

## 종료 코드

| 코드 | 뜻 |
|---|---|
| `0` | 통과 — `warn` 만 있으면 통과. 로그의 `[WARN]` 줄을 주간 요약이 모은다 |
| `1` | 차단 — `block` 이 하나 이상 (CI 빨간불) |
| `2` | 입력 오류 — 정책·규칙 파일·인자 문제 |

## 사용법

```bash
# 저장소 전체 검사
python3 factory/factory_gate.py --target ../some-repo

# 기준 ref 대비 변경 파일만 검사 (PR·push CI)
python3 factory/factory_gate.py --target target --base <base-sha>

# 기계가 읽는 JSON
python3 factory/factory_gate.py --target ../some-repo --format json
```

- 정책 기본값 `factory/factory-gate.yml`, 규칙 원장 기본값 `factory/rules.json` (둘 다 `--policy`·`--rules` 로 바꿀 수 있음).
- 시크릿 값은 로그에 절대 찍지 않고 패턴 종류만 보여 줍니다.
- `--base` 를 주면 `git diff --name-only --diff-filter=ACMR <base>` 로 변경 파일만 봅니다. 기준 커밋에 이미 있던 값은 이번 변경이 아니므로 걸리지 않습니다.

## CI 연결 (아직 안 됨 — workflow 스코프 필요)

Pickle App 토큰은 `.github/workflows/` 쓰기가 403이라(2026-12-24 AI 공장 설계서 §3.2 주의, 2026-12-29 푸시 거부로 재확인),
재사용 워크플로 본문은 `factory/workflows/factory-gate-reusable.yml` 초안으로 두었습니다.
workflow 스코프가 있는 토큰(대구루 또는 `GITHUB_PAT`)으로 아래처럼 옮겨 푸시한 뒤, 최근 30일 활성 저장소 1~2곳에
`factory/workflows/factory-gate-caller.example.yml` 을 넣어 단계 적용합니다.

```bash
cp factory/workflows/factory-gate-reusable.yml .github/workflows/factory-gate.yml
git add .github/workflows/factory-gate.yml && git commit -m "ci(factory-gate): 재사용 워크플로" && git push
```

## 테스트

```bash
python3 -m unittest discover -s factory/tests -v   # 21건
python3 -m unittest discover -s scripts/tests      # 기존 64건 (회귀 없음)
```
