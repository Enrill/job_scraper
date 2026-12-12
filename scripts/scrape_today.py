"""
[신규 수집] 사람인/잡코리아/인디스워크 "데이터분석" 신입·인턴 채용공고 수집기.

예전 scrape_today_YYYYMMDD.py + find_extra / fetch_extra / find_new_ids 를 하나로 합친 것.
날짜별로 복사하지 말고 그대로 실행한다.

사용: python scripts/scrape_today.py [--date YYYY-MM-DD] [--pages 2] [--max-per-site 20]
출력: data/raw/jobs_raw_YYYYMMDD.json   (상세 수집된 신규 후보 — 적합도 판단 대상)
      data/raw/scrape_stats_YYYYMMDD.json (출처별·단계별 건수, 제외 사유)

2026-11-21 개선 (공유받은 'AI 취업 비서' 프롬프트의 장점 반영):
  1) 검색어 여러 개 + 결과 여러 쪽 확인 (기존: 키워드 1개, 1쪽 상위 15건)
  2) 공고명 1차 선별 — 데이터 관련 공고명 우선, 시니어/팀장급·명백한 무관 직무
     (영업·간호·생산 등)는 상세를 열기 전에 제외 → 이력서와 가까운 것부터 최대 20건만 상세 수집
  3) 시트에 이미 있는 공고는 상세를 다시 열지 않음 (최신 시트 스냅샷 기준)
  4) 상세 단계에서 요구 경력 3년 이상 + 신입/경력무관 표기 없음 → 제외
  5) 여러 사이트에 올라온 같은 공고(회사명+공고명) 하나로 합침
  6) 출처별 읽은 공고 수 / 단계별 남은 수 / 제외 사유를 통계 파일로 남김
"""
import re
import time

import requests
from bs4 import BeautifulSoup

from common import (DATE_RE, LINK, UA_HEADERS, closed_hits, date_arg_parser, ensure_dirs, latest_snapshot, load_json,
                    norm_company, norm_title, pad_rows, parse_day, raw_path, save_json,
                    snapshot_path, stats_path)

HEADERS = UA_HEADERS
REQUEST_DELAY = 1.2

SARAMIN_KEYWORDS = ["데이터분석", "데이터 분석가", "데이터 분석 인턴"]
JOBKOREA_KEYWORDS = ["데이터분석", "데이터 분석가", "데이터 인턴", "Data Analyst", "데이터 엔지니어 신입"]

ENTRY_OK_PATTERNS = ["신입", "경력무관", "경력 1년이하", "경력1년이하"]

# 공고명 선별 — 강한 데이터 신호(3점) / 약한 신호(2점) / 무관(제외) / 시니어급(무조건 제외)
STRONG_TITLE = re.compile(r"데이터\s*분석|데이터\s*애널|Data\s*Analy|빅데이터|BI\b|비즈니스\s*인텔리전스"
                          r"|데이터\s*사이언|Data\s*Scien|데이터\s*엔지니어|Data\s*Engineer|통계\s*분석", re.I)
WEAK_TITLE = re.compile(r"데이터|Data|AI|인공지능|머신러닝|ML\b|딥러닝|통계|분석|SQL|파이썬|Python"
                        r"|애널리스트|Analyst|리서치|인턴|Intern", re.I)
UNRELATED_TITLE = re.compile(r"영업|세일즈|Sales|간호|방사선|약사|조리|생산직|생산\s*관리|배송|운전|기사\s*모집"
                             r"|상담원|콜센터|텔레마케|디자이너|일러스트|강사|교사|보육|요양|물류|현장직"
                             r"|경리|회계\s*담당|인테리어|시공|설비|용접|정비|미용|매장|판매원", re.I)
SENIOR_TITLE = re.compile(r"시니어|Senior|Sr\.|팀장|파트장|실장|본부장|수석|책임급|Lead\b|리드|Head\b"
                          r"|Director|Principal|Staff\s*Engineer|경력\s*[3-9]\s*년|[5-9]\s*년\s*이상", re.I)
NEUTRAL_SLOTS = 3   # 공고명만으로 판단 불가(예: "○○ 채용공고")인 것은 사이트당 최대 3건만 상세 확인


