"""[정리 3단계] "채용 시 마감"/"상시 채용"/빈 값 미지원 행 원문 재확인.

사용: python scripts/recheck_closed.py [--date YYYY-MM-DD]
입력: data/snapshots/sheet_snapshot_YYYYMMDD.json (먼저 sheet_snapshot.py 실행)
출력: data/recheck/recheck_YYYYMMDD.json
  - closed=True  : 마감 문구 발견 → update_sheet.py 가 자동 삭제
  - company_found=False : 잡코리아 ID 재사용 의심 → Claude가 원문 제목 직접 확인 후
    data/new_rows/new_rows_YYYYMMDD.json 의 "closed_links"에 수동 추가
"""
import time

import requests

from common import (COMP, DEADLINE, LINK, NO_DATE_DEADLINES, SRC, STATUS, TITLE, UA_HEADERS,
                    date_arg_parser, ensure_dirs, load_json, norm_company, pad_rows, parse_day,
                    recheck_path, save_json, snapshot_path)

CLOSED_PATTERNS = ["마감되었습니다", "접수마감", "마감된 공고", "비공개입니다",
                   "모집이 마감", "채용이 마감", "존재하지 않는", "삭제된 공고"]


def fetch_text(link: str) -> tuple[int, str]:
    resp = requests.get(link, headers=UA_HEADERS, timeout=15)
    text = resp.text
    if "inthiswork.com" in link and resp.status_code == 200 and "모집" not in text:
        try:
            from fetch_rendered import fetch_rendered_text
            text = fetch_rendered_text(link)
        except Exception:
            pass
    return resp.status_code, text


def main():
    args = date_arg_parser(__doc__).parse_args()
    today = parse_day(args.date)
    ensure_dirs()
    snap = load_json(snapshot_path(today))
    if snap is None:
        raise SystemExit("스냅샷이 없습니다. 먼저 python scripts/sheet_snapshot.py 실행")
    rows = pad_rows(snap[1:])
    targets = [r for r in rows if r[STATUS] == "미지원" and r[DEADLINE] in NO_DATE_DEADLINES]
    print(f"재확인 대상: {len(targets)}건 (전부 확인)")

    results = []
    for i, r in enumerate(targets, 1):
        item = {"source": r[SRC], "company": r[COMP], "title": r[TITLE], "link": r[LINK]}
        try:
            status, text = fetch_text(r[LINK])
            hits = [p for p in CLOSED_PATTERNS if p in text]
            key = norm_company(r[COMP], loose=True)[:4]
            item.update(status=status, hits=hits, company_found=bool(key) and key in text,
                        closed=bool(hits) or status == 404, len=len(text))
            print(f"[{i}/{len(targets)}] {status} closed={item['closed']} comp={item['company_found']}"
                  f" | {r[COMP]} | {r[TITLE][:30]}")
        except Exception as e:
            item["error"] = str(e)
            print(f"[{i}/{len(targets)}] ERR {e} | {r[COMP]}")
        results.append(item)
        time.sleep(1.2)

    out = recheck_path(today)
    save_json(out, results)
    print(f"\n실제 마감 {sum(1 for x in results if x.get('closed'))}건, "
          f"회사명 불일치(확인 필요) {sum(1 for x in results if x.get('company_found') is False)}건, "
          f"오류 {sum(1 for x in results if 'error' in x)}건 → {out}")


if __name__ == "__main__":
    main()
