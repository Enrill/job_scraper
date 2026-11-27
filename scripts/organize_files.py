"""[파일 정리] 작업 폴더 최상위에 흩어진 파일을 기능별 폴더로 이동.

run_daily.ps1 이 매일 Claude 실행이 끝난 뒤 자동으로 호출한다 (수동 실행도 가능).
사용: python scripts/organize_files.py [--dry-run]

규칙 (README.md에 같은 표가 있음):
  jobs_YYYY-MM-DD.md                      → results/YYYY-MM/
  jobs_raw*.json, reco_*.json, *.csv      → data/raw/
  sheet_snapshot_*.json                   → data/snapshots/
  recheck_*.json                          → data/recheck/
  new_rows_*.json                         → data/new_rows/
  update_result_*.json                    → data/sheet_updates/
  이름_YYYYMMDD.py (날짜 붙은 일회성 스크립트) → archive/daily_scripts/<기능 그룹>/
  *.log / *.txt                           → logs/<기능 그룹>/
  그 밖의 모르는 파일                     → work/unsorted/
  work/YYYY-MM-DD/ 중 14일 지난 폴더      → archive/work/
최상위에 남는 것: CLAUDE.md, README.md, run_daily.ps1, run_daily.bat, google_credentials.json, 폴더들
"""
import argparse
import re
import shutil
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEEP_FILES = {"CLAUDE.md", "README.md", "run_daily.ps1", "run_daily.bat", "google_credentials.json",
              ".gitignore"}

# 파일명 앞부분(날짜 제외) → 기능 그룹
GROUPS = {
    "01_시트스냅샷_분석": ["snapshot_sheet", "sheet_snapshot", "analyze_sheet", "analyze", "check_dups",
                      "check_itw_links", "verify", "verify2", "verify_rules_result"],
    "02_마감재확인": ["recheck_closed", "recheck", "recheck_run"],
    "03_공고수집": ["scrape_today", "scrape_saramin_retry", "scrape", "scrape_run", "scrape_sr",
                "fetch_extra", "fetch_extra_run", "find_extra", "find_extra_run", "find_new_ids",
                "find_new_ids_run", "find_reco", "fetch_jk_extra", "fetch_pearlabyss", "refetch_empty",
                "reco", "jobs_raw", "jobs_raw_extra", "jobs_detailed"],
    "04_시트반영": ["update_sheet", "new_rows", "make_update", "update", "fix_orange", "fix_ineeji",
                "remove_dup", "fix_sheet", "update_result"],
    "05_결과파일작성": ["write_md"],
    "06_스크립트복사_폐지됨": ["copy_scripts"],
}
KIND_TO_GROUP = {k: g for g, kinds in GROUPS.items() for k in kinds}
DATE_IN_NAME = re.compile(r"_?(\d{8}|\d{4}-\d{2}-\d{2})(_\d+)?$")


def kind_of(stem: str) -> str:
    return DATE_IN_NAME.sub("", stem)


def group_of(stem: str) -> str:
    k = kind_of(stem)
    if k in KIND_TO_GROUP:
        return KIND_TO_GROUP[k]
    for kk, g in KIND_TO_GROUP.items():   # 새 이름이라도 앞부분이 같으면 같은 그룹
        if k.startswith(kk):
            return g
    return "99_기타"


def destination(p: Path) -> Path | None:
    name, stem, suf = p.name, p.stem, p.suffix.lower()
    if name in KEEP_FILES:
        return None
    m = re.fullmatch(r"jobs_(\d{4})-(\d{2})-\d{2}\.md", name)
    if m:
        return ROOT / "results" / f"{m.group(1)}-{m.group(2)}" / name
    if suf == ".json":
        if stem.startswith("sheet_snapshot"):
            return ROOT / "data" / "snapshots" / name
        if stem.startswith("recheck"):
            return ROOT / "data" / "recheck" / name
        if stem.startswith("new_rows"):
            return ROOT / "data" / "new_rows" / name
        if stem.startswith("update_result"):
            return ROOT / "data" / "sheet_updates" / name
        return ROOT / "data" / "raw" / name
    if suf == ".csv":
        return ROOT / "data" / "raw" / name
    if suf == ".py":
        if DATE_IN_NAME.search(stem):
            return ROOT / "archive" / "daily_scripts" / group_of(stem) / name
        return ROOT / "work" / "unsorted" / name   # 날짜 없는 새 스크립트 → 확인 후 scripts/ 로 승격하거나 삭제
    if suf in (".log", ".txt"):
        if name == "log.txt":
            return ROOT / "logs" / "run_daily_old_log.txt"
        return ROOT / "logs" / group_of(stem) / name
    return ROOT / "work" / "unsorted" / name


def move(src: Path, dst: Path, dry: bool):
    if dst.exists():
        dst = dst.with_name(f"{dst.stem}__dup{dst.suffix}")
    print(f"  {src.relative_to(ROOT)}  →  {dst.relative_to(ROOT)}")
    if not dry:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    moved = 0
    for p in sorted(ROOT.iterdir()):
        if p.is_file():
            dst = destination(p)
            if dst:
                move(p, dst, args.dry_run)
                moved += 1
    pyc = ROOT / "__pycache__"
    if pyc.exists() and not args.dry_run:
        shutil.rmtree(pyc, ignore_errors=True)

    cutoff = date.today() - timedelta(days=14)
    work = ROOT / "work"
    if work.exists():
        for d in sorted(work.iterdir()):
            if d.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name) and date.fromisoformat(d.name) < cutoff:
                move(d, ROOT / "archive" / "work" / d.name, args.dry_run)
                moved += 1
    print(f"정리 {'예정' if args.dry_run else '완료'}: {moved}개")


if __name__ == "__main__":
    main()