def title_score(title: str) -> tuple[int, str]:
    """(점수, 제외사유). 점수 -1 = 제외."""
    t = title or ""
    if SENIOR_TITLE.search(t):
        return -1, "시니어/고연차 공고명"
    if STRONG_TITLE.search(t):
        return 3, ""
    if UNRELATED_TITLE.search(t):
        return -1, "무관 직무 공고명"
    if WEAK_TITLE.search(t):
        return 2, ""
    return 0, ""


def is_entry_ok(cond_text: str) -> bool:
    if not cond_text:
        return True
    for ok in ENTRY_OK_PATTERNS:
        if ok in cond_text:
            return True
    m = re.search(r"경력\s*(\d+)\s*[~\-]?\s*(\d*)\s*년", cond_text)
    if m and int(m.group(1)) >= 2:
        return False
    return True


def detail_experience_gap(detail: dict) -> str:
    """상세 자격요건 기준 요구 경력이 3년 이상이고 신입/무관 표기가 없으면 제외 사유 반환."""
    text = " ".join([detail.get("자격요건", ""), detail.get("경력조건_목록", "")])
    if re.search(r"신입|경력\s*무관|인턴", text):
        return ""
    body = detail.get("자격요건", "") + " " + detail.get("상세요강_발췌", "")
    years = [int(y) for y in re.findall(r"경력\s*(\d+)\s*년\s*(?:이상|↑|~)", text + " " + body)]
    years += [int(y) for y in re.findall(r"(\d+)\s*년\s*이상", body)]
    if years and min(years) >= 3:
        return f"요구 경력 {min(years)}년 이상(신입 불가)"
    return ""


