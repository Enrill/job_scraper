"""이력서/자기소개서 HTML(work/날짜/회사/ 의 템플릿 구조) → Word(.docx) 변환.

사용법:
    python scripts/resume_docx.py <입력.html> [출력.docx]
최종 제출용 PDF는 사용자가 Word에서 고친 뒤:
    powershell -File scripts/office_convert.ps1 docx2pdf <입력.docx> <출력.pdf>

지원 구조: table.idt(신상, 사진 td.ph), h2(.brk → 쪽 나눔), h3, p/p.intro,
table.sk(기술 표), table(프로젝트 .pj 안), ul / ul.c2(2단 목록), li.na(회색)
"""
import pathlib
import sys

from bs4 import BeautifulSoup, NavigableString, Tag
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

FONT = "맑은 고딕"
BLUE = RGBColor(0x2E, 0x75, 0xB6)
GRAY = RGBColor(0x66, 0x66, 0x66)
LABEL_FILL = "E9EEF7"
BORDER = "D9D9D9"
CONTENT_W = Mm(210 - 36)


def set_font(run, size=None, bold=None, color=None, italic=None):
    run.font.name = FONT
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT)
    if size: run.font.size = Pt(size)
    if bold is not None: run.bold = bold
    if italic is not None: run.italic = italic
    if color is not None: run.font.color.rgb = color


def shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), fill)
    tcPr.append(sh)


def borders(table, color=BORDER, size=4):
    tblPr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single" if color else "nil")
        e.set(qn("w:sz"), str(size)); e.set(qn("w:color"), color or "auto")
        b.append(e)
    tblPr.append(b)


def no_split(row):
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:cantSplit"))


def para_fmt(p, before=0, after=0, line=1.25, align=None, keep=False):
    f = p.paragraph_format
    f.space_before = Pt(before); f.space_after = Pt(after); f.line_spacing = line
    if align is not None: p.alignment = align
    if keep: f.keep_with_next = True


def add_inline(p, node, size, color=None, bold=False):
    """node 안의 텍스트·<b>·<a>·<br>·<span>을 run으로 추가."""
    for ch in node.children:
        if isinstance(ch, NavigableString):
            t = str(ch).replace("\n", " ")
            if t.strip() or t == " ":
                set_font(p.add_run(t), size, bold, color)
        elif isinstance(ch, Tag):
            if ch.name == "br":
                p.add_run().add_break()
            elif ch.name in ("b", "strong"):
                add_inline(p, ch, size, color, True)
            elif ch.name == "a":
                add_inline(p, ch, size, BLUE, bold)
            elif ch.name == "img":
                continue
            else:
                add_inline(p, ch, size, color, bold)


