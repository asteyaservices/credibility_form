"""The Score dashboard as a PDF (fpdf2): summary, must-have documents, score by area, how the score can
grow, and every action with what to do. Built from dashboard_logic's analysis, so the PDF says exactly
what the page says. No Streamlit import, so it can be tested on its own.
"""

from __future__ import annotations

from fpdf import FPDF

import dashboard_logic as D

BAND_FILL = {"high": (198, 239, 206), "mid": (255, 235, 156), "low": (255, 199, 206)}
BAND_BAR = {"high": (10, 172, 35), "mid": (251, 179, 21), "low": (220, 60, 61)}
INK, SOFT, MAIN, LINE = (29, 24, 54), (91, 87, 117), (59, 42, 155), (222, 219, 234)
NOTE = "This result is based only on what you entered. No document has been checked."


def _band(p: float) -> str:
    return "high" if p >= 90 else "mid" if p >= 75 else "low"


def _latin(text) -> str:
    """The built-in PDF fonts cover Latin-1 only: map common punctuation, replace anything else."""
    s = str(text).translate({0x2013: "-", 0x2014: "-", 0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"',
                             0x2026: "...", 0x20B9: "Rs ", 0x2022: "-", 0x00A0: " ", 0x2713: "", 0x2715: ""})
    return s.encode("latin-1", "replace").decode("latin-1")


class _PDF(FPDF):
    def __init__(self, title: str):
        super().__init__(format="A4")
        self.doc_title = title
        self.set_margins(16, 16, 16)
        self.set_auto_page_break(True, margin=18)
        self.set_title(_latin(title))
        self.set_author("Asteya Services")

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.set_text_color(*SOFT)
        self.cell(0, 5, _latin(f"{self.doc_title}  -  page {self.page_no()} of {{nb}}"), align="C")