def saramin_list(keyword: str, page: int = 1):
    url = "https://www.saramin.co.kr/zf_user/search/recruit"
    params = {"searchword": keyword, "recruitPage": page, "recruitSort": "reg_dt"}
    resp = requests.get(url, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    jobs, seen = [], set()
    for item in soup.select(".item_recruit"):
        tit = item.select_one(".job_tit a")
        link_tag = item.select_one("a.data_layer") or tit
        if not link_tag:
            continue
        m = re.search(r"rec_idx=(\d+)", link_tag.get("href") or "")
        if not m or m.group(1) in seen:
            continue
        rec_idx = m.group(1)
        seen.add(rec_idx)
        corp = item.select_one(".corp_name a")
        jobs.append({
            "rec_idx": rec_idx,
            "detail_url": f"https://www.saramin.co.kr/zf_user/jobs/view?rec_idx={rec_idx}",
            "title": (tit.get("title") or tit.get_text(strip=True)) if tit else "",
            "company": corp.get_text(strip=True) if corp else "",
            "cond_text": " ".join(s.get_text(strip=True) for s in item.select(".job_condition span")),
        })
    return jobs


_SARAMIN_FREE_LABELS = [
    ("우대", r"우대\s*사항|이런\s*분이면\s*더\s*좋|Preferred"),
    ("자격", r"자격\s*요건|지원\s*자격|필수\s*요건|이런\s*분을\s*찾|Qualifications|Requirements"),
    ("업무", r"주요\s*업무|담당\s*업무|하는\s*일|이런\s*일을|Responsibilities"),
    ("끝", r"근무\s*조건|근무\s*형태|전형\s*절차|복리\s*후생|혜택|접수\s*방법|채용\s*절차"),
]


def _saramin_free_sections(text: str, limit: int = 600):
    """자유 양식 본문 텍스트를 라벨 위치로 잘라 (주요업무, 자격요건, 우대사항) 반환.
    라벨을 못 찾으면 본문 앞부분을 '(상세요강 원문 발췌)'로 주요업무에 넣는다."""
    marks = []
    for key, pat in _SARAMIN_FREE_LABELS:
        m = re.search(pat, text)
        if m:
            marks.append((m.start(), m.end(), key))
    marks.sort()
    out = {"업무": "", "자격": "", "우대": ""}
    for i, (st, en, key) in enumerate(marks):
        if key == "끝":
            continue
        nxt = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        out[key] = text[en:nxt].strip(" :：-")[:limit]
    if not any(out.values()) and text.strip():
        out["업무"] = "(상세요강 원문 발췌) " + text[:limit]
    return out["업무"], out["자격"], out["우대"]


def saramin_detail(job: dict):
    resp = requests.get(job["detail_url"], headers=HEADERS, timeout=15)
    if resp.status_code != 200:
        return None
    soup = BeautifulSoup(resp.text, "html.parser")

    company_tag = soup.select_one("a.company") or soup.select_one(".company")
    company = company_tag.get_text(strip=True) if company_tag else "회사명 미상"

    h1 = soup.find("h1")
    title = h1.get_text(" ", strip=True) if h1 else "제목 미상"

    fields = {}
    for p in soup.select("p.info-block__title"):
        label = re.sub(r"[^\w가-힣]", "", p.get_text(strip=True))
        sib = p.find_next_sibling()
        if sib:
            fields[label] = sib.get_text(" ", strip=True)
    if not fields:
        dt_marker = soup.find(string=re.compile("자격요건"))
        if dt_marker:
            container = dt_marker.parent.parent.parent
            for dl in container.find_all("dl"):
                dt = dl.find("dt")
                dd = dl.find("dd")
                if dt and dd:
                    fields[dt.get_text(strip=True)] = dd.get_text(" ", strip=True)

    duty = fields.get("주요업무", "") or fields.get("담당업무", "")
    qualification = fields.get("자격요건", "") or fields.get("지원자격", "")
    preferred = fields.get("우대사항", "")

    # (2026-11-29) 자유 양식 공고: info-block/dl 없이 .user_content에 본문만 있는 경우
    if not (duty or qualification or preferred):
        uc = soup.select_one(".user_content")
        if uc:
            duty, qualification, preferred = _saramin_free_sections(uc.get_text(" ", strip=True))

    deadline = ""
    meta_desc = soup.find("meta", attrs={"name": "description"})
    if meta_desc and meta_desc.get("content"):
        content = meta_desc["content"]
        if re.search(r"마감일\s*[:：]\s*채용\s*시", content):
            deadline = "채용 시 마감"
        else:
            m = re.search(r"마감일\s*[:：]\s*(\d{4}-\d{2}-\d{2})", content)
            if m:
                deadline = m.group(1)

    return {
        "출처사이트": "사람인",
        "회사명": company,
        "공고제목": title,
        "주요업무": duty,
        "자격요건": qualification,
        "우대사항": preferred,
        "마감일": deadline,
        "공고링크": job["detail_url"],
        "경력조건_목록": job.get("cond_text", ""),
        "마감_표시": bool(closed_hits(resp.text)),
    }


def jobkorea_list(keyword: str, page: int = 1):
    url = "https://www.jobkorea.co.kr/Search/"
    params = {"stext": keyword, "Page_No": page}
    resp = requests.get(url, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    jobs = []
    seen = set()
    for card in soup.select("div.flex.w-full.gap-5.p-7"):
        anchors = card.find_all("a", href=re.compile(r"GI_Read"))
        if not anchors:
            continue
        m = re.search(r"GI_Read/(\d+)", anchors[0]["href"])
        if not m:
            continue
        rec_idx = m.group(1)
        if rec_idx in seen:
            continue
        seen.add(rec_idx)

        title = ""
        company = ""
        for a in anchors:
            comp = a.get("data-sentry-component")
            txt = a.get_text(strip=True)
            if comp == "Title":
                title = txt
            elif txt and not company and comp != "CompanyLogo":
                company = txt

        cond_text = ""
        for span in card.find_all("span"):
            txt = span.get_text(strip=True)
            if re.match(r"^(신입|경력)", txt):
                cond_text = txt
                break

        jobs.append({
            "rec_idx": rec_idx,
            "detail_url": f"https://www.jobkorea.co.kr/Recruit/GI_Read/{rec_idx}",
            "title": title,
            "company": company,
            "cond_text": cond_text,
        })
    return jobs


def jobkorea_detail(job: dict):
    resp = requests.get(job["detail_url"], headers=HEADERS, timeout=15)
    if resp.status_code != 200:
        return None
    soup = BeautifulSoup(resp.text, "html.parser")

    title = job.get("title", "")
    company = job.get("company", "")
    if not title or not company:
        t = soup.title.get_text(strip=True) if soup.title else ""
        m = re.match(r"(.+?)\s*채용\s*-\s*(.+?)\s*\|\s*잡코리아", t)
        if m:
            company = company or m.group(1).strip()
            title = title or m.group(2).strip()

    duty = ""
    field_elem = soup.find(string=re.compile(r"^모집분야$"))
    if field_elem:
        row = field_elem.parent.parent.parent
        if row:
            full = row.get_text(" ", strip=True)
            duty = full.replace("모집분야", "", 1).strip()

    exp_txt, edu_txt, core_txt = "", "", ""
    for label, holder in (("경력", "exp"), ("학력", "edu"), ("핵심역량", "core")):
        el = soup.find(string=re.compile(f"^{label}$"))
        if el:
            sib_texts = []
            node = el.parent
            for _ in range(3):
                node = node.find_next_sibling()
                if node is None:
                    break
                txt = node.get_text(" ", strip=True)
                if txt and txt != label:
                    sib_texts.append(txt)
            val = " ".join(sib_texts)[:120]
            if holder == "exp":
                exp_txt = val
            elif holder == "edu":
                edu_txt = val
            else:
                core_txt = val

    qualification = " / ".join(x for x in [exp_txt, edu_txt] if x)
    preferred = f"핵심역량: {core_txt}" if core_txt else ""

    deadline = ""
    meta_desc = soup.find("meta", attrs={"name": "description"})
    if meta_desc and meta_desc.get("content"):
        content = meta_desc["content"]
        if re.search(r"마감일\s*[:：]\s*상시\s*채용", content):
            deadline = "상시 채용"
        else:
            m = re.search(r"마감일\s*[:：]\s*(\d{4})\.(\d{2})\.(\d{2})", content)
            if m:
                deadline = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

    return {
        "출처사이트": "잡코리아",
        "회사명": company or "회사명 미상",
        "공고제목": title or "제목 미상",
        "주요업무": duty,
        "자격요건": qualification,
        "우대사항": preferred,
        "마감일": deadline,
        "공고링크": job["detail_url"],
        "경력조건_목록": job.get("cond_text", ""),
        "마감_표시": bool(closed_hits(resp.text)),
    }


def inthiswork_list():
    url = "https://inthiswork.com/entry"
    last_exc = None
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            break
        except requests.RequestException as e:
            last_exc = e
            time.sleep(5)
    else:
        raise last_exc
    soup = BeautifulSoup(resp.text, "html.parser")

    jobs = []
    for el in soup.select(".dpt-entry"):
        data_title = el.get("data-title", "")
        data_tag = el.get("data-post_tag", "")
        if "데이터" not in data_title and "데이터" not in data_tag:
            continue
        link_tag = el.select_one("a.dpt-permalink")
        if not link_tag:
            continue
        href = link_tag.get("href")
        # data-title 은 소문자로 바뀌어 있음(예: "it/ai") → 원래 표기가 남은 링크 텍스트 우선
        sr = el.select_one(".screen-reader-text")
        display_title = sr.get_text(strip=True) if sr else ""
        jobs.append({
            "data_title": display_title or data_title,
            "data_tag": data_tag,
            "detail_url": href,
        })
    return jobs


# 인디스워크 본문 섹션 분류 (2026-11-23 개편)
# 예전엔 h4.wp-block-heading + p.wp-block-paragraph 구조였으나, 지금은 공고마다 h2/h3/h4 헤딩에
# "이런 일을 해요!", "이런 분과 함께하고 싶어요", "Minimum Qualifications" 처럼 자유 문구를 쓰고
# 내용도 ul/li 로 들어간다. 그래서 .post-content 를 문서 순서대로 훑으며 헤딩 문구를 키워드로 분류한다.
# (우대 → 자격 → 업무 → 모집기간 순으로 검사: "~갖추신 분이면 더욱 좋습니다"는 우대로 가야 함)
ITW_SECTION_RULES = [
    ("우대사항", re.compile(r"우대|더\s*좋|더욱\s*좋|더욱\s*환영|Preferred|Nice\s*to|Plus|가산", re.I)),
    ("자격요건", re.compile(r"자격|지원\s*요건|필수|이런\s*분|함께\s*하고\s*싶|함께하고\s*싶|모십니다|찾습니다"
                            r"|갖추신|Qualification|Requirement|Who\s*you|What\s*we.*look", re.I)),
    ("담당업무", re.compile(r"업무|하는\s*일|이런\s*일|역할|모집\s*부문|모집분야|상세\s*내용|Responsibilit"
                            r"|일들이|하실\s*일|될\s*일|What\s*you.*do|About\s*the\s*Role|Description|Job\s*Summary", re.I)),
    ("모집기간", re.compile(r"모집\s*기간|접수\s*기간|접수\s*기한|지원\s*기간|마감", re.I)),
]
ITW_STOP = re.compile(r"오늘\s*핫한\s*공고|함께\s*보면\s*좋은|최신\s*댓글")
ITW_CLOSED = "이 공고는 마감된 공고 혹은 비공개입니다"


def _itw_sections(content):
    """.post-content 를 (헤딩 문구, 본문) 목록으로. 반응형 레이아웃 탓에 본문이 두 번 들어있어
    같은 헤딩이 다시 나오면 건너뛴다."""
    sections, cur, buf, seen = [], None, [], set()

    def flush():
        if cur is not None and cur not in seen:
            seen.add(cur)
            sections.append((cur, "\n".join(buf).strip()))

    blocks = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "td", "dd"]
    for el in content.find_all(blocks):
        # 다른 블록을 품은 컨테이너는 건너뛰고 말단 블록만 읽는다
        # (일부 공고는 본문 전체가 바깥 <p> 하나에 감싸여 있어 '중첩 p 제외' 방식은 본문을 다 놓침)
        if el.find(blocks):
            continue
        txt = el.get_text(" ", strip=True).replace("​", "")
        if not txt:
            continue
        # 굵은 글씨 한 줄짜리 p 가 소제목 역할을 하는 공고도 있다 (예: "Description" 아래 "자격 요건")
        bold = "".join(b.get_text(strip=True) for b in el.find_all(["strong", "b"])).replace("​", "")
        is_sub = (el.name == "p" and len(txt) <= 30 and bold.replace(" ", "") == txt.replace(" ", "")
                  and any(rx.search(txt) for _, rx in ITW_SECTION_RULES))
        if el.name[0] == "h" or is_sub:
            if ITW_STOP.search(txt):
                break
            flush()
            cur, buf = txt, []
        elif cur is not None and cur not in seen:
            buf.append(("- " if el.name == "li" else "") + txt)
    flush()
    return sections


def inthiswork_detail(job: dict):
    resp = requests.get(job["detail_url"], headers=HEADERS, timeout=15)
    if resp.status_code != 200:
        return None
    soup = BeautifulSoup(resp.text, "html.parser")

    data_title = job.get("data_title", "")
    parts = data_title.split("｜")
    if len(parts) >= 2:
        rest = parts[1]
    else:
        rest = data_title
    company = ""
    title = rest
    m = re.match(r"\[(.+?)\]\s*(.*)", rest)
    if m:
        company = m.group(1).strip()
        title = m.group(2).strip()
    elif len(parts) >= 2:
        company = parts[0].strip()
        title = rest.strip()

    content = soup.select_one(".post-content") or soup.select_one("main") or soup.body
    fields = {}
    for heading, body in (_itw_sections(content) if content else []):
        if not body:
            continue
        for label, rx in ITW_SECTION_RULES:
            if rx.search(heading):
                fields[label] = ((fields[label] + "\n" + body) if label in fields else body)[:1500]
                break

    duty = fields.get("담당업무", "")
    qualification = fields.get("자격요건", "")
    preferred = fields.get("우대사항", "")
    excerpt = ""
    if content:
        body_all = re.sub(r"\s+", " ", content.get_text(" ", strip=True))
        stop = ITW_STOP.search(body_all)
        body_all = body_all[:stop.start()] if stop else body_all
        half = len(body_all) // 2   # 본문 중복 제거 (앞 절반과 뒤 절반이 같으면 앞만)
        if half > 200 and body_all[:half].strip() == body_all[half:].strip():
            body_all = body_all[:half]
        excerpt = body_all[:1500]
        # 헤딩으로 업무를 못 찾았으면(헤딩 없는 자유 서술형 등) 본문 발췌로 채운다
        if len(duty) < 40 and len(qualification) < 40 and len(excerpt) > 200:
            duty = "(본문 발췌) " + excerpt[:800]

    deadline = ""
    recruit_period = fields.get("모집기간", "")
    body_text = soup.get_text(" ", strip=True)
    if recruit_period:
        if "상시" in recruit_period:
            deadline = "상시 채용"
        else:
            m2 = re.search(r"~\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})", recruit_period)
            if m2:
                deadline = f"{m2.group(1)}-{int(m2.group(2)):02d}-{int(m2.group(3)):02d}"
    if not deadline:
        m3 = re.search(r"접수기한[^0-9]*\d{4}\.\d{2}\.\d{2}[^~]*~\s*(\d{4})\.(\d{2})\.(\d{2})", body_text)
        if m3:
            deadline = f"{m3.group(1)}-{m3.group(2)}-{m3.group(3)}"
        elif "상시" in (recruit_period or excerpt[:3000]):
            deadline = "상시 채용"
    if not deadline and not recruit_period:
        deadline = "상시 채용"

    return {
        "출처사이트": "인디스워크",
        "회사명": company or "회사명 미상",
        "공고제목": title or "제목 미상",
        "주요업무": duty,
        "자격요건": qualification,
        "우대사항": preferred,
        "마감일": deadline,
        "공고링크": job["detail_url"],
        "경력조건_목록": "신입/인턴 게시판",
        "본문_발췌": excerpt,
        "마감_표시": ITW_CLOSED in resp.text,
    }


def jobkorea_detail_full(job: dict):
    """잡코리아 상세 + 상세요강 iframe(GI_Read_Comt_Ifrm) 본문 발췌.
    서버 HTML에는 경력 연차·담당업무가 없는 경우가 많아 iframe 텍스트로 보완한다."""
    d = jobkorea_detail(job)
    if not d:
        return d
    try:
        resp = requests.get(f"https://www.jobkorea.co.kr/Recruit/GI_Read_Comt_Ifrm?Gno={job['rec_idx']}",
                            headers=HEADERS, timeout=15)
        text = BeautifulSoup(resp.text, "html.parser").get_text(" ", strip=True) if resp.ok else ""
    except requests.RequestException:
        text = ""
    d["상세요강_발췌"] = re.sub(r"\s+", " ", text)[:1500]
    if text and len(d.get("주요업무", "")) < 40:
        d["주요업무"] = "(상세요강 원문 발췌) " + d["상세요강_발췌"][:600]
    return d


def closed_reason(d: dict, today_iso: str) -> str:
    """이미 마감됐거나 지원할 수 없는 공고면 사유를 돌려준다 (2026-12-11). 수집 단계에서 바로 뺀다."""
    if d.pop("마감_표시", False):
        return "이미 마감/비공개 표시"
    dl = d.get("마감일", "")
    if DATE_RE.fullmatch(dl or "") and dl < today_iso:
        return f"마감일 지남({dl})"
    return ""


def collect_site(name, keywords, list_fn, detail_fn, pages, max_n, sheet_links, stats, rows):
    st = stats.setdefault(name, {"목록": 0, "중복(검색어간)": 0, "시트에_이미_있음": 0, "신입필터_제외": 0,
                                 "공고명_제외": 0, "상세_수집": 0, "경력_제외": 0, "최종_후보": 0})
    cands, seen = [], set()
    for kw in keywords:
        for page in range(1, pages + 1):
            try:
                listing = list_fn(kw, page)
            except requests.RequestException as e:
                print(f"  [{name}] '{kw}' {page}쪽 목록 실패: {e}")
                break
            time.sleep(REQUEST_DELAY)
            if not listing:
                break
            for j in listing:
                st["목록"] += 1
                if j["rec_idx"] in seen:
                    st["중복(검색어간)"] += 1
                    continue
                seen.add(j["rec_idx"])
                if j["detail_url"] in sheet_links:
                    st["시트에_이미_있음"] += 1
                    continue
                if not is_entry_ok(j.get("cond_text", "")):
                    st["신입필터_제외"] += 1
                    continue
                score, why = title_score(j.get("title", ""))
                if score < 0:
                    st["공고명_제외"] += 1
                    stats["제외_목록"].append(f"{name} | {j.get('company', '')} | {j.get('title', '')} | {why}")
                    continue
                j["_score"] = score
                cands.append(j)

    # 이력서와 가까운 공고명 우선(점수 높은 순, 같은 점수는 최신순 유지), 무신호 공고명은 일부만
    cands.sort(key=lambda j: -j["_score"])
    picked, neutral = [], 0
    for j in cands:
        if j["_score"] == 0:
            if neutral >= NEUTRAL_SLOTS:
                continue
            neutral += 1
        picked.append(j)
        if len(picked) >= max_n:
            break
    print(f"  [{name}] 목록 {st['목록']}건 → 후보 {len(cands)}건 → 상세 {len(picked)}건")

    for j in picked:
        try:
            d = detail_fn(j)
        except Exception as e:
            print(f"    [실패] {j['detail_url']}: {e}")
            d = None
        time.sleep(REQUEST_DELAY)
        if not d:
            continue
        st["상세_수집"] += 1
        why_closed = closed_reason(d, stats["date"])
        if why_closed:
            st["마감_제외"] = st.get("마감_제외", 0) + 1
            stats["제외_목록"].append(f"{name} | {d['회사명']} | {d['공고제목']} | {why_closed}")
            continue
        gap = detail_experience_gap(d)
        if gap:
            st["경력_제외"] += 1
            stats["제외_목록"].append(f"{name} | {d['회사명']} | {d['공고제목']} | {gap}")
            continue
        d["공고명점수"] = j["_score"]
        rows.append(d)
        st["최종_후보"] += 1
        print(f"    [OK] {d['회사명']} - {d['공고제목']}")


def main():
    p = date_arg_parser(__doc__)
    p.add_argument("--pages", type=int, default=2, help="검색어당 확인할 결과 쪽수 (기본 2)")
    p.add_argument("--max-per-site", type=int, default=20, help="사이트당 상세 수집 최대 건수 (기본 20)")
    args = p.parse_args()
    today = parse_day(args.date)
    ensure_dirs()

    snap = load_json(snapshot_path(today)) or load_json(latest_snapshot())
    sheet_links = {r[LINK] for r in pad_rows(snap[1:])} if snap else set()
    print(f"[시트] 기존 공고링크 {len(sheet_links)}건은 상세 수집 생략")

    stats = {"date": today.isoformat(), "제외_목록": []}
    rows = []

    print("[사람인]")
    collect_site("사람인", SARAMIN_KEYWORDS, saramin_list, saramin_detail,
                 args.pages, args.max_per_site, sheet_links, stats, rows)
    print("[잡코리아]")
    collect_site("잡코리아", JOBKOREA_KEYWORDS, jobkorea_list, jobkorea_detail_full,
                 args.pages, args.max_per_site, sheet_links, stats, rows)

    print("[인디스워크]")
    st = stats.setdefault("인디스워크", {"데이터_매칭": 0, "시트에_이미_있음": 0, "상세_수집": 0, "최종_후보": 0})
    try:
        for j in inthiswork_list():
            st["데이터_매칭"] += 1
            if j["detail_url"] in sheet_links:
                st["시트에_이미_있음"] += 1
                continue
            try:
                d = inthiswork_detail(j)
            except Exception as e:
                print(f"    [실패] {j['detail_url']}: {e}")
                d = None
            time.sleep(REQUEST_DELAY)
            why_closed = closed_reason(d, stats["date"]) if d else ""
            if why_closed:
                st["마감_제외"] = st.get("마감_제외", 0) + 1
                stats["제외_목록"].append(f"인디스워크 | {d['회사명']} | {d['공고제목']} | {why_closed}")
                d = None
            if d:
                st["상세_수집"] += 1
                st["최종_후보"] += 1
                rows.append(d)
                print(f"    [OK] {d['회사명']} - {d['공고제목']}")
    except requests.RequestException as e:
        print(f"  목록 요청 실패: {e}")

    # 사이트 간 같은 공고(회사명+공고명) 합치기 — 먼저 수집된 것을 남기고 나머지 링크는 기록
    merged, keyidx = [], {}
    for d in rows:
        key = (norm_company(d["회사명"], loose=True), norm_title(d["공고제목"]))
        if key in keyidx:
            merged[keyidx[key]].setdefault("중복_링크", []).append(d["공고링크"])
            stats["제외_목록"].append(f"{d['출처사이트']} | {d['회사명']} | {d['공고제목']} | 다른 사이트 동일 공고")
            continue
        keyidx[key] = len(merged)
        merged.append(d)
    stats["사이트간_중복_합침"] = len(rows) - len(merged)
    stats["최종_후보_합계"] = len(merged)

    save_json(raw_path(today), merged)
    save_json(stats_path(today), stats)
    print(f"\n최종 후보 {len(merged)}건 → {raw_path(today)}")
    for k, v in stats.items():
        if isinstance(v, dict):
            print(f"  {k}: {v}")
    print(f"  공고명/경력/중복 제외 {len(stats['제외_목록'])}건 (상세는 {stats_path(today).name})")


if __name__ == "__main__":
    main()
