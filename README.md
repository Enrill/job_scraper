# job_scraper 폴더 안내

데이터분석 신입 채용공고를 매일 수집 → 적합도 판단 → 구글시트 기록하는 도구.
운영 규칙 전체는 `CLAUDE.md`(비공개), 여기서는 **어디에 무엇이 있는지**만 정리한다.

## 공개 저장소 안내

이 저장소에는 **코드와 설명만** 올라가 있다. 다음은 개인정보라 `.gitignore`로 제외했다:
`CLAUDE.md`(후보자 프로필·판단 기준), `results/`·`data/`(수집 결과·지원 현황), `resume/`, `logs/`, `work/`,
`google_credentials.json`(서비스 계정 키), `config/local.json`(시트 이름 등 개인 설정).

직접 써 보려면:
1. `pip install gspread google-auth requests beautifulsoup4 playwright` → `python -m playwright install chromium`
2. 구글 서비스 계정 키를 `google_credentials.json`으로 저장하고 시트를 그 계정에 공유
3. `config/local.example.json`을 `config/local.json`으로 복사해 시트 이름 입력
4. 판단 기준(본인 프로필·적합도 규칙)을 담은 `CLAUDE.md`를 직접 작성
5. Windows 작업 스케줄러에 `run_daily.bat` 등록 — 실행 끝에 `scripts/git_sync.py`가 코드 변경분만
   커밋·푸시한다(개인정보 패턴이 보이면 커밋하지 않음)

## 폴더 구조

```
job_scraper/
├─ CLAUDE.md / README.md / run_daily.ps1 / run_daily.bat / google_credentials.json
├─ scripts/        ← 매일 쓰는 재사용 스크립트 (날짜는 --date 인자, 기본 오늘)
├─ results/        ← 일일 결과  results/2026-11/jobs_2026-11-21.md
├─ data/
│   ├─ raw/            수집 원본 (jobs_raw_*, jobs_raw_extra_*, reco_*, scrape_stats_*)
│   ├─ snapshots/      시트 스냅샷 (sheet_snapshot_*)
│   ├─ recheck/        마감 재확인 결과 (recheck_*)
│   ├─ new_rows/       적합도 판단 결과 (new_rows_*.json, Claude가 작성)
│   └─ sheet_updates/  시트 반영 결과 (update_result_*)
├─ logs/           ← run_daily.log + 기능 그룹별 과거 로그
├─ archive/
│   ├─ daily_scripts/  예전 날짜별 복사 스크립트 (기능 그룹별, 참고용)
│   ├─ legacy_scripts/ 초기 버전 스크립트
│   └─ work/           14일 지난 임시 작업 폴더
├─ work/           ← 그날 임시 스크립트 (work/YYYY-MM-DD/), 모르는 파일은 work/unsorted/
├─ config/         ← local.json(개인 설정, 비공개) / local.example.json
├─ applications/   ← 공고별 이력서 진단·공고 분석·면접 준비 결과 (비공개, 자동 이동 없음)
├─ resume/ templates/ olist-repurchase-analysis/  (비공개)
```

## 매일 실행 순서 (scripts/)

| 순서 | 스크립트 | 하는 일 |
|---|---|---|
| 1 | `sheet_snapshot.py` | 시트 스냅샷 저장 + 정리 0~3단계 대상 출력 |
| 2 | `recheck_closed.py` | 날짜 없는("채용 시 마감"/"상시 채용"/빈 값) 미지원 행 원문 재확인 |
| 3 | `scrape_today.py` | 사람인·잡코리아·인디스워크 신규 공고 수집 (공고명 선별, 경력 필터, 중복 합치기) |
| 4 | (Claude) | `data/raw/jobs_raw_*.json`을 읽고 100점 채점 → `data/new_rows/new_rows_*.json` |
| 5 | `update_sheet.py` | 삭제요청/지원완료/마감 삭제 + 신규 추가 + 정렬 + 색상 |
| 6 | `write_md.py` | `results/YYYY-MM/jobs_YYYY-MM-DD.md` 작성 |
| 끝 | `organize_files.py` | 최상위에 생긴 파일 자동 정리 (`run_daily.ps1`이 자동 호출) |

## 예전 날짜별 파일이 하던 일 (archive/daily_scripts/ · logs/ 그룹)

| 그룹 | 예전 파일 이름 | 하던 일 | 지금 대체하는 것 |
|---|---|---|---|
| 01_시트스냅샷_분석 | `snapshot_sheet_*`, `analyze_sheet_*`, `check_dups_*`, `check_itw_links_*`, `verify*_*` | 시트를 JSON으로 저장하고 삭제요청/지원선택/마감 대상 확인, 중복·링크 점검 | `sheet_snapshot.py` |
| 02_마감재확인 | `recheck_closed_*`, `recheck_*.json/log` | 날짜 없는 미지원 공고 원문을 다시 열어 마감 여부 확인 | `recheck_closed.py` |
| 03_공고수집 | `scrape_today_*`, `find_extra_*`, `fetch_extra_*`, `find_new_ids_*`, `scrape_saramin_retry_*`, `fetch_jk_extra_*`, `refetch_empty_*`, `jobs_raw*`, `reco_*` | 기본 수집 + 추가 검색어 보조 수집 + 빈 본문 재수집 | `scrape_today.py` |
| 04_시트반영 | `update_sheet_*`, `new_rows_*`, `make_update_*`, `fix_orange_*`, `remove_dup_*`, `fix_ineeji_*` | 그날 신규 행 정의 + 시트 갱신 + 주황 표기차 보정 | `update_sheet.py` + `data/new_rows/*.json` |
| 05_결과파일작성 | `write_md_*` | 일일 md 결과 파일 작성 | `write_md.py` |
| 06_스크립트복사_폐지됨 | `copy_scripts_*` | 전날 스크립트를 날짜만 바꿔 복사 | 필요 없음 (날짜 인자로 대체) |
| 99_기타 | `_tail.txt`, `out1.txt` | 임시 출력 | — |

## 자동 정리 규칙 (organize_files.py)

| 최상위에 생긴 파일 | 이동 위치 |
|---|---|
| `jobs_YYYY-MM-DD.md` | `results/YYYY-MM/` |
| `sheet_snapshot_*.json` / `recheck_*.json` / `new_rows_*.json` / `update_result_*.json` | `data/snapshots/` / `data/recheck/` / `data/new_rows/` / `data/sheet_updates/` |
| 그 밖의 `*.json`, `*.csv` | `data/raw/` |
| `이름_YYYYMMDD.py` | `archive/daily_scripts/<기능 그룹>/` |
| `*.log`, `*.txt` | `logs/<기능 그룹>/` |
| 날짜 없는 `*.py`, 기타 | `work/unsorted/` (확인 후 `scripts/`로 옮기거나 삭제) |

수동 실행: `python scripts/organize_files.py --dry-run` (미리보기) → `python scripts/organize_files.py`