def report_pdf(d: dict, org: str, form_name: str, submitted: str, tile_list: list[dict]) -> bytes:
    """d: dashboard_logic.analyse(...); submitted: the date as shown (23 Dec 2026)."""
    title = f"Score dashboard - {form_name}"
    pdf = _PDF(title)
    pdf.alias_nb_pages()
    pdf.add_page()
    w = pdf.epw

    def text(s, size=10, style="", color=INK, h=5.0, indent=0.0, width=None):
        pdf.set_font("Helvetica", style, size)
        pdf.set_text_color(*color)
        pdf.set_x(pdf.l_margin + indent)
        pdf.multi_cell(width or (w - indent), h, _latin(s), align="L", new_x="LMARGIN", new_y="NEXT")

    def heading(s, sub=""):
        if pdf.get_y() > pdf.page_break_trigger - 30:
            pdf.add_page()
        pdf.ln(5)
        text(s, 13, "B", INK, 7)
        if sub:
            text(sub, 9, "", SOFT, 4.6)
        pdf.set_draw_color(*LINE)
        pdf.line(pdf.l_margin, pdf.get_y() + 1, pdf.l_margin + w, pdf.get_y() + 1)
        pdf.ln(3)

    def need_room(mm: float) -> None:
        if pdf.get_y() > pdf.page_break_trigger - mm:
            pdf.add_page()

    # Title
    text("Score dashboard", 18, "B", INK, 8)
    text(f"{form_name}  -  {org}, submitted {submitted}", 10, "", SOFT)
    pdf.ln(4)

    # Summary: score, band, scale with 75 and 90, headline and lines
    n = d["score_shown"]
    band = d["band"] or _band(n)
    pdf.set_font("Helvetica", "B", 30)
    pdf.set_text_color(*INK)
    score = f"{D.num(n)}%"
    pdf.cell(pdf.get_string_width(score) + 4, 13, score)
    pdf.set_font("Helvetica", "B", 10)
    label = D.BAND_LABEL[band]
    pdf.set_fill_color(*BAND_FILL[band])
    pdf.cell(pdf.get_string_width(label) + 8, 8, label, fill=True, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    y = pdf.get_y()
    for start, end, colour in ((0, 75, BAND_FILL["low"]), (75, 90, BAND_FILL["mid"]), (90, 100, BAND_FILL["high"])):
        pdf.set_fill_color(*colour)
        pdf.rect(pdf.l_margin + w * start / 100, y, w * (end - start) / 100 - .4, 3.5, "F")
    pdf.set_fill_color(*INK)
    pdf.rect(pdf.l_margin + w * min(max(n, 0), 100) / 100 - .6, y - 1.5, 1.2, 6.5, "F")
    pdf.set_font("Helvetica", size=7)
    pdf.set_text_color(*SOFT)
    for mark in (75, 90):
        pdf.set_xy(pdf.l_margin + w * mark / 100 - 5, y + 5)
        pdf.cell(10, 3, str(mark), align="C")
    pdf.set_y(y + 11)
    text(D.headline(d), 13, "B", INK, 6.5)
    for k, v in D.summary_lines(d):
        y = pdf.get_y()
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(*MAIN)
        pdf.set_xy(pdf.l_margin, y)
        pdf.cell(26, 5, _latin(k))
        pdf.set_xy(pdf.l_margin + 26, y)
        text(v + ".", 9.5, "", INK, 5, 26)
    say = D.FIRST_LABEL if d["first"] else D.STATUS_LABEL
    pdf.ln(1)
    text("   ".join(f"{c} {say.get(k, k)}" for k, c in d["status_counts"].items()), 9, "", SOFT)

    # Tiles
    if d["first"]:
        heading("What a donor finds online")
    else:
        heading("Must-have documents", "Donors usually ask for these first. Check them even when the score is high.")
    for t in tile_list:
        need_room(10)
        y = pdf.get_y()
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(*INK)
        pdf.set_xy(pdf.l_margin, y)
        pdf.cell(64, 5, _latin(t["name"]))
        pdf.set_xy(pdf.l_margin + 66, y)
        text(t["note"], 9.5, "", SOFT, 5, 66)

    # Score by area
    heading("Score by area", "The thin lines mark 75% and 90%.")
    for c in d["areas"]:
        need_room(12)
        y = pdf.get_y()
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(*INK)
        pdf.set_xy(pdf.l_margin, y)
        pdf.cell(56, 6, _latin(c["name"]))
        bar_x, bar_w = pdf.l_margin + 58, 62
        pdf.set_fill_color(236, 234, 244)
        pdf.rect(bar_x, y + 1.6, bar_w, 2.8, "F")
        if c["percent"] is not None:
            pdf.set_fill_color(*BAND_BAR[_band(c["percent"])])
            pdf.rect(bar_x, y + 1.6, bar_w * c["percent"] / 100, 2.8, "F")
            pdf.set_draw_color(107, 103, 133)
            for mark in (75, 90):
                pdf.line(bar_x + bar_w * mark / 100, y + 0.8, bar_x + bar_w * mark / 100, y + 5.2)
        pdf.set_font("Helvetica", size=9.5)
        pdf.set_xy(bar_x + bar_w + 3, y)
        shown = "Not applicable" if c["percent"] is None else f"{D.num(c['percent'])}%   {c['in_place']} of {c['applicable']}"
        pdf.cell(0, 6, _latin(shown), new_x="LMARGIN", new_y="NEXT")
        if c["missing"]:
            text(f"Missing: {D.some(c['missing'], 3)}.", 8.5, "", SOFT, 4.4, 0)
        pdf.ln(1)

    # How the score can grow
    if d["growth"]:
        heading("How the score can grow", "Points added when each group of actions is done, in this order.")
        text(f"Today: {D.num(d['score'])}%", 9.5, "B")
        for g in d["growth"]:
            extra = f", {D.plural(g['follow_ons'], 'follow-on')}" if g["follow_ons"] else ""
            text(f"{g['label']} ({D.plural(g['actions'], 'action')}{extra}): {D.num(g['to'])}%  (+{D.num(g['added'])})", 9.5)

    # Action plan: every action
    if d["actions"]:
        names = {c["id"]: c["name"] for c in d["areas"]}
        heading("Action plan", f"{D.plural(len(d['actions']), 'action')}, most important first.")
        for i, a in enumerate(d["actions"], 1):
            need_room(26)
            text(f"{i}. {a['finding']}", 10, "B", INK, 5)
            meta = names[a["area"]] + ("" if d["first"] else f"  -  {a['type']}") + f"  -  Score gain +{D.num(a['own'])}"
            if a["extra"] > .05:
                meta += f" (+{D.num(a['extra'])} more from follow-ons)"
            text(meta, 8.5, "", SOFT, 4.4, 4)
            text(f"What to do: {a['todo']}", 9.5, "", INK, 4.8, 4)
            if a["follow_ons"]:
                text(f"Then: {D.join_names(a['follow_on_names'])}.", 9, "", SOFT, 4.6, 4)
            pdf.ln(2)

    pdf.ln(3)
    text(NOTE, 8.5, "I", SOFT)
    return bytes(pdf.output())
