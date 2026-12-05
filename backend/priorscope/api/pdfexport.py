"""PDF export of a finished report (reportlab, BSD). Built-in fonts only, so characters outside
Western European text are replaced with '?'. Markdown export keeps the original characters."""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..pipeline.novelty import expansion_line


def _t(x) -> str:
    s = str(x if x is not None else "")
    return escape(s.encode("cp1252", "replace").decode("cp1252"))


def report_pdf(rid: int, res: dict, repro: dict) -> bytes:
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=10, leading=14)
    small = ParagraphStyle("s", parent=body, fontSize=8.5, leading=11, textColor=colors.HexColor("#444444"))
    quote = ParagraphStyle("q", parent=body, fontName="Helvetica-Oblique", leftIndent=10, borderPadding=3,
                           textColor=colors.HexColor("#222222"))
    h1, h2, h3 = ss["Title"], ss["Heading2"], ss["Heading3"]
    c = res["confidence"]
    f = [Paragraph(f"Novelty report {rid}", h1), Paragraph(f"<b>{_t(res['statement'])}</b>", body),
         Paragraph(f"Confidence: <b>{_t(c['level'])}</b>" + (f" ({_t('; '.join(c['reasons']))})" if c["reasons"] else ""), body),
         Paragraph("Claims", h2)]
    rows = [[Paragraph("<b>Claim</b>", small), Paragraph("<b>Kind</b>", small), Paragraph("<b>Overlap</b>", small)]]
    rows += [[Paragraph(f"{_t(k['id'])}: {_t(k['text'])}", small), Paragraph(_t(k["kind"]), small),
              Paragraph(_t(k["overlap"]), small)] for k in res["claims"]]
    t = Table(rows, colWidths=[120 * mm, 25 * mm, 20 * mm], repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee"))]))
    f += [t, Paragraph("Closest papers", h2)]
    shown = 0
    for x in res["papers"][:10]:
        if x["weight"] <= 0:
            continue
        shown += 1
        f += [Paragraph(f"{_t(x['title'])} ({_t(x['year'])})", h3),
              Paragraph(f"{_t(', '.join(x['authors']))}<br/>{_t(x['url'])}", small)]
        for j in x["judgements"]:
            if j["label"] in ("anticipates", "partial", "related") and j["quote_verified"]:
                f.append(Paragraph(f"{_t(j['claim_id'])}: <b>{_t(j['label'])}</b> (verified in {_t(j['basis'])})", body))
                f.append(Paragraph(f"&ldquo;{_t(j['quote'])}&rdquo;", quote))
    if not shown:
        f.append(Paragraph("No paper with a verified overlapping quote was found.", body))
    f += [Paragraph("What was searched", h2),
          Paragraph(f"Sources: {_t(', '.join(repro.get('sources', [])))}.<br/>Queries: {_t('; '.join(res['queries']))}.", body),
          Paragraph(_t(expansion_line(res)), body),
          Paragraph(f"Model quotes dropped because they failed verification: {_t(res['dropped_quotes'])}.", body),
          Paragraph("Reproducibility", h2),
          Paragraph(_t(f"model {repro.get('model', {}).get('model_configured')}; prompts hash {repro.get('prompts_hash')}; "
                       f"run at {repro.get('run_at')}; config {repro.get('config')}"), small)]
    if res.get("suggestions"):
        s = res["suggestions"]
        f.append(Paragraph("Suggestions (model-written, not verified)", h2))
        f += [Paragraph(f"&bull; {_t(d['idea'])}: {_t(d['why'])}", body) for d in s["differentiators"]]
        f.append(Paragraph(f"First experiment: {_t(s['first_experiment'])}", body))
    f += [Spacer(1, 8), Paragraph("This report is evidence, not proof of novelty. Characters outside Western European "
                                  "text are shown as '?' in this PDF.", small)]

    def footer(canvas, doc):
        canvas.saveState(); canvas.setFont("Helvetica", 8)
        canvas.drawString(18 * mm, 10 * mm, f"Priorscope report {rid}"); canvas.drawRightString(192 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                      title=f"Priorscope report {rid}", author="Priorscope").build(f, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


_HTML_CSS = ("body{font:16px/1.55 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#0f172a;background:#f5f7fa}"
             "h1,h2,h3{line-height:1.2}.stmt{font-size:1.15rem;font-weight:600}"
             "blockquote{margin:.4rem 0;padding:.4rem .8rem;background:#d5f5f0;border-left:4px solid #14b8a6}"
             ".s{color:#555;font-size:.9rem}.paper{background:#fff;border:1px solid #d5dce5;border-radius:10px;padding:.8rem 1rem;margin:.8rem 0}"
             "footer{margin-top:2rem;color:#555;font-size:.85rem}")


def report_html(rid: int, res: dict, repro: dict) -> bytes:
    """One self-contained page (no scripts, no network) that can be emailed or opened offline."""
    e = lambda x: escape(str(x if x is not None else ""))   # noqa: E731
    c = res["confidence"]
    out = [f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<title>Priorscope report {rid}</title><style>{_HTML_CSS}</style>",
           f"<h1>Novelty report {rid}</h1><p class=stmt>{e(res['statement'])}</p>",
           f"<p>Confidence: <b>{e(c['level'])}</b>" + (f" ({e('; '.join(c['reasons']))})" if c["reasons"] else "") + "</p><h2>Claims</h2><ul>"]
    out += [f"<li><b>{e(k['id'])}</b> ({e(k['kind'])}): {e(k['text'])} <span class=s>overlap {e(k['overlap'])}</span></li>" for k in res["claims"]]
    out.append("</ul><h2>Closest papers</h2>")
    shown = 0
    for x in res["papers"][:10]:
        if x["weight"] <= 0:
            continue
        shown += 1
        title = e(x["title"])
        link = x["url"] if str(x["url"]).startswith(("http://", "https://")) else ""
        head = f"<a href='{e(link)}' rel='noreferrer noopener'>{title}</a>" if link else title
        out.append(f"<div class=paper><h3>{head} ({e(x['year'])})</h3><div class=s>{e(', '.join(x['authors']))}</div>")
        for j in x["judgements"]:
            if j["label"] in ("anticipates", "partial", "related") and j["quote_verified"]:
                out.append(f"<p><b>{e(j['claim_id'])}: {e(j['label'])}</b> <span class=s>(verified in {e(j['basis'])})</span></p>"
                           f"<blockquote>{e(j['quote'])}</blockquote>")
        out.append("</div>")
    if not shown:
        out.append("<p>No paper with a verified overlapping quote was found.</p>")
    out.append(f"<h2>What was searched</h2><p class=s>Sources: {e(', '.join(repro.get('sources', [])))}.<br>"
               f"Queries: {e('; '.join(res['queries']))}.<br>{e(expansion_line(res))}<br>Model quotes dropped for failing verification: {e(res['dropped_quotes'])}.</p>"
               f"<footer>Generated by Priorscope. This report is evidence, not proof of novelty. Model {e(repro.get('model', {}).get('model_configured'))}, "
               f"prompts hash {e(repro.get('prompts_hash'))}, run at {e(repro.get('run_at'))}.</footer>")
    return "".join(out).encode("utf-8")
