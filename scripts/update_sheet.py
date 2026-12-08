"""[정리 0~3단계 + 신규 추가 + 재정렬/색상] 구글시트 갱신.

예전 update_sheet_YYYYMMDD.py / new_rows_YYYYMMDD.py / make_update / fix_orange 를 대체.
날짜마다 스크립트를 복사하지 말고, 그날 판단 결과만 JSON으로 작성해서 넘긴다.

사용: python scripts/update_sheet.py [--date YYYY-MM-DD] [--dry-run]
입력:
  data/new_rows/new_rows_YYYYMMDD.json  (Claude가 적합도 판단 후 작성. 없으면 신규 0건)
    {
      "rows": [ {"출처사이트","회사명","공고제목","점수"(0~100),"적합도"(상/중/하),
                 "적합도근거","마감일","공고링크", "주요업무","자격요건","우대사항"(md용, 선택)} ],
      "closed_links": [수동으로 마감 확인한 링크],      (선택)
      "excluded": ["수집 제외 내역 한 줄씩"],            (선택, md 기록용)
      "notes": ["시트 정리 관련 추가 메모"]              (선택, md 기록용)
    }
  data/recheck/recheck_YYYYMMDD.json  (closed=True 링크는 자동 삭제)
출력: data/sheet_updates/update_result_YYYYMMDD.json (write_md.py 가 읽음)
"""
from common import (APPLIED, COMP, DATA_DIR, DATE_RE, DEADLINE, DEL, FIT, HEADERS, LINK,
                    NO_DATE_DEADLINES, N_COLS, REASON, SEL, STATUS, TITLE, date_arg_parser,
                    ensure_dirs, is_true, load_json, new_rows_path, norm_company, open_sheet,
                    pad_rows, parse_day, recheck_path, save_json, ymd)

RED = {"red": 0.96, "green": 0.80, "blue": 0.80}
GREEN = {"red": 0.80, "green": 0.93, "blue": 0.80}
ORANGE = {"red": 1.0, "green": 0.85, "blue": 0.70}
YELLOW = {"red": 1.0, "green": 0.95, "blue": 0.70}
WHITE = {"red": 1.0, "green": 1.0, "blue": 1.0}


def grade_from_score(score: int) -> str:
    return "상" if score >= 75 else ("중" if score >= 50 else "하")


def sort_key(row):
    """지원 이력(지원완료/서류탈락) 행을 맨 위로, 각 그룹 안에서는 마감일 오름차순(날짜 아닌 값은 뒤)."""
    group = 0 if row[STATUS] in ("지원완료", "서류탈락") else 1
    d = row[DEADLINE]
    return (group, 0, d) if DATE_RE.fullmatch(d or "") else (group, 1, "")


def row_color(row, history, today):
    if row[STATUS] == "서류탈락":
        return RED
    if row[STATUS] == "지원완료":
        return GREEN
    if row[STATUS] == "미지원" and norm_company(row[COMP], loose=True) in history:
        return ORANGE
    past = DATE_RE.fullmatch(row[DEADLINE] or "") and parse_day(row[DEADLINE]) < today
    if past or row[FIT] == "하":
        return YELLOW
    return WHITE


def build_new_row(j, found_date):
    fit = j.get("적합도", "")
    reason = j.get("적합도근거", "")
    score = j.get("점수")
    if score is not None:
        g = grade_from_score(int(score))
        if not fit:
            fit = g
        elif fit != g:
            print(f"  [주의] 점수 {score}→{g} 인데 적합도 {fit}로 지정됨: {j.get('회사명')} (지정값 사용)")
        if not reason.startswith("["):
            reason = f"[{int(score)}점] {reason}"
    return ["FALSE", "FALSE", j["출처사이트"], j["회사명"], j["공고제목"], fit, reason,
            j.get("마감일", ""), j["공고링크"], found_date, "미지원", "", ""]


