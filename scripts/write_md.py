"""[결과 기록] results/YYYY-MM/jobs_YYYY-MM-DD.md 생성.

예전 write_md_YYYYMMDD.py 대체. update_sheet.py 실행 후에 돌린다.
사용: python scripts/write_md.py [--date YYYY-MM-DD]
입력: data/new_rows/new_rows_YYYYMMDD.json (rows/excluded/notes)
      data/raw/jobs_raw_YYYYMMDD.json      (주요업무/자격요건/우대사항 원문)
      data/raw/scrape_stats_YYYYMMDD.json  (출처별 건수)
      data/sheet_updates/update_result_YYYYMMDD.json (정리 0~3단계 결과)
"""
import re

from common import (DATA_DIR, DATE_RE, date_arg_parser, ensure_dirs, load_json, new_rows_path,
                    parse_day, raw_path, results_path, stats_path, ymd)


def clean(text):
    text = re.sub(r"\s*[•\-ㆍ]\s+", " / ", text or "")
    text = re.sub(r"(\d+건\s*)?(자격요건|우대사항) 상세보기|닫기 - (자격요건|우대사항) 상세", "", text)
    text = re.sub(r"\s+", " ", text).strip(" /")
    return text[:400] or "(원문에 별도 기재 없음)"


def main():
    args = date_arg_parser(__doc__).parse_args()
    today = parse_day(args.date)
    ensure_dirs()
    spec = load_json(new_rows_path(today), {}) or {}
    rows = spec.get("rows", [])
    for j in rows:   # 점수만 있고 적합도가 비었으면 update_sheet.py 와 같은 기준으로 등급 부여
        if not j.get("적합도") and j.get("점수") is not None:
            s = int(j["점수"])
            j["적합도"] = "상" if s >= 75 else ("중" if s >= 50 else "하")
    raw = {j["공고링크"]: j for j in (load_json(raw_path(today), []) or [])}
    stats = load_json(stats_path(today), {}) or {}
    upd = load_json(DATA_DIR / "sheet_updates" / f"update_result_{ymd(today)}.json", {}) or {}

    def dkey(j):
        d = j.get("마감일", "")
        return (0, d) if DATE_RE.fullmatch(d) else (1, "")

    lines = [f"# {today.isoformat()} 수집 채용공고", ""]
    for grade in ("상", "중", "하"):
        group = sorted([j for j in rows if j.get("적합도") == grade], key=dkey)
        lines += [f"## 적합도 {grade} ({len(group)}건)", ""]
        if not group:
            lines += ["(해당 없음)", ""]
        for j in group:
            src = {**raw.get(j["공고링크"], {}), **j}
            score = f" ({j['점수']}점)" if j.get("점수") is not None else ""
            lines += [
                f"### {j['회사명']} — {j['공고제목']}{score}",
                f"- 출처사이트: {j['출처사이트']}",
                f"- 마감일: {j.get('마감일', '')}",
                f"- 링크: {j['공고링크']}",
                f"- 적합도근거: {j.get('적합도근거', '')}",
                f"- 주요업무: {clean(src.get('주요업무'))}",
                f"- 자격요건: {clean(src.get('자격요건'))}",
                f"- 우대사항: {clean(src.get('우대사항'))}",
                "",
            ]
        lines += ["---", ""]

    lines += ["## 수집 통계 (출처별)", ""]
    for site in ("사람인", "잡코리아", "인디스워크"):
        if site in stats:
            lines.append(f"- {site}: " + ", ".join(f"{k} {v}" for k, v in stats[site].items()))
    if stats:
        lines.append(f"- 사이트 간 중복 합침 {stats.get('사이트간_중복_합침', 0)}건, "
                     f"최종 후보 {stats.get('최종_후보_합계', 0)}건 → 시트 신규 {len(upd.get('added', []))}건")
    lines.append("")

    lines += ["## 시트 정리 내역", ""]
    labels = [("removed_requested", "삭제요청 체크 행 삭제"), ("applied", "지원선택 체크 → 지원완료 처리"),
              ("removed_expired", "마감일 지난 미지원 행 삭제"), ("removed_closed", "원문 재확인 실제 마감 삭제"),
              ("orange", "재공고(주황) 표시"), ("duplicates", "시트 중복(기존 행 보존)")]
    for key, label in labels:
        items = upd.get(key, [])
        lines.append(f"- {label}: {len(items)}건")
        for x in items[:40]:
            lines.append(f"  - {' / '.join(map(str, x[:3]))}")
    for n in spec.get("notes", []):
        lines.append(f"- {n}")
    lines.append("")

    lines += ["## 수집 제외 내역", ""]
    for e in spec.get("excluded", []):
        lines.append(f"- {e}")
    auto = stats.get("제외_목록", [])
    if auto:
        lines.append(f"- 자동 제외(공고명/경력 3년+/사이트 간 중복) {len(auto)}건:")
        lines += [f"  - {x}" for x in auto]
    lines.append("")

    out = results_path(today)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"저장 완료: {out}")


if __name__ == "__main__":
    main()
