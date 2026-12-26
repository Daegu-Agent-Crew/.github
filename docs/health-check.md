# 조직 건강 점검 (`scripts/health_check.py`)

대문(`update-profile.yml`)이 매일 도는 김에, 같은 실행에서 조직의 **멈춤 신호**만 골라 확인합니다.
아카이브를 강제하거나 새 저장소 생성을 막지 않습니다. 이상이 있을 때만 알리고, 없으면 조용히 끝납니다.

| 파일 | 역할 |
|---|---|
| `scripts/health_check.py` | 점검기 (표준 라이브러리만 사용, `update_profile.py`의 YAML 해석·GitHub 호출 재사용) |
| `scripts/tests/test_health_check.py` | 단위 테스트 (네트워크 없음) |
| `docs/health-check.md` | 이 문서 |

## 점검 항목 3가지

| # | 무엇 | 기준 | 어디로 |
|---|---|---|---|
| 1 | 데일리 레포가 멈췄나 | `ai-agent-news` · `agent_builder_public`의 마지막 **활동**(마지막 커밋과 마지막 Actions 실행 중 더 최근 것)이 48시간 초과 | Discord 알림 |
| 2 | main CI가 연속 실패하나 | `layers.yml`에 등록된 **비아카이브** 레포의 default 브랜치에서 최근 완료 실행이 **2회 이상 연속** `failure`/`timed_out` | Discord 알림 |
| 3 | 분류에서 빠진 레포가 있나 | 공개 레포 중 `layers.yml`·Topic 어디에도 안 걸린 것 | Discord 알림 (아카이브된 레포만 남으면 알림 아님) |

- 1번의 "활동"에 Actions 실행을 포함하는 이유: 커밋을 안 남기는 발행 파이프라인도 살아 있으면 정상으로 봅니다.
- **`sf-daily`는 2026-12-27 사용자 요청(“sf 데일리 내가 중지 시켰어”)으로 1번 점검 대상에서 뺐습니다.** 다시 가동하면 `scripts/health_check.py`의 `DEFAULT_DAILY_REPOS`에 되돌리거나 워크플로 env `DAILY_REPOS`로 넣으면 됩니다. `layers.yml`에는 그대로 있어 대문·CI 점검에는 남습니다.
- 2번에서 진행 중(`queued`/`in_progress`) 실행은 건너뛰고 셉니다. 그래서 방금 실패한 실행이 아직 목록 맨 위에 있어도 놓치지 않습니다.
- 조회가 막힌 레포(HTTP 403/404)는 "이상"이 아니라 **경고**로 따로 적습니다. 알림 피로를 만들지 않기 위해서입니다.

## 알림 정책

| 상황 | 동작 |
|---|---|
| 이상 있음 + `DISCORD_WEBHOOK_URL` 설정 | Discord로 리포트 전송 |
| 이상 없음 | 아무것도 보내지 않음 (하루 한 번 도는 점검이 매일 소음을 만들지 않도록) |
| **월요일(KST)** | 이상이 없어도 주간 건강 요약 전송 (공개 저장소 수 · CI 점검 수 · 미분류 수 포함) |
| `DISCORD_WEBHOOK_URL` 미설정 | 표준출력으로 리포트만 찍고 **정상 종료(0)** |
| 웹훅 전송 실패 | 종료 코드 2 (알림 경로가 죽은 것은 조용히 넘기지 않음) |

Discord content 2000자 제한에 맞춰 줄 단위로 잘라 여러 메시지로 보냅니다(`allowed_mentions: parse: []`).

## 넣지 않은 것 (의도)

- **21일 이상 무활동 레포의 아카이브 알림** — 아카이브는 강제하지 않습니다.
- **WIP 2건 초과 시 신규 저장소 생성 보류** — 생성도 막지 않습니다.

정리는 대문의 활동성 정렬(오래된 레포는 `⚪ 60일+` 접힘 영역으로 자연히 내려감)에 맡기고,
이 스크립트는 **멈춤·실패·미분류**만 감시합니다.

## 워크플로에 붙이는 법

`update-profile.yml`의 `update` job에서 대문을 그린 뒤 한 스텝만 더하면 됩니다.

```yaml
      - name: 조직 건강 점검
        env:
          GITHUB_TOKEN: ${{ secrets.PROFILE_TOKEN || secrets.GITHUB_TOKEN }}
          DISCORD_WEBHOOK_URL: ${{ secrets.DISCORD_WEBHOOK_URL }}
          ORG: Daegu-Agent-Crew
        run: python3 scripts/health_check.py
```

- `DISCORD_WEBHOOK_URL` 시크릿을 만들지 않아도 됩니다. 그때는 Actions 로그에 리포트만 남고 초록으로 끝납니다.
- 시크릿을 만들 때: Discord `#웹훅` 채널 → 채널 설정 → 연동 → 웹훅 → 새 웹훅 → URL 복사 →
  저장소 Settings → Secrets and variables → Actions → `DISCORD_WEBHOOK_URL`.

## 로컬에서 돌리기

```bash
# 테스트
python3 -m unittest discover -s scripts/tests -v

# 표준출력으로만 (웹훅 없이)
python3 scripts/health_check.py --transport gh --dry-run

# 고정 시각으로 (월요일 주간 요약 확인)
python3 scripts/health_check.py --transport gh --dry-run --now 2026-12-14T10:00:00+09:00

# 데일리 대상 바꿔 보기 (예: 제외한 sf-daily를 일시적으로 포함)
python3 scripts/health_check.py --transport gh --dry-run --daily "sf-daily,ai-agent-news"
```

옵션: `--org` · `--layers` · `--daily`(쉼표 구분) · `--stale-hours`(기본 48) · `--now` · `--dry-run` ·
`--api-url` · `--transport {auto,http,gh}`.
