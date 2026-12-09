# 조직 대문 자동 갱신 (`profile/README.md`)

조직 대문은 손으로 고치지 않고 매일 다시 그립니다.
`layers.yml`(계층 분류) + 공개 저장소의 커밋·Actions 기록을 읽어 `profile/README.md`를 새로 씁니다.

| 파일 | 역할 |
|---|---|
| `layers.yml` | 4계층 정의와 저장소 배치, 저장소 Topic ↔ 계층 표 |
| `scripts/update_profile.py` | 대문 생성기 (표준 라이브러리만 사용) |
| `scripts/tests/test_update_profile.py` | 생성기 단위 테스트 (네트워크 없음) |
| `profile/README.md` | 생성 결과 — 조직 대문에 그대로 보이는 파일 |
| `automation/update-profile.workflow.yml` | 매일 1회 도는 Actions 정의 (**`.github/workflows/`로 옮겨야 동작**) |
| `scripts/health_check.py` | 같은 실행에서 도는 조직 건강 점검 — [docs/health-check.md](health-check.md) |

## 아직 한 단계 남았습니다 — 워크플로 파일 옮기기

`automation/update-profile.workflow.yml`은 Actions가 인식하는 위치가 아닙니다.
`.github/workflows/update-profile.yml`로 옮기면 그때부터 매일 09:17 KST에 자동으로 돕니다.

- **웹에서**: 파일을 열고 ✏️ → 이름을 `.github/workflows/update-profile.yml`로 바꿔 커밋.
- **대구루에게**: "`automation/update-profile.workflow.yml`을 `.github/workflows/update-profile.yml`로 옮기고 `workflow_dispatch`로 한 번 돌려줘"라고 지시.
- 옮긴 뒤 `automation/` 폴더는 지워도 됩니다.

옮기기 전에도 아래 로컬 명령으로 대문을 갱신할 수 있습니다.

## 표시 규칙

| 표시 | 뜻 |
|---|---|
| 🟢 | 14일 이내 활동 |
| 🟡 | 15~60일 |
| ⚪ | 60일+ — 계층마다 하단 `<details>` 접힘 영역 |
| 🛠️ | 마지막 **작업 커밋** — 사람이나 에이전트가 직접 올린 커밋 |
| 🤖 | 마지막 **정기 자동 커밋** — 봇 계정이 올렸거나, 정기(schedule) 워크플로 실행 시간창 안에서 만들어진 커밋 |
| ✅ ❌ ⏳ ⏸ — | default 브랜치의 가장 최근 Actions 결과 (성공/실패/진행 중/취소·건너뜀/없음) |
| 🗄️ | 아카이브된 저장소 (빼지 않고 같은 규칙으로 정렬합니다) |

정렬은 계층 안에서 활동 시각 내림차순입니다. 아카이브된 저장소도 별도 필터로 빼지 않고,
오래된 것은 자연스럽게 `⚪ 60일+` 접힘 영역으로 내려갑니다.

## 활동성은 어떻게 판정하나

`pushedAt`만 보면 매일 도는 발행 파이프라인이 늘 '개발 중'처럼 보입니다. 그래서 커밋을 두 갈래로 나눕니다.

1. 저장소의 최근 커밋을 최대 400개까지 읽습니다 (비공개 저장소는 목록 단계에서 제외).
2. 커밋 작성자가 `automation_authors`(봇 계정)면 → 🤖 자동.
3. 작성자가 사람·에이전트 계정이라도, **정기(schedule) 워크플로 실행 시간창**(시작 3분 전 ~ 종료 10분 후) 안에서
   만들어진 커밋이면 → 🤖 자동. (Actions가 스스로 커밋하는 파이프라인 판별)
4. 나머지 → 🛠️ 작업.
5. 두 시각 중 더 최근 것을 그 저장소의 활동 시각으로 삼아 🟢/🟡/⚪를 정합니다.

알아 둘 한계:

- **외부 스케줄러가 에이전트 명의로 커밋하는 경우**(예: 크루의 크론이 `대구루 (AI)`·`agent:daeguru`·`Renover` 명의로 푸시)는
  작성자가 봇 계정이 아니고 Actions 실행도 아니므로 🛠️로 잡힙니다. 이때도 🤖 날짜가 비어 있으므로
  "정기 자동 커밋은 없다"는 사실은 그대로 드러납니다.
- 아카이브 처리처럼 커밋을 만들지 않는 push는 활동으로 치지 않습니다. 그래서 `pushedAt`과 하루 이틀 다를 수 있습니다.
- 저장소가 400개 커밋을 넘게 자동 커밋만 쌓았다면 🛠️ 날짜는 `—`로 나옵니다(최근 400개 안에 작업 커밋이 없음).

## 새 저장소를 계층에 붙이는 법

우선순위: **Topic → `layers.yml` 명시 목록 → 미분류**.

1. 저장소 Settings → Topics 에 `layer-1-memory` · `layer-2-skill` · `layer-3-runtime` · `layer-4-publishing` 중 하나를 답니다.
   → `layers.yml`을 고치지 않아도 다음 갱신부터 제 계층에 들어갑니다.
2. 또는 `layers.yml`의 해당 계층 `repos`에 이름을 한 줄 추가합니다.
3. 둘 다 없으면 대문 하단 **🧩 미분류**에 남습니다(사라지지 않습니다).

`layers.yml`은 2칸 들여쓰기, `key: value`, `- 목록`만 쓰는 좁은 YAML 서브셋입니다.
탭이나 고급 문법을 쓰면 스크립트가 줄 번호와 함께 에러를 냅니다.

## 로컬에서 돌리기

```bash
# 1) 테스트
python3 -m unittest discover -s scripts/tests -v

# 2) 대문 생성 (미리보기)
python3 scripts/update_profile.py --transport gh --dry-run > /tmp/profile.md

# 3) 실제 파일 갱신
python3 scripts/update_profile.py --transport gh

# 토큰이 있는 환경(Actions 등)에서는 그냥 실행하면 됩니다.
GITHUB_TOKEN=... python3 scripts/update_profile.py
```

`--transport gh`는 `gh` CLI 로그인을 그대로 씁니다. `--transport auto`(기본)는 진짜 토큰이 있으면 HTTP,
없으면 `gh`로 넘어갑니다. 자주 쓰는 옵션: `--org`, `--layers`, `--out`, `--now`(테스트용 고정 시각),
`--max-commit-pages`.

## 토큰

- Actions에서는 `secrets.GITHUB_TOKEN`으로 충분합니다(공개 저장소 조회 + 이 저장소 커밋).
- 다른 저장소의 Actions 실행 결과까지 확실히 읽고 싶으면 읽기 권한 PAT를 `PROFILE_TOKEN` 시크릿으로 추가하세요.
  없으면 막히는 저장소는 익명 공개 조회로 넘어가고, 그것도 안 되면 CI 칸이 `—`로 나옵니다.
