"""The Score dashboard as a PDF (fpdf2), one form at a time or all submitted forms combined.

One form: summary, must-have documents, score by area, how the score can grow, and every action with what
to do. Combined: an overview of every submitted form, then the First look (online presence) and the
fullest diagnostic submitted (organisation), with nothing listed twice. Built from dashboard_logic's
analysis, so the PDF says exactly what the page says. No Streamlit import, so it can be tested on its own.
"""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

import dashboard_logic as D

# Brand: the same lotus and colours as the app's header logo (assets/asteya_logo.svg).
LOTUS = Path(__file__).resolve().parent / "assets" / "asteya_lotus.png"
COMPANY = "Asteya Services"
LEGAL_NAME = "Asteya Services Pvt Ltd"
CONTACT = "contact@asteyaservices.com"  # as in the v1.8 preview
MISSION = "Our mission: Build a Credible and Effective Social Sector."
PRODUCT = "NGO CREDIBILITY ASSESSMENT"
TAGLINE = "Organisational and technology partner for the social sector"  # from asteyaservices.com
WEBSITE, WEBSITE_URL = "asteyaservices.com", "https://asteyaservices.com/"
NAVY, MAGENTA = (28, 26, 58), (182, 10, 127)

BAND_FILL = {"high": (198, 239, 206), "mid": (255, 235, 156), "low": (255, 199, 206)}
BAND_BAR = {"high": (10, 172, 35), "mid": (251, 179, 21), "low": (220, 60, 61)}
INK, SOFT, MAIN, LINE = (29, 24, 54), (91, 87, 117), (59, 42, 155), (222, 219, 234)
NOTE = "This result is based only on what you entered. No document has been checked."
NOTE_GUIDED = "This result is based on what you entered and the documents you uploaded for Asteya to check."
NOTE_MIXED = ("The Expert-Guided Assessment is based on what you entered and the documents you uploaded for Asteya "
              "to check. The other assessments are based only on what you entered.")

# What each form looks at, for the combined overview (the question count is added from the result).
COVERS = {"first": "Website and social media", "quick": "Key documents and systems",
          "detailed": "Full organisational review", "guided": "Documents checked"}
