"""[정리 0~3단계 사전 분석] 시트 스냅샷 저장 + 처리 대상 요약.

예전 snapshot_sheet_YYYYMMDD.py + analyze_sheet_YYYYMMDD.py 를 합친 것.
사용: python scripts/sheet_snapshot.py [--date YYYY-MM-DD]
출력: data/snapshots/sheet_snapshot_YYYYMMDD.json
"""
from collections import Counter

from common import (COMP, DEADLINE, DEL, LINK, NO_DATE_DEADLINES, SEL, SRC, STATUS, TITLE,
                    DATE_RE, date_arg_parser, ensure_dirs, is_true, open_sheet, pad_rows,
                    parse_day, save_json, snapshot_path)


def main():
    args = date_arg_parser(__doc__).parse_args()
    today = parse_day(args.date)
    ensure_dirs()

    sh, ws = open_sheet()
    vals = ws.get_all_values()
    out = snapshot_path(today)
    save_json(out, vals)
    rows = pad_rows(vals[1:])
    print(f"[스냅샷] {len(rows)}행 저장 → {out}")
    print(f"헤더: {vals[0]}")

    print("\n[0단계] 삭제요청=TRUE")
    for r in rows:
        if is_true(r[DEL]):
            print(f"  {r[STATUS]} | {r[COMP]} | {r[TITLE]} | {r[LINK]}")

    print("[1단계] 지원선택=TRUE & 미지원 → 지원완료 대상 (노션 등록도 필요)")
    for r in rows:
        if is_true(r[SEL]) and r[STATUS] == "미지원":
            print(f"  {r[SRC]} | {r[COMP]} | {r[TITLE]} | {r[DEADLINE]} | {r[LINK]}")

    print("[2단계] 마감 지난 미지원")
    for r in rows:
        if r[STATUS] == "미지원" and DATE_RE.fullmatch(r[DEADLINE]) and parse_day(r[DEADLINE]) < today:
            print(f"  {r[COMP]} | {r[TITLE]} | {r[DEADLINE]}")

    n3 = sum(1 for r in rows if r[STATUS] == "미지원" and r[DEADLINE] in NO_DATE_DEADLINES)
    print(f"[3단계] 재확인 대상(채용 시 마감/상시 채용/빈 값): {n3}건 → scripts/recheck_closed.py")
    print("[지원상태 분포]", dict(Counter(r[STATUS] for r in rows)))


if __name__ == "__main__":
    main()
