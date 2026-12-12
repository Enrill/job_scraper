"""공통 경로/날짜/시트 유틸 — scripts/ 안의 모든 스크립트가 임포트해서 쓴다.

폴더 규칙 (README.md 참고):
  results/YYYY-MM/jobs_YYYY-MM-DD.md   사용자용 일일 결과
  data/raw/        수집 원본 JSON (jobs_raw_YYYYMMDD.json, scrape_stats_YYYYMMDD.json)
  data/snapshots/  시트 스냅샷 (sheet_snapshot_YYYYMMDD.json)
  data/recheck/    마감 재확인 결과 (recheck_YYYYMMDD.json)
  data/new_rows/   적합도 판단 결과 (new_rows_YYYYMMDD.json) ← Claude가 매일 작성
  logs/<종류>/     실행 로그
  work/YYYY-MM-DD/ 그날만 쓰는 임시 스크립트 (불가피할 때만)
"""
import argparse
import json
import re
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CREDENTIALS_PATH = ROOT / "google_credentials.json"
# 시트 이름 등 개인 설정은 config/local.json(깃에 올리지 않음)에서 읽는다. 예시: config/local.example.json
_LOCAL_CONFIG = ROOT / "config" / "local.json"
_cfg = json.loads(_LOCAL_CONFIG.read_text(encoding="utf-8")) if _LOCAL_CONFIG.exists() else {}
SHEET_NAME = _cfg.get("sheet_name", "취업지원_현황추적")

RESULTS_DIR = ROOT / "results"
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
RECHECK_DIR = DATA_DIR / "recheck"
NEW_ROWS_DIR = DATA_DIR / "new_rows"
LOGS_DIR = ROOT / "logs"
WORK_DIR = ROOT / "work"

HEADERS = [
    "지원선택", "삭제요청", "출처사이트", "회사명", "공고제목", "적합도", "적합도근거",
    "마감일", "공고링크", "발견일", "지원상태", "지원일", "비고",
]
N_COLS = len(HEADERS)
SEL, DEL, SRC, COMP, TITLE, FIT, REASON, DEADLINE, LINK, FOUND, STATUS, APPLIED, NOTE = range(N_COLS)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
NO_DATE_DEADLINES = ("채용 시 마감", "상시 채용", "")

# 마감·지원 불가 판정 문구 (2026-12-11). 사람인 "본 채용정보는 마감 되었습니다",
# 잡코리아 접수 박스 "마감되었습니다."(열린 공고는 "남은 기간"), 인디스워크 "…마감된 공고 혹은 비공개입니다"
CLOSED_RE = re.compile(r"마감\s?되었습니다|비공개입니다|모집이\s?마감|채용이\s?마감|삭제된 공고|존재하지 않는 공고")


def closed_hits(html: str) -> list[str]:
    return sorted(set(m.group(0) for m in CLOSED_RE.finditer(html or "")))


UA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}


def date_arg_parser(desc: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=desc)
    p.add_argument("--date", default=date.today().isoformat(),
                   help="실행 기준일 YYYY-MM-DD (기본: 오늘)")
    return p


def parse_day(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def ymd(d: date) -> str:
    return d.strftime("%Y%m%d")


def ensure_dirs():
    for d in (RESULTS_DIR, RAW_DIR, SNAPSHOT_DIR, RECHECK_DIR, NEW_ROWS_DIR, LOGS_DIR, WORK_DIR):
        d.mkdir(parents=True, exist_ok=True)


def results_path(d: date) -> Path:
    p = RESULTS_DIR / d.strftime("%Y-%m") / f"jobs_{d.isoformat()}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def raw_path(d: date) -> Path:
    return RAW_DIR / f"jobs_raw_{ymd(d)}.json"


def stats_path(d: date) -> Path:
    return RAW_DIR / f"scrape_stats_{ymd(d)}.json"


def snapshot_path(d: date) -> Path:
    return SNAPSHOT_DIR / f"sheet_snapshot_{ymd(d)}.json"


def recheck_path(d: date) -> Path:
    return RECHECK_DIR / f"recheck_{ymd(d)}.json"


def new_rows_path(d: date) -> Path:
    return NEW_ROWS_DIR / f"new_rows_{ymd(d)}.json"


def latest_snapshot() -> Path | None:
    files = sorted(SNAPSHOT_DIR.glob("sheet_snapshot_*.json"))
    return files[-1] if files else None


def load_json(path: Path, default=None):
    if not path or not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def pad_rows(values):
    return [r + [""] * (N_COLS - len(r)) for r in values]


def is_true(v) -> bool:
    return str(v).strip().upper() == "TRUE"


def norm_company(name: str, loose: bool = False) -> str:
    """회사명 정규화. loose=True면 괄호 안 영문/브랜드명까지 제거 (주황 판정 표기차 보정용)."""
    s = re.sub(r"\(주\)|㈜|주식회사|\(유\)|\(재\)|\(의\)|\s", "", name or "")
    if loose:
        s = re.sub(r"\(.*?\)|\[.*?\]", "", s)
    return s


def norm_title(title: str) -> str:
    s = re.sub(r"\[.*?\]|\(.*?\)", "", title or "")
    return re.sub(r"[^\w가-힣]", "", s).lower()


def open_sheet():
    import gspread
    from google.oauth2.service_account import Credentials
    creds = Credentials.from_service_account_file(
        str(CREDENTIALS_PATH),
        scopes=["https://www.googleapis.com/auth/spreadsheets",
                "https://www.googleapis.com/auth/drive"])
    sh = gspread.authorize(creds).open(SHEET_NAME)
    return sh, sh.sheet1