SHORT = {"guided": "Expert-Guided"}  # the overview table's first column is narrow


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
        self.set_margins(16, 30, 16)  # top margin leaves room for the brand header
        self.set_auto_page_break(True, margin=22)
        self.set_title(_latin(title))
        self.set_author(COMPANY)
        self.set_creator(f"{COMPANY} - {WEBSITE}")

    def header(self) -> None:
        """Lotus, company name and product line at left, website at right, a thin rule below."""
        x, y = self.l_margin, 10
        if LOTUS.exists():
            self.image(str(LOTUS), x=x, y=y - 1, h=12)
        tx = x + 15
        self.set_xy(tx, y)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(*NAVY)
        self.cell(0, 6, COMPANY)
        self.set_xy(tx, y + 6)
        self.set_font("Helvetica", "B", 7)
        self.set_text_color(*MAGENTA)
        self.cell(0, 4, PRODUCT)
        self.set_xy(self.l_margin, y + 2)
        self.set_font("Helvetica", "", 9)
        self.set_text_color(*MAIN)
        self.cell(self.epw, 6, WEBSITE, align="R", link=WEBSITE_URL)
        self.set_draw_color(*LINE)
        self.line(self.l_margin, y + 14, self.w - self.r_margin, y + 14)
        self.set_xy(self.l_margin, self.t_margin)

    def footer(self) -> None:
        self.set_draw_color(*LINE)
        self.line(self.l_margin, self.h - 17, self.w - self.r_margin, self.h - 17)
        self.set_y(-15)
        self.set_font("Helvetica", "B", 8)
        self.set_text_color(*NAVY)
        self.cell(0, 4, _latin(f"{LEGAL_NAME}  -  {TAGLINE}  -  {WEBSITE}"), align="C", link=WEBSITE_URL,
                  new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", size=7.5)
        self.set_text_color(*SOFT)
        self.cell(0, 4, _latin(f"{self.doc_title}  -  page {self.page_no()} of {{nb}}"), align="C")


class _Writer:
    """A started PDF plus the small text helpers every section uses."""

    def __init__(self, title: str):
        self.pdf = _PDF(title)  # looked up at call time, so tests can swap in an uncompressed _PDF
        self.pdf.alias_nb_pages()
        self.pdf.add_page()
        self.w = self.pdf.epw

    def text(self, s, size=10, style="", color=INK, h=5.0, indent=0.0, width=None) -> None:
        pdf = self.pdf
        pdf.set_font("Helvetica", style, size)
        pdf.set_text_color(*color)
        pdf.set_x(pdf.l_margin + indent)
        pdf.multi_cell(width or (self.w - indent), h, _latin(s), align="L", new_x="LMARGIN", new_y="NEXT")

    def need_room(self, mm: float) -> None:
        if self.pdf.get_y() > self.pdf.page_break_trigger - mm:
            self.pdf.add_page()

    def title(self, big: str, sub: str) -> None:
        self.text(big, 18, "B", INK, 8)
        self.text(sub, 10, "", SOFT)
        self.pdf.ln(4)

    def heading(self, s: str, sub: str = "") -> None:
        pdf = self.pdf
        self.need_room(30)
        pdf.ln(5)
        self.text(s, 13, "B", INK, 7)
        if sub:
            self.text(sub, 9, "", SOFT, 4.6)
        pdf.set_draw_color(*LINE)
        pdf.line(pdf.l_margin, pdf.get_y() + 1, pdf.l_margin + self.w, pdf.get_y() + 1)
        pdf.ln(3)

    def labelled(self, label: str, value: str, label_w: float, label_color=INK, value_color=SOFT,
                 size: float = 9.5) -> None:
        """A bold label with its value to the right (the value may wrap)."""
        pdf = self.pdf
        y = pdf.get_y()
        pdf.set_font("Helvetica", "B", size)
        pdf.set_text_color(*label_color)
        pdf.set_xy(pdf.l_margin, y)
        pdf.cell(label_w - 2, 5, _latin(label))
        pdf.set_xy(pdf.l_margin + label_w, y)
        self.text(value, size, "", value_color, 5, label_w)

    def bytes(self) -> bytes:
        return bytes(self.pdf.output())


# ---------- Sections (shared by the single and the combined report) ----------

def _score_block(r: _Writer, d: dict) -> None:
    """Score with its band, the scale with 75 and 90, the headline, summary lines and status counts."""
    pdf, w = r.pdf, r.w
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
    r.text(D.headline(d), 13, "B", INK, 6.5)
    for k, v in D.summary_lines(d):
        r.labelled(k, v + ".", 26, MAIN, INK)
    say = D.FIRST_LABEL if d["first"] else D.STATUS_LABEL
    pdf.ln(1)
    r.text("   ".join(f"{c} {say.get(k, k)}" for k, c in d["status_counts"].items()), 9, "", SOFT)


def _tiles(r: _Writer, d: dict, tile_list: list[dict]) -> None:
    if d["first"]:
        r.heading("What a donor finds online")
    else:
        r.heading("Must-have documents", "Donors usually ask for these first. Check them even when the score is high.")
    for t in tile_list:
        r.need_room(10)
        r.labelled(t["name"], t["note"], 66)


def _areas(r: _Writer, d: dict) -> None:
    pdf = r.pdf
    r.heading(f"Score by {D.area_word(d)}", "The thin lines mark 75% and 90%.")
    for c in d["areas"]:
        r.need_room(12)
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
            r.text(f"Missing: {D.some(c['missing'], 3)}.", 8.5, "", SOFT, 4.4, 0)
        pdf.ln(1)


def _growth(r: _Writer, d: dict) -> None:
    if not d["growth"]:
        return
    r.heading("How the score can grow", "Points added when each group of actions is done, in this order.")
    r.text(f"Today: {D.num(d['score_shown'])}%", 9.5, "B")
    for g in d["growth"]:
        extra = f", {D.plural(g['follow_ons'], 'follow-on')}" if g["follow_ons"] else ""
        r.text(f"{g['label']} ({D.plural(g['actions'], 'action')}{extra}): {D.num(g['to'])}%  (+{D.num(g['added'])})", 9.5)


def _actions(r: _Writer, d: dict) -> None:
    if not d["actions"]:
        return
    names = {c["id"]: c["name"] for c in d["areas"]}
    r.heading("Action plan", f"{D.plural(len(d['actions']), 'action')}, most important first.")
    for i, a in enumerate(d["actions"], 1):
        r.need_room(26)
        r.text(f"{i}. {a['finding']}", 10, "B", INK, 5)
        meta = names[a["area"]] + ("" if d["first"] else f"  -  {a['type']}") + f"  -  Score gain +{D.num(a['own'])}"
        if a["extra"] > .05:
            meta += f" (+{D.num(a['extra'])} more from follow-ons)"
        r.text(meta, 8.5, "", SOFT, 4.4, 4)
        r.text(f"What to do: {a['todo']}", 9.5, "", INK, 4.8, 4)
        if a["follow_ons"]:
            r.text(f"Then: {D.join_names(a['follow_on_names'])}.", 9, "", SOFT, 4.6, 4)
        r.pdf.ln(2)


def _dashboard(r: _Writer, d: dict, tile_list: list[dict]) -> None:
    """Everything one form's dashboard shows, in page order."""
    _score_block(r, d)
    _tiles(r, d, tile_list)
    _areas(r, d)
    _growth(r, d)
    _actions(r, d)


def _closing(r: _Writer, note: str = NOTE) -> None:
    """The note once, then About Asteya Services in a tinted box that never splits across pages."""
    pdf, w = r.pdf, r.w
    pdf.ln(3)
    r.text(note, 8.5, "I", SOFT)
    r.need_room(48)
    pdf.ln(6)
    top, height = pdf.get_y(), 40 if note == NOTE else 35  # the pitch line is longer than the expert line
    pdf.set_fill_color(244, 242, 250)
    pdf.rect(pdf.l_margin, top, w, height, "F")
    pdf.set_fill_color(*MAGENTA)
    pdf.rect(pdf.l_margin, top, 1.4, height, "F")
    pdf.set_y(top + 4)
    r.text(f"About {LEGAL_NAME}", 11, "B", NAVY, 6, 6, w - 12)
    r.text(f"{TAGLINE}. {MISSION}", 9.5, "", INK, 5, 6, w - 12)
    if note == NOTE:  # no pitch to an NGO already working with an Asteya expert
        r.text("Want an expert to help close these gaps or check your documents? Ask about the Expert-Guided "
               "Assessment: an Asteya expert works through the assessment with you and helps you close the gaps "
               "over a one-year plan.", 9.5, "", INK, 5, 6, w - 12)
    else:
        r.text("Your Asteya expert works with you through the year to close the gaps in this report.",
               9.5, "", INK, 5, 6, w - 12)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(*MAIN)
    pdf.set_x(pdf.l_margin + 6)
    pdf.cell(pdf.get_string_width(WEBSITE) + 2, 6, WEBSITE, link=WEBSITE_URL)
    pdf.set_text_color(*SOFT)
    pdf.cell(6, 6, "-")
    pdf.set_text_color(*MAIN)
    pdf.cell(0, 6, CONTACT, link=f"mailto:{CONTACT}")


# ---------- One form ----------

def report_pdf(d: dict, org: str, form_name: str, submitted: str, tile_list: list[dict],
               documents_checked: bool = False) -> bytes:
    """d: dashboard_logic.analyse(...); submitted: the date as shown (23 Dec 2026);
    documents_checked: True for the Expert-Guided Assessment."""
    r = _Writer(f"Score dashboard - {form_name}")
    r.title("Score dashboard", f"{form_name}  -  {org}, submitted {submitted}")
    _dashboard(r, d, tile_list)
    _closing(r, NOTE_GUIDED if documents_checked else NOTE)
    return r.bytes()


# ---------- All submitted forms, combined ----------

def answers_that_differ(other: dict, main: dict) -> list[dict]:
    """Questions in both assessments whose status differs (e.g. the Quick diagnostic's questions are all in
    the Detailed diagnostic). Each: {id, name, other, main} with the two statuses."""
    out = []
    for qid, s in other["status"].items():
        m = main["status"].get(qid)
        if m is not None and m != s:
            out.append({"id": qid, "name": other["items"][qid]["short_name"], "other": s, "main": m})
    return out


def _overview(r: _Writer, parts: dict) -> None:
    """One row per submitted form: what it covers, when, score (tinted by band) and number of actions."""
    pdf = r.pdf
    cols = [("Assessment", 40), ("What it covers", 66), ("Submitted", 28), ("Score", 22), ("Actions", 0)]
    cols[-1] = ("Actions", r.w - sum(c[1] for c in cols[:-1]))
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(*SOFT)
    for name, cw in cols:
        pdf.cell(cw, 6, name, border="B")
    pdf.ln(6)
    pdf.set_draw_color(*LINE)
    for form, p in parts.items():
        d = p["d"]
        band = d["band"] or _band(d["score_shown"])
        pdf.set_text_color(*INK)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.cell(cols[0][1], 8, _latin(SHORT.get(form, p["name"])), border="B")
        pdf.set_font("Helvetica", "", 9.5)
        pdf.cell(cols[1][1], 8, _latin(f"{COVERS[form]}, {len(d['questions'])} questions"), border="B")
        pdf.cell(cols[2][1], 8, _latin(p["submitted"]), border="B")
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_fill_color(*BAND_FILL[band])
        pdf.cell(cols[3][1], 8, f"{D.num(d['score_shown'])}%", border="B", fill=True, align="C")
        pdf.set_font("Helvetica", "", 9.5)
        pdf.cell(cols[4][1], 8, str(len(d["actions"])), border="B", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    r.text("Score colours: red below 75%, yellow 75% to 89.9%, green 90% and above.", 8.5, "", SOFT, 4.4)


def _part(r: _Writer, number: int, title: str, sub: str) -> None:
    """A part starts on its own page with a magenta marker and a large title."""
    pdf = r.pdf
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(*MAGENTA)
    pdf.cell(0, 5, f"PART {number}", new_x="LMARGIN", new_y="NEXT")
    r.title(title, sub)


def combined_pdf(org: str, parts: dict) -> bytes:
    """parts: {form: {"d": analyse(...), "name": "Quick diagnostic", "submitted": "23 Dec 2026",
    "tiles": tiles(...)}} for every submitted form.

    Nothing is listed twice: the First look (online presence) and the diagnostics (the organisation) ask
    different questions, so each gets its own part. Every Quick diagnostic question is also in the Detailed
    diagnostic, and the Expert-Guided Assessment asks the Detailed questions with documents checked, so the
    most complete one (Expert-Guided, else Detailed, else Quick) is shown in full and the others only where
    their answers differ."""
    order = [k for k in ("first", "quick", "detailed", "guided") if k in parts]
    parts = {k: parts[k] for k in order}
    # The organisation part: the most complete diagnostic. Expert-Guided has the documents checked.
    main = next((k for k in ("guided", "detailed", "quick") if k in parts), None)
    others = [k for k in ("detailed", "quick") if k in parts and k != main]  # shown only where they differ

    r = _Writer("Combined report")
    r.title("Combined report", f"{org}  -  {len(parts)} assessment{'s' if len(parts) != 1 else ''}")
    _overview(r, parts)

    reading = ["Each assessment looks at something different, so the scores are not added together."]
    if "first" in parts:
        reading.append(f"Part 1 is the {parts['first']['name']}: what a donor finds about you online.")
    if main:
        n = 2 if "first" in parts else 1
        reading.append(f"Part {n} is the {parts[main]['name']}: how the organisation itself is run.")
    if others:
        names = " and the ".join(parts[k]["name"] for k in others)
        reading.append(f"All questions of the {names} are also in the {parts[main]['name']}, so their gaps are "
                       "not listed again. Only the answers that differ are shown.")
    r.heading("How to read this report")
    for line in reading:
        r.text(line, 9.5, "", INK, 5)

    n = 0
    if "first" in parts:
        n += 1
        p = parts["first"]
        _part(r, n, "Online presence", f"{p['name']}  -  submitted {p['submitted']}")
        _dashboard(r, p["d"], p["tiles"])
    if main:
        n += 1
        p = parts[main]
        _part(r, n, "Organisation", f"{p['name']}  -  submitted {p['submitted']}")
        _dashboard(r, p["d"], p["tiles"])
        for k in others:
            q = parts[k]
            diff = answers_that_differ(q["d"], p["d"])
            r.need_room(min(34 + 7 * len(diff), 120))  # keep a short table together with its heading
            r.heading(f"Where the {q['name']} differs",
                      f"{q['name']} submitted {q['submitted']} ({D.num(q['d']['score_shown'])}%). "
                      f"The {p['name']}'s answers are the ones used above.")
            if not diff:
                r.text(f"All {len(q['d']['status'])} {q['name']} answers match the {p['name']}.", 9.5)
                continue
            pdf = r.pdf
            pdf.set_font("Helvetica", "B", 8.5)
            pdf.set_text_color(*SOFT)
            for name, cw in (("Question", 78), (SHORT.get(k, q["name"]), 50), (SHORT.get(main, p["name"]), 0)):
                pdf.cell(cw, 6, _latin(name), border="B", new_x="RIGHT" if cw else "LMARGIN",
                         new_y="TOP" if cw else "NEXT")
            pdf.set_draw_color(*LINE)
            for x in diff:
                r.need_room(8)
                pdf.set_text_color(*INK)
                pdf.set_font("Helvetica", "B", 9)
                pdf.cell(78, 7, _latin(x["name"]), border="B")
                pdf.set_font("Helvetica", "", 9)
                pdf.cell(50, 7, _latin(D.STATUS_LABEL.get(x["other"], x["other"])), border="B")
                pdf.cell(0, 7, _latin(D.STATUS_LABEL.get(x["main"], x["main"])), border="B",
                         new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
            r.text("Update whichever answer is out of date, so the assessments agree.", 8.5, "", SOFT, 4.4)

    note = NOTE if "guided" not in parts else NOTE_GUIDED if len(parts) == 1 else NOTE_MIXED
    _closing(r, note)
    return r.bytes()
