# -*- coding: utf-8 -*-
"""
JS 렌더링이 필요한 페이지(인디스워크 본문 잘림, 회사 자체 채용 시스템 등)를
실제 브라우저로 열어서 완성된 텍스트를 가져오는 보조 스크립트.

CLAUDE.md 방침: 사람인·잡코리아처럼 이미 requests+BeautifulSoup으로 잘 되는
사이트에는 쓰지 않는다. 다음 경우에만 사용한다.
  - inthiswork.com 본문이 WebFetch로 잘려서 마감/담당업무 확인이 안 될 때
  - 자바스크립트로 목록을 그리는 회사 자체 채용 페이지(JS SPA) 확인할 때
  - "실제로 마감됐는지" 개별 공고 재확인할 때

사용법:
  python fetch_rendered.py <URL>                 # 본문 텍스트 전체 출력
  python fetch_rendered.py <URL> --selector "h4"  # 특정 셀렉터만 출력
"""
import sys
from playwright.sync_api import sync_playwright


def fetch_rendered_text(url: str, selector: str | None = None, timeout_ms: int = 20000) -> str:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            page.goto(url, wait_until="networkidle", timeout=timeout_ms)
        except Exception:
            # 네트워크가 계속 바쁜 SPA도 있어서 domcontentloaded로 한 번 더 시도
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        if selector:
            el = page.query_selector(selector)
            text = el.inner_text() if el else ""
        else:
            text = page.inner_text("body")
        browser.close()
        return text


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("사용법: python fetch_rendered.py <URL> [--selector CSS셀렉터]")
        sys.exit(1)
    url = sys.argv[1]
    selector = None
    if "--selector" in sys.argv:
        selector = sys.argv[sys.argv.index("--selector") + 1]
    print(fetch_rendered_text(url, selector))