def cell_text(cell, node, size=8.8, align=None, bold=False, color=None):
    p = cell.paragraphs[0]
    para_fmt(p, line=1.2, align=align)
    add_inline(p, node, size, color, bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def id_table(doc, tbl, base):
    rows = tbl.find_all("tr")
    t = doc.add_table(rows=len(rows), cols=3)
    borders(t, "999999")
    t.autofit = False
    widths = [Mm(40), (CONTENT_W - Mm(40)) / 2, (CONTENT_W - Mm(40)) / 2]
    for r in t.rows:
        for i, c in enumerate(r.cells): c.width = widths[i]
    photo = tbl.select_one("td.ph img")
    if photo:
        ph = t.cell(0, 0).merge(t.cell(len(rows) - 1, 0))
        p = ph.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        # 사진을 HTML과 같은 7:9 비율로 가운데 자르고, DPI 정보가 없는 JPEG도 읽히게 다시 저장
        from io import BytesIO
        from PIL import Image
        im = Image.open(base / photo["src"]).convert("RGB")
        w, h = im.size; tw = min(w, h * 7 // 9); th = tw * 9 // 7
        im = im.crop(((w - tw) // 2, (h - th) // 2, (w + tw) // 2, (h - th) // 2 + th))
        buf = BytesIO(); im.save(buf, "JPEG", quality=92, dpi=(96, 96)); buf.seek(0)
        p.add_run().add_picture(buf, width=Mm(33))
        ph.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    for ri, tr in enumerate(rows):
        tds = [td for td in tr.find_all("td", recursive=False) if "ph" not in (td.get("class") or [])]
        col = 1
        for td in tds:
            span = int(td.get("colspan", 1))
            cell = t.cell(ri, col) if span == 1 else t.cell(ri, col).merge(t.cell(ri, col + span - 1))
            if "nm" in (td.get("class") or []):
                p = cell.paragraphs[0]; para_fmt(p)
                set_font(p.add_run(td.find(string=True, recursive=False).strip()), 18, True)
            else:
                p = cell.paragraphs[0]; para_fmt(p, line=1.15)
                for ch in td.children:
                    if isinstance(ch, Tag) and ch.name == "b":
                        set_font(p.add_run(ch.get_text() + "  "), 9, True, GRAY)
                    elif isinstance(ch, Tag) and ch.name == "br":
                        p.add_run().add_break()
                    elif isinstance(ch, Tag):
                        add_inline(p, ch, 9, BLUE if ch.name == "a" else None)
                    else:
                        t_ = str(ch).replace("\xa0", "").strip()
                        if t_: set_font(p.add_run(t_), 9)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            col += span


def label_table(doc, tbl, first_w, header=False):
    rows = tbl.find_all("tr")
    t = doc.add_table(rows=len(rows), cols=2)
    borders(t)
    t.autofit = False
    for ri, tr in enumerate(rows):
        r = t.rows[ri]; no_split(r)
        r.cells[0].width = first_w; r.cells[1].width = CONTENT_W - first_w
        cells = tr.find_all(["td", "th"], recursive=False)
        if header and tr.find("th"):
            for i, th in enumerate(cells):
                shade(r.cells[i], "2E75B6")
                cell_text(r.cells[i], th, 9, WD_ALIGN_PARAGRAPH.CENTER, False, RGBColor(255, 255, 255))
            continue
        shade(r.cells[0], LABEL_FILL)
        cell_text(r.cells[0], cells[0], 8.8, WD_ALIGN_PARAGRAPH.CENTER, True)
        cell_text(r.cells[1], cells[1], 8.8)
        if not header:  # 프로젝트 표는 한 덩어리로 유지
            for c in r.cells:
                for p in c.paragraphs: p.paragraph_format.keep_with_next = ri < len(rows) - 1
    return t


def bullets(doc, ul):
    items = ul.find_all("li", recursive=False)
    if "c2" in (ul.get("class") or []):
        half = (len(items) + 1) // 2
        t = doc.add_table(rows=half, cols=2)
        borders(t, None)
        for i, li in enumerate(items):
            c = t.cell(i % half, i // half)
            p = c.paragraphs[0]; para_fmt(p, after=2)
            set_font(p.add_run("•  "), 9); add_inline(p, li, 9)
        return
    for li in items:
        p = doc.add_paragraph(); para_fmt(p, after=2)
        p.paragraph_format.left_indent = Mm(5); p.paragraph_format.first_line_indent = Mm(-3.5)
        color = RGBColor(0x88, 0x88, 0x88) if "na" in (li.get("class") or []) else None
        set_font(p.add_run("•  "), 9, color=color); add_inline(p, li, 9, color)


def convert(src: pathlib.Path, out: pathlib.Path):
    soup = BeautifulSoup(src.read_text(encoding="utf-8"), "html.parser")
    root = soup.find(id="doc") or soup.body
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.top_margin, sec.bottom_margin = Mm(18), Mm(16)
    sec.left_margin = sec.right_margin = Mm(18)
    st = doc.styles["Normal"]; st.font.name = FONT; st.font.size = Pt(9.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    doc.paragraphs[0]._element.getparent().remove(doc.paragraphs[0]._element) if doc.paragraphs else None

    def walk(nodes):
        for el in nodes:
            if not isinstance(el, Tag):
                continue
            cls = el.get("class") or []
            if el.name == "div":
                walk(el.children)
            elif el.name == "table" and "idt" in cls:
                id_table(doc, el, src.parent)
            elif el.name == "table" and "sk" in cls:
                label_table(doc, el, Mm(42), header=True)
            elif el.name == "table":
                label_table(doc, el, Mm(38))
            elif el.name == "h2":
                p = doc.add_paragraph(); para_fmt(p, 14, 6, keep=True)
                if "brk" in cls: p.paragraph_format.page_break_before = True
                for ch in el.children:
                    if isinstance(ch, Tag) and ch.name == "small":
                        set_font(p.add_run("  " + ch.get_text()), 8, False, GRAY, True)
                    else:
                        set_font(p.add_run(ch.get_text() if isinstance(ch, Tag) else str(ch)), 14, True, BLUE)
            elif el.name == "h3":
                p = doc.add_paragraph(); para_fmt(p, 10, 4, keep=True)
                set_font(p.add_run(el.get_text(" ", strip=True)), 11, True, BLUE)
            elif el.name == "p":
                p = doc.add_paragraph()
                intro = "intro" in cls
                para_fmt(p, 0, 6, 1.5 if intro else 1.4, WD_ALIGN_PARAGRAPH.JUSTIFY)
                add_inline(p, el, 10 if intro else 9.5)
            elif el.name == "ul":
                bullets(doc, el)

    walk(root.children)
    doc.core_properties.author = ""
    doc.save(out)
    print("saved", out)


if __name__ == "__main__":
    src = pathlib.Path(sys.argv[1]).resolve()
    out = pathlib.Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else src.with_suffix(".docx")
    convert(src, out)