def main():
    p = date_arg_parser(__doc__)
    p.add_argument("--dry-run", action="store_true", help="시트에 쓰지 않고 결과만 출력")
    args = p.parse_args()
    today = parse_day(args.date)
    found_date = today.isoformat()
    ensure_dirs()

    spec = load_json(new_rows_path(today), {}) or {}
    new_rows = spec.get("rows", [])
    recheck = load_json(recheck_path(today), []) or []
    closed_links = {x["link"] for x in recheck if x.get("closed")} | set(spec.get("closed_links", []))
    print(f"[입력] 신규 후보 {len(new_rows)}건, 실제 마감 링크 {len(closed_links)}건")

    sh, ws = open_sheet()
    existing = ws.get_all_values()
    assert existing[0] == HEADERS, f"헤더 불일치: {existing[0]}"
    rows = pad_rows(existing[1:])
    links = {r[LINK] for r in rows}
    res = {"date": found_date, "removed_requested": [], "applied": [], "removed_expired": [],
           "removed_closed": [], "duplicates": [], "added": [], "orange": []}

    # 0) 삭제요청=TRUE → 무조건 삭제
    res["removed_requested"] = [[r[COMP], r[TITLE]] for r in rows if is_true(r[DEL])]
    rows = [r for r in rows if not is_true(r[DEL])]

    # 1) 지원선택=TRUE & 미지원 → 지원완료 (2·3단계보다 먼저)
    for r in rows:
        if r[STATUS] == "미지원" and is_true(r[SEL]):
            r[STATUS], r[APPLIED] = "지원완료", found_date
            res["applied"].append([r[COMP], r[TITLE], r[LINK], r[DEADLINE]])

    # 2) 마감 지난 미지원 삭제 / 3) 실제 마감 확인된 미지원 삭제
    kept = []
    for r in rows:
        if r[STATUS] == "미지원":
            if DATE_RE.fullmatch(r[DEADLINE] or "") and parse_day(r[DEADLINE]) < today:
                res["removed_expired"].append([r[COMP], r[TITLE], r[DEADLINE]])
                continue
            if r[LINK] in closed_links and r[DEADLINE] in NO_DATE_DEADLINES:
                res["removed_closed"].append([r[COMP], r[TITLE]])
                continue
        kept.append(r)
    rows = kept

    # 4) 신규 추가 (공고링크 중복이면 기존 행 보존)
    for j in new_rows:
        if j["공고링크"] in links:
            res["duplicates"].append([j["회사명"], j["공고제목"]])
            continue
        row = build_new_row(j, found_date)
        rows.append(row)
        links.add(row[LINK])
        res["added"].append([row[COMP], row[TITLE], row[FIT]])

    rows.sort(key=sort_key)
    history = {norm_company(r[COMP], loose=True) for r in rows if r[STATUS] in ("지원완료", "서류탈락")}
    colors = [row_color(r, history, today) for r in rows]
    res["orange"] = [[r[COMP], r[TITLE]] for r, c in zip(rows, colors) if c is ORANGE]

    for k, v in res.items():
        if isinstance(v, list):
            print(f"[{k}] {len(v)}건")
            for x in v:
                print("    -", " / ".join(map(str, x)))
    if args.dry_run:
        print("\n(dry-run: 시트에 쓰지 않음)")
        return

    values = [HEADERS] + [[is_true(r[SEL]), is_true(r[DEL])] + r[2:N_COLS] for r in rows]
    ws.clear()
    ws.update(values, "A1", value_input_option="USER_ENTERED")
    ws.format("A1:M1", {"textFormat": {"bold": True}})
    from gspread.utils import ValidationConditionType
    last = len(values)
    if last >= 2:
        ws.add_validation(f"A2:A{last}", ValidationConditionType.boolean, [])
        ws.add_validation(f"B2:B{last}", ValidationConditionType.boolean, [])
    try:
        ws.freeze(rows=1)
    except Exception:
        pass
    fmt = [{"range": f"C{i}:M{i}", "format": {"backgroundColor": c}} for i, c in enumerate(colors, start=2)]
    if len(existing) > last:
        fmt.append({"range": f"C{last + 1}:M{len(existing)}", "format": {"backgroundColor": WHITE}})
    if fmt:
        ws.batch_format(fmt)

    res["total_rows"] = len(rows)
    save_json(DATA_DIR / "sheet_updates" / f"update_result_{ymd(today)}.json", res)
    print(f"\n[시트] 신규 {len(res['added'])}건 추가, 총 {len(rows)}행. {sh.url}")
    if res["applied"]:
        print("⚠ 지원완료 처리된 행은 노션 '📆 취업 지원 현황 템플릿' DB에도 등록할 것 (CLAUDE.md 참고)")


if __name__ == "__main__":
    main()
