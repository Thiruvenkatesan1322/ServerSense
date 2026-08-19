"""Generate a management-ready ServerSense AI project overview deck.

Light editorial theme, 16:9, built entirely with python-pptx and real product
screenshots from serversense_implementation_assets/.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "serversense_implementation_assets"
OUT = ROOT / "files" / "ServerSense_AI_Management_Overview.pptx"
ONE_SLIDE_OUT = ROOT / "files" / "ServerSense_AI_Capability_One_Slide.pptx"

# Widescreen geometry
SW = 13.333
SH = 7.5

# Distinct light editorial palette: warm white + deep ink + coral/teal/ultramarine/mustard.
C = {
    "paper": "F7F8F4",
    "white": "FFFFFF",
    "ink": "17233C",
    "muted": "657086",
    "line": "DCE2E7",
    "teal": "0B8F87",
    "teal_soft": "DDF4F0",
    "coral": "F06449",
    "coral_soft": "FCE7E1",
    "blue": "3D5AFE",
    "blue_soft": "E7EBFF",
    "mustard": "E8A91A",
    "mustard_soft": "FFF1C9",
    "plum": "7B3F71",
    "plum_soft": "F3E5F0",
    "green": "2F9E61",
    "green_soft": "E0F3E8",
    "charcoal": "2A3347",
    "navy": "0E2135",
}

TITLE_FONT = "Aptos Display"
BODY_FONT = "Aptos"
MONO_FONT = "Aptos Mono"


def rgb(hex_string: str) -> RGBColor:
    return RGBColor.from_string(hex_string)


def set_bg(slide, color: str = C["paper"]):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb(color)


def add_rect(slide, x, y, w, h, fill, line=None, radius=True, transparency=0):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = rgb(fill)
    shp.fill.transparency = transparency
    if line:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(1)
    else:
        shp.line.fill.background()
    if radius and hasattr(shp, "adjustments") and len(shp.adjustments):
        try:
            shp.adjustments[0] = 0.12
        except Exception:
            pass
    return shp


def add_line(slide, x1, y1, x2, y2, color=C["line"], width=1.3, dash=None, end_arrow=False):
    ln = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2)
    )
    ln.line.color.rgb = rgb(color)
    ln.line.width = Pt(width)
    if dash:
        ln.line.dash_style = dash
    if end_arrow:
        try:
            ln.line.end_arrowhead = True
        except Exception:
            pass
    return ln


def add_text(
    slide,
    text,
    x,
    y,
    w,
    h,
    size=16,
    color=C["ink"],
    bold=False,
    font=BODY_FONT,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    margin=0,
    rotation=0,
    line_spacing=1.0,
):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    box.rotation = rotation
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = Inches(margin)
    tf.margin_right = Inches(margin)
    tf.margin_top = Inches(margin)
    tf.margin_bottom = Inches(margin)
    tf.vertical_anchor = valign
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    r = p.add_run()
    r.text = text
    r.font.name = font
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = rgb(color)
    return box


def add_rich_text(slide, runs: Sequence[dict], x, y, w, h, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = valign
    p = tf.paragraphs[0]
    p.alignment = align
    for item in runs:
        r = p.add_run()
        r.text = item["text"]
        r.font.name = item.get("font", BODY_FONT)
        r.font.size = Pt(item.get("size", 16))
        r.font.bold = item.get("bold", False)
        r.font.color.rgb = rgb(item.get("color", C["ink"]))
    return box


def add_paragraphs(slide, paragraphs: Iterable[dict], x, y, w, h, margin=0):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(margin)
    first = True
    for item in paragraphs:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.text = item["text"]
        p.font.name = item.get("font", BODY_FONT)
        p.font.size = Pt(item.get("size", 14))
        p.font.bold = item.get("bold", False)
        p.font.color.rgb = rgb(item.get("color", C["ink"]))
        p.level = item.get("level", 0)
        p.space_after = Pt(item.get("after", 8))
        p.line_spacing = item.get("line_spacing", 1.05)
        p.alignment = item.get("align", PP_ALIGN.LEFT)
        if item.get("bullet", False):
            p.text = "•  " + p.text
    return box


def add_slide_header(slide, number, kicker, title, subtitle=None, accent=C["coral"]):
    add_rect(slide, 0, 0, 0.13, SH, accent, radius=False)
    add_text(slide, f"{number:02d}", 0.45, 0.34, 0.45, 0.3, 10, C["muted"], True, MONO_FONT)
    add_text(slide, kicker.upper(), 0.92, 0.31, 4.9, 0.28, 10.5, accent, True, BODY_FONT)
    add_text(slide, title, 0.88, 0.68, 11.45, 0.58, 28, C["ink"], True, TITLE_FONT)
    if subtitle:
        add_text(slide, subtitle, 0.91, 1.27, 11.1, 0.48, 12.5, C["muted"], False, BODY_FONT)
    add_text(slide, "ServerSense AI  |  Management overview", 9.72, 7.12, 2.95, 0.2, 8.5, C["muted"], False, BODY_FONT, PP_ALIGN.RIGHT)


def add_pill(slide, text, x, y, w, fill, color, border=None, size=10.5):
    add_rect(slide, x, y, w, 0.38, fill, border, True)
    add_text(slide, text, x + 0.08, y + 0.06, w - 0.16, 0.22, size, color, True, BODY_FONT, PP_ALIGN.CENTER)


def add_metric_tile(slide, value, label, x, y, w, accent, fill):
    add_rect(slide, x, y, w, 1.25, fill, None, True)
    add_rect(slide, x, y, 0.08, 1.25, accent, None, False)
    add_text(slide, value, x + 0.25, y + 0.18, w - 0.4, 0.48, 26, accent, True, TITLE_FONT)
    add_text(slide, label, x + 0.25, y + 0.72, w - 0.4, 0.33, 10.5, C["muted"], False, BODY_FONT)


def add_icon_badge(slide, letters, x, y, color, fill, size=0.52):
    shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(size), Inches(size))
    shp.fill.solid()
    shp.fill.fore_color.rgb = rgb(fill)
    shp.line.fill.background()
    add_text(slide, letters, x, y + 0.01, size, size - 0.02, 10, color, True, BODY_FONT, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)


def add_picture_contain(slide, path: Path, x, y, w, h, frame=True, frame_color=C["line"]):
    from PIL import Image

    if frame:
        add_rect(slide, x, y, w, h, C["white"], frame_color, True)
    im = Image.open(path)
    iw, ih = im.size
    scale = min((w - 0.12) / iw, (h - 0.12) / ih)
    pw, ph = iw * scale, ih * scale
    px, py = x + (w - pw) / 2, y + (h - ph) / 2
    return slide.shapes.add_picture(str(path), Inches(px), Inches(py), Inches(pw), Inches(ph))


def add_arch_node(slide, title, subtitle, x, y, w, h, accent, fill, code=None):
    add_rect(slide, x, y, w, h, fill, accent, True)
    add_rect(slide, x, y, 0.08, h, accent, None, False)
    add_text(slide, title, x + 0.23, y + 0.16, w - 0.35, 0.32, 13, C["ink"], True, TITLE_FONT)
    add_text(slide, subtitle, x + 0.23, y + 0.55, w - 0.35, h - 0.66, 9.5, C["muted"], False, BODY_FONT)
    if code:
        add_pill(slide, code, x + w - 0.88, y + 0.12, 0.7, C["white"], accent, C["line"], 8.5)


def add_arrow(slide, x1, y, x2, color=C["muted"]):
    add_line(slide, x1, y, x2, y, color, 1.8)
    tri = slide.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(x2 - 0.12), Inches(y - 0.09), Inches(0.18), Inches(0.18))
    tri.fill.solid(); tri.fill.fore_color.rgb = rgb(color); tri.line.fill.background()


def add_section_band(slide, x, y, w, h, number, title, body, accent, fill):
    add_rect(slide, x, y, w, h, fill, None, True)
    add_text(slide, number, x + 0.22, y + 0.2, 0.5, 0.38, 18, accent, True, MONO_FONT)
    add_text(slide, title, x + 0.8, y + 0.18, w - 1.0, 0.34, 14, C["ink"], True, TITLE_FONT)
    add_text(slide, body, x + 0.8, y + 0.62, w - 1.05, h - 0.75, 10.5, C["muted"], False, BODY_FONT)


def add_capability_one_slide(presentation, layout, number):
    """Add the reusable management capability one-slide."""
    slide = presentation.slides.add_slide(layout)
    set_bg(slide)
    add_slide_header(
        slide,
        number,
        "Capability at a glance",
        "One platform from telemetry to conversational action.",
        "ServerSense combines four-metric observability, temporal memory and an evidence-grounded AI chatbot.",
        C["coral"],
    )

    add_text(slide, "CORE CAPABILITIES", 0.92, 1.84, 2.2, 0.25, 10, C["teal"], True, MONO_FONT)
    capabilities = [
        ("01", "Unified telemetry", "CPU · memory · disk · network", C["coral"], C["coral_soft"]),
        ("02", "Anomaly intelligence", "Statistics · correlation · root cause", C["teal"], C["teal_soft"]),
        ("03", "Temporal memory", "Recurring shape + timing recall", C["blue"], C["blue_soft"]),
        ("04", "Forecast + capacity", "Trend · headroom · risk horizon", C["mustard"], C["mustard_soft"]),
        ("05", "AI chatbot", "Natural-language SRE investigation", C["plum"], C["plum_soft"]),
        ("06", "Operational outputs", "Charts · CSV · PDF · daily digest", C["green"], C["green_soft"]),
    ]
    for i, (badge, title, body, accent, fill) in enumerate(capabilities):
        row, col = divmod(i, 2)
        x = 0.9 + col * 2.45
        y = 2.22 + row * 1.14
        add_rect(slide, x, y, 2.22, 0.96, fill, None, True)
        add_text(slide, badge, x + 0.16, y + 0.17, 0.4, 0.27, 10, accent, True, MONO_FONT)
        add_text(slide, title, x + 0.62, y + 0.13, 1.42, 0.29, 12.2, C["ink"], True, TITLE_FONT)
        add_text(slide, body, x + 0.62, y + 0.49, 1.42, 0.31, 8.8, C["muted"], False, BODY_FONT)

    # The real chatbot is the dominant visual and explicit operational front door.
    add_pill(slide, "AI CHATBOT", 6.05, 1.79, 1.17, C["coral"], C["white"], None, 9)
    add_text(slide, "The conversational front door", 7.4, 1.84, 3.6, 0.3, 15.5, C["ink"], True, TITLE_FONT)
    add_picture_contain(slide, ASSETS / "chatbot_answer.png", 6.04, 2.24, 6.28, 3.66, True, C["plum"])
    add_pill(slide, "NATURAL LANGUAGE", 6.08, 6.08, 1.52, C["coral_soft"], C["coral"], None, 8.5)
    add_pill(slide, "METRIC-GROUNDED", 7.77, 6.08, 1.62, C["teal_soft"], C["teal"], None, 8.5)
    add_pill(slide, "HISTORY + BOOKMARKS", 9.56, 6.08, 1.84, C["blue_soft"], C["blue"], None, 8.5)

    add_rect(slide, 0.9, 5.87, 4.67, 0.72, C["navy"], None, True)
    add_text(slide, "MANAGEMENT OUTCOME", 1.12, 6.04, 1.45, 0.22, 9, C["mustard"], True, MONO_FONT)
    add_text(slide, "Faster triage · reusable knowledge · clearer decisions", 2.56, 5.99, 2.72, 0.36, 10.3, C["white"], True, BODY_FONT)
    return slide


prs = Presentation()
prs.slide_width = Inches(SW)
prs.slide_height = Inches(SH)
blank = prs.slide_layouts[6]

# ---------------------------------------------------------------------------
# 01 — Cover
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank)
set_bg(slide, C["paper"])
add_rect(slide, 0, 0, 0.18, SH, C["coral"], radius=False)
add_rect(slide, 8.45, 0, 4.883, SH, C["navy"], radius=False)
add_rect(slide, 7.96, 0.72, 0.68, 5.88, C["mustard"], None, False)
add_text(slide, "MANAGEMENT BRIEFING · JULY 2026", 0.72, 0.6, 5.6, 0.3, 10.5, C["teal"], True, BODY_FONT)
add_text(slide, "ServerSense AI", 0.68, 1.28, 7.05, 0.62, 38, C["ink"], True, TITLE_FONT)
add_text(slide, "Performance intelligence\nthat remembers patterns.", 0.68, 2.0, 7.2, 1.34, 28, C["coral"], True, TITLE_FONT)
add_text(slide, "Hybrid monitoring platform combining deterministic analytics, time-series memory, and GPT-4o reasoning.", 0.72, 3.63, 6.72, 0.92, 15.5, C["muted"], False, BODY_FONT)
add_pill(slide, "LIVE · JUNE 2026 DATASET", 0.72, 5.05, 2.25, C["green_soft"], C["green"])
add_pill(slide, "LOCAL EMBEDDINGS", 3.08, 5.05, 1.95, C["mustard_soft"], C["mustard"])
add_pill(slide, "QDRANT + GPT-4o", 5.14, 5.05, 1.9, C["blue_soft"], C["blue"])
# Screenshot pair on right, editorial stack.
add_rect(slide, 8.9, 0.85, 3.82, 2.39, C["white"], None, True)
slide.shapes.add_picture(str(ASSETS / "dashboard.png"), Inches(9.0), Inches(0.95), Inches(3.62), Inches(2.26))
add_rect(slide, 8.9, 3.52, 3.82, 2.39, C["white"], None, True)
slide.shapes.add_picture(str(ASSETS / "chatbot_answer.png"), Inches(9.0), Inches(3.62), Inches(3.62), Inches(2.26))
add_text(slide, "SYSTEM ARCHITECTURE · PRODUCT · DATA · VALUE", 8.95, 6.42, 3.65, 0.32, 9.5, C["white"], True, BODY_FONT, PP_ALIGN.CENTER)
add_text(slide, "01", 12.35, 7.08, 0.38, 0.2, 8.5, C["muted"], True, MONO_FONT, PP_ALIGN.RIGHT)

# ---------------------------------------------------------------------------
# 02 — Executive snapshot
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 2, "Executive snapshot", "One platform. Four operational outcomes.",
                 "ServerSense turns raw infrastructure telemetry into decisions management and operations can act on.", C["teal"])
items = [
    ("01", "See", "Unified CPU, memory, disk and network visibility across 10 servers.", C["teal"], C["teal_soft"]),
    ("02", "Explain", "GPT-4o converts statistical evidence into concise, actionable SRE guidance.", C["coral"], C["coral_soft"]),
    ("03", "Remember", "Qdrant recalls prior incidents and recurring temporal shapes, not only thresholds.", C["blue"], C["blue_soft"]),
    ("04", "Adapt", "A provider switch moves between cloud, local and legacy modes without rewriting the app.", C["plum"], C["plum_soft"]),
]
for i, (n, t, b, a, f) in enumerate(items):
    x = 0.9 + i * 3.05
    add_rect(slide, x, 2.0, 2.72, 2.2, f, None, True)
    add_text(slide, n, x + 0.2, 2.22, 0.55, 0.4, 18, a, True, MONO_FONT)
    add_text(slide, t, x + 0.2, 2.82, 2.1, 0.38, 20, C["ink"], True, TITLE_FONT)
    add_text(slide, b, x + 0.2, 3.3, 2.24, 0.68, 10.5, C["muted"], False, BODY_FONT)
add_metric_tile(slide, "172.8K", "raw metric records · June 2026", 0.9, 4.65, 2.7, C["coral"], C["coral_soft"])
add_metric_tile(slide, "1,500", "temporal pattern vectors", 3.77, 4.65, 2.7, C["teal"], C["teal_soft"])
add_metric_tile(slide, "300", "daily summary vectors", 6.64, 4.65, 2.7, C["blue"], C["blue_soft"])
add_metric_tile(slide, "0", "embedding rate-limit failures", 9.51, 4.65, 2.7, C["green"], C["green_soft"])
add_text(slide, "Current status", 0.94, 6.3, 1.35, 0.25, 10, C["muted"], True)
add_pill(slide, "DATA SEEDED", 2.16, 6.24, 1.25, C["green_soft"], C["green"])
add_pill(slide, "VECTOR RECALL VERIFIED", 3.55, 6.24, 1.88, C["teal_soft"], C["teal"])
add_pill(slide, "CHAT LIVE", 5.58, 6.24, 1.05, C["blue_soft"], C["blue"])

# ---------------------------------------------------------------------------
# 03 — Why this project
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 3, "The management problem", "Dashboards show symptoms. Teams still need the story.",
                 "Traditional monitoring fragments context across charts, alerts and tribal knowledge.", C["coral"])
add_text(slide, "THE GAP", 0.95, 1.95, 1.2, 0.27, 10.5, C["coral"], True)
problems = [
    ("Metric overload", "Four data families, many hosts, minute-level samples — too much to interpret manually."),
    ("Threshold blindness", "A 90% CPU reading says little about timing, repetition or related metrics."),
    ("Lost incident memory", "Fixes live in people and tickets; the next shift starts from zero."),
    ("Slow executive translation", "Management needs impact, risk and next action — not raw telemetry."),
]
for i, (t, b) in enumerate(problems):
    y = 2.35 + i * 0.98
    add_icon_badge(slide, str(i + 1), 0.97, y, C["coral"], C["coral_soft"], 0.46)
    add_text(slide, t, 1.58, y - 0.01, 2.3, 0.3, 14, C["ink"], True, TITLE_FONT)
    add_text(slide, b, 3.83, y - 0.01, 3.0, 0.58, 10.2, C["muted"])
add_rect(slide, 7.35, 1.95, 5.0, 4.68, C["navy"], None, True)
add_text(slide, "THE RESPONSE", 7.75, 2.28, 2.0, 0.28, 10.5, C["mustard"], True)
add_text(slide, "Evidence first.\nExplanation second.\nMemory retained.", 7.72, 2.8, 4.12, 1.5, 25, C["white"], True, TITLE_FONT)
add_line(slide, 7.75, 4.58, 11.9, 4.58, C["mustard"], 2.2)
add_text(slide, "ServerSense pairs deterministic analytics with retrieval and LLM reasoning — so every answer is grounded, comparable and reusable.", 7.75, 4.9, 3.9, 1.05, 12.5, "D7E5EF", False, BODY_FONT)
add_pill(slide, "FROM DATA → DECISION", 7.75, 6.0, 2.1, C["mustard"], C["navy"])

# ---------------------------------------------------------------------------
# 04 — Product experience
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 4, "Product experience", "An operational workspace — not a demo shell.",
                 "The interface combines portfolio visibility, conversational investigation, history and evidence-backed insights.", C["blue"])
add_picture_contain(slide, ASSETS / "dashboard.png", 0.9, 1.9, 5.55, 3.5, True)
add_picture_contain(slide, ASSETS / "chatbot_answer.png", 6.83, 1.9, 5.55, 3.5, True)
add_text(slide, "01 · Fleet analytics", 1.02, 5.6, 2.2, 0.3, 14, C["ink"], True, TITLE_FONT)
add_text(slide, "Cross-server performance, trends and drill-downs across CPU, memory, disk and network.", 1.02, 6.02, 5.0, 0.55, 10.7, C["muted"])
add_text(slide, "02 · Conversational investigation", 6.95, 5.6, 3.2, 0.3, 14, C["ink"], True, TITLE_FONT)
add_text(slide, "Ask natural-language questions; receive metric evidence, AI insight, priority and follow-up actions.", 6.95, 6.02, 5.0, 0.55, 10.7, C["muted"])

# ---------------------------------------------------------------------------
# 05 — Architecture
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 5, "System architecture", "Cloud reasoning. Local semantic memory. Deterministic data core.",
                 "A modular Django platform keeps telemetry, retrieval and generation independently replaceable.", C["plum"])
# Main horizontal flow
nodes = [
    ("User experience", "Dashboard · Chat · Reports", C["coral"], C["coral_soft"]),
    ("Django + DRF", "Routing · guardrails · APIs", C["plum"], C["plum_soft"]),
    ("Analytics services", "Anomaly · forecast · correlation", C["blue"], C["blue_soft"]),
]
xs = [0.85, 3.38, 5.91]
for (title, sub, a, f), x in zip(nodes, xs):
    add_arch_node(slide, title, sub, x, 2.18, 2.15, 1.18, a, f)
add_arrow(slide, 3.02, 2.78, 3.35, C["muted"])
add_arrow(slide, 5.55, 2.78, 5.88, C["muted"])
# Data and AI branches
add_arch_node(slide, "TimescaleDB", "Raw + hourly + daily metrics", 8.82, 1.72, 3.0, 1.18, C["teal"], C["teal_soft"], ":5432")
add_arch_node(slide, "Qdrant", "Patterns · incidents · knowledge", 8.82, 3.12, 3.0, 1.18, C["mustard"], C["mustard_soft"], ":6333")
add_arch_node(slide, "GPT-4o", "Grounded explanation and guidance", 8.82, 4.52, 3.0, 1.18, C["coral"], C["coral_soft"], "CLOUD")
add_line(slide, 8.08, 2.77, 8.65, 2.31, C["teal"], 1.8)
add_line(slide, 8.08, 2.77, 8.65, 3.71, C["mustard"], 1.8)
add_line(slide, 8.08, 2.77, 8.65, 5.11, C["coral"], 1.8)
# Local embedder underneath
add_arch_node(slide, "Docker Model Runner", "mxbai-embed-large · CPU · 1024-d", 3.38, 4.5, 4.68, 1.15, C["green"], C["green_soft"], ":8098")
add_line(slide, 5.72, 3.4, 5.72, 4.42, C["green"], 1.8, MSO_LINE_DASH_STYLE.DASH)
add_text(slide, "Local embedding boundary", 3.4, 5.83, 4.65, 0.28, 10, C["green"], True, BODY_FONT, PP_ALIGN.CENTER)
add_pill(slide, "NO GPU", 3.74, 6.24, 0.9, C["white"], C["green"], C["green"], 8.5)
add_pill(slide, "NO OLLAMA", 4.78, 6.24, 1.16, C["white"], C["green"], C["green"], 8.5)
add_pill(slide, "NO EMBEDDING API LIMIT", 6.08, 6.24, 1.93, C["white"], C["green"], C["green"], 8.5)

# ---------------------------------------------------------------------------
# 06 — Data foundation
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 6, "Data foundation", "Four metric families. One synchronized operational view.",
                 "June 1–30, 2026 · 10-minute cadence · 10 production servers · realistic recurring incidents.", C["mustard"])
metric_info = [
    ("CPU", "user · system · wait · idle", "43.2K", C["coral"], C["coral_soft"]),
    ("MEM", "used · free · cache · swap", "43.2K", C["teal"], C["teal_soft"]),
    ("DISK", "busy · read · write", "43.2K", C["mustard"], C["mustard_soft"]),
    ("NET", "RX · TX · packets", "43.2K", C["blue"], C["blue_soft"]),
]
for i, (name, desc, val, a, f) in enumerate(metric_info):
    x = 0.9 + i * 3.05
    add_rect(slide, x, 1.95, 2.7, 1.5, f, None, True)
    add_icon_badge(slide, name, x + 0.2, 2.17, a, C["white"], 0.64)
    add_text(slide, val, x + 1.04, 2.12, 1.33, 0.42, 23, a, True, TITLE_FONT, PP_ALIGN.RIGHT)
    add_text(slide, "raw records", x + 1.02, 2.59, 1.35, 0.25, 9, C["muted"], False, BODY_FONT, PP_ALIGN.RIGHT)
    add_text(slide, desc, x + 0.2, 3.03, 2.25, 0.22, 9.5, C["muted"])
# flow below
add_text(slide, "Telemetry is transformed at three levels", 0.92, 3.9, 5.2, 0.35, 17, C["ink"], True, TITLE_FONT)
levels = [
    ("RAW", "172,800 records", "10-min evidence", C["coral"], C["coral_soft"]),
    ("ANALYTICS", "28,800 rows", "hourly context", C["mustard"], C["mustard_soft"]),
    ("SEMANTIC", "1,816 vectors", "daily + temporal + incidents", C["teal"], C["teal_soft"]),
]
for i, (t, v, b, a, f) in enumerate(levels):
    x = 0.92 + i * 3.55
    add_rect(slide, x, 4.55, 3.0, 1.35, f, None, True)
    add_text(slide, t, x + 0.18, 4.76, 1.5, 0.27, 10, a, True, MONO_FONT)
    add_text(slide, v, x + 0.18, 5.11, 2.55, 0.35, 17, C["ink"], True, TITLE_FONT)
    add_text(slide, b, x + 0.18, 5.56, 2.55, 0.22, 9.5, C["muted"])
    if i < 2:
        add_arrow(slide, x + 3.05, 5.2, x + 3.45, C["muted"])
add_text(slide, "Recurring events are varied in timing, duration and magnitude — not copied day-to-day.", 0.95, 6.35, 10.5, 0.32, 11, C["plum"], True)

# ---------------------------------------------------------------------------
# 07 — Temporal intelligence
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 7, "Temporal intelligence", "The system remembers shape and timing — not just values.",
                 "1,500 June windows: 30 daily + 120 time-of-day segments per host across all four metric families.", C["teal"])
# Stylized line graph
add_rect(slide, 0.9, 1.95, 7.15, 3.72, C["white"], C["line"], True)
add_text(slide, "Illustrative afternoon CPU pattern", 1.2, 2.2, 3.4, 0.3, 13, C["ink"], True, TITLE_FONT)
# axes
add_line(slide, 1.32, 5.18, 7.65, 5.18, C["line"], 1.2)
add_line(slide, 1.32, 2.72, 1.32, 5.18, C["line"], 1.2)
for y, lbl in [(4.88, "20%"), (4.25, "40%"), (3.62, "60%"), (2.99, "80%")]:
    add_line(slide, 1.32, y, 7.65, y, C["line"], 0.7, MSO_LINE_DASH_STYLE.DASH)
    add_text(slide, lbl, 0.95, y - 0.12, 0.32, 0.2, 8, C["muted"], False, MONO_FONT, PP_ALIGN.RIGHT)
points = [(1.42,4.55),(1.95,4.45),(2.48,4.28),(3.01,4.15),(3.54,3.92),(4.07,3.4),(4.6,2.82),(5.13,3.18),(5.66,3.73),(6.19,4.05),(6.72,4.28),(7.25,4.38)]
for (x1,y1),(x2,y2) in zip(points, points[1:]):
    add_line(slide, x1, y1, x2, y2, C["coral"], 3.0)
for x,y in points:
    dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x-0.045), Inches(y-0.045), Inches(0.09), Inches(0.09))
    dot.fill.solid(); dot.fill.fore_color.rgb = rgb(C["coral"]); dot.line.fill.background()
add_pill(slide, "SPIKE", 4.18, 2.48, 0.75, C["coral_soft"], C["coral"])
for x, lbl in [(1.3,"12:00"),(3.45,"14:00"),(5.6,"16:00"),(7.2,"18:00")]:
    add_text(slide, lbl, x, 5.28, 0.55, 0.2, 8, C["muted"], False, MONO_FONT, PP_ALIGN.CENTER)
# right narrative
add_text(slide, "What gets encoded", 8.55, 1.95, 3.3, 0.34, 17, C["ink"], True, TITLE_FONT)
encoded = [
    ("AVG / MIN / MAX", "Magnitude and headroom", C["coral"], C["coral_soft"]),
    ("TREND", "Rising, falling or stable", C["teal"], C["teal_soft"]),
    ("SPIKE", "Transient peak vs sustained load", C["mustard"], C["mustard_soft"]),
    ("WHEN", "Hour, segment and weekday", C["blue"], C["blue_soft"]),
    ("RELATIONSHIP", "CPU + memory + disk + network", C["plum"], C["plum_soft"]),
]
for i, (t, b, a, f) in enumerate(encoded):
    y = 2.45 + i * 0.77
    add_icon_badge(slide, str(i + 1), 8.57, y, a, f, 0.42)
    add_text(slide, t, 9.15, y - 0.02, 2.3, 0.24, 10, a, True, MONO_FONT)
    add_text(slide, b, 9.15, y + 0.26, 2.85, 0.25, 9.5, C["muted"])
add_rect(slide, 0.9, 6.0, 11.9, 0.58, C["navy"], None, True)
add_text(slide, 'Ask: “Is the afternoon CPU spike happening again?”  →  retrieve windows with the same shape + timing.', 1.18, 6.17, 11.25, 0.22, 11.5, C["white"], True, BODY_FONT)

# ---------------------------------------------------------------------------
# 08 — RAG / decisioning
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 8, "Retrieval + reasoning", "Every explanation is assembled from evidence.",
                 "ServerSense does not ask the LLM to invent telemetry; it retrieves metric facts and relevant memory first.", C["blue"])
steps = [
    ("1", "Question", "Natural language + conversation context", C["coral"], C["coral_soft"]),
    ("2", "Deterministic query", "Validated intent, host, metric and dates", C["plum"], C["plum_soft"]),
    ("3", "Evidence", "TimescaleDB metrics + statistical services", C["teal"], C["teal_soft"]),
    ("4", "Recall", "Similar patterns, incidents and solutions", C["mustard"], C["mustard_soft"]),
    ("5", "Explanation", "GPT-4o insight, priority and next action", C["blue"], C["blue_soft"]),
]
for i, (n, t, b, a, f) in enumerate(steps):
    x = 0.78 + i * 2.5
    add_rect(slide, x, 2.1, 2.12, 2.05, f, None, True)
    add_text(slide, n, x + 0.18, 2.29, 0.4, 0.35, 15, a, True, MONO_FONT)
    add_text(slide, t, x + 0.18, 2.83, 1.65, 0.37, 15, C["ink"], True, TITLE_FONT)
    add_text(slide, b, x + 0.18, 3.33, 1.72, 0.56, 9.6, C["muted"])
    if i < 4:
        add_arrow(slide, x + 2.15, 3.1, x + 2.42, C["muted"])
# recall example
add_rect(slide, 0.9, 4.65, 11.65, 1.42, C["white"], C["line"], True)
add_text(slide, "LIVE RECALL EXAMPLE", 1.15, 4.88, 1.7, 0.23, 9.5, C["teal"], True, MONO_FONT)
add_text(slide, '“CPU is 93%, memory 66%, disk normal.”', 1.15, 5.23, 3.3, 0.28, 13.5, C["ink"], True, TITLE_FONT)
add_text(slide, "0.821", 5.03, 5.1, 0.75, 0.36, 18, C["green"], True, MONO_FONT, PP_ALIGN.CENTER)
add_text(slide, "CPU spike incident", 5.86, 4.96, 2.0, 0.28, 12.5, C["ink"], True)
add_text(slide, "Top matched resolution: inspect the runaway worker, application logs and recent deployment.", 5.86, 5.35, 5.95, 0.38, 10.5, C["muted"])
add_pill(slide, "GROUNDED", 10.77, 4.88, 1.15, C["green_soft"], C["green"])

# ---------------------------------------------------------------------------
# 09 — Capability portfolio
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 9, "Capability portfolio", "Beyond chat: a complete performance analytics layer.",
                 "Each service can be called independently by APIs, reports or the conversational interface.", C["coral"])
capabilities = [
    ("Anomaly detection", "Rolling z-score · IQR · Isolation Forest", C["coral"], C["coral_soft"]),
    ("Root-cause correlation", "Cross-metric Pearson + lead/lag analysis", C["teal"], C["teal_soft"]),
    ("Forecasting", "Hour-of-day seasonality + trend + 95% interval", C["blue"], C["blue_soft"]),
    ("Natural-language data query", "Guarded JSON spec → parameterized SELECT only", C["plum"], C["plum_soft"]),
    ("RAG knowledge", "Capacity insights + incidents + anomaly explanations", C["mustard"], C["mustard_soft"]),
    ("Operational outputs", "Charts · CSV · PDF reports · daily digest", C["green"], C["green_soft"]),
]
for i, (t, b, a, f) in enumerate(capabilities):
    row, col = divmod(i, 3)
    x = 0.9 + col * 4.05
    y = 1.95 + row * 2.12
    add_rect(slide, x, y, 3.72, 1.72, f, None, True)
    add_icon_badge(slide, f"{i+1:02d}", x + 0.22, y + 0.22, a, C["white"], 0.52)
    add_text(slide, t, x + 0.9, y + 0.2, 2.5, 0.38, 14.5, C["ink"], True, TITLE_FONT)
    add_text(slide, b, x + 0.9, y + 0.74, 2.45, 0.54, 10.2, C["muted"])
    add_rect(slide, x + 0.22, y + 1.42, 3.28, 0.06, a, None, False)
add_text(slide, "Design principle", 0.92, 6.38, 1.25, 0.25, 10, C["muted"], True)
add_text(slide, "Use deterministic Python for facts and calculations; use the LLM for interpretation and communication.", 2.24, 6.35, 9.6, 0.3, 11.5, C["ink"], True)

# ---------------------------------------------------------------------------
# 10 — Conversational experience
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 10, "Conversational operations", "Transparent progress while the system works.",
                 "SSE streaming exposes the high-level pipeline, so waiting feels informative rather than broken.", C["teal"])
add_picture_contain(slide, ASSETS / "chatbot.png", 0.9, 1.92, 5.65, 3.55, True)
add_text(slide, "Analytical request", 7.1, 1.95, 2.2, 0.34, 17, C["ink"], True, TITLE_FONT)
stages = [
    ("Understanding the question", True),
    ("Detecting intent and target server", True),
    ("Querying time-series metrics", True),
    ("Scanning anomalies and patterns", True),
    ("Searching past incidents", True),
    ("Composing the answer with GPT-4o", False),
]
for i, (txt, done) in enumerate(stages):
    y = 2.55 + i * 0.54
    if done:
        add_icon_badge(slide, "✓", 7.12, y, C["green"], C["green_soft"], 0.34)
        color = C["muted"]
    else:
        add_icon_badge(slide, "•", 7.12, y, C["blue"], C["blue_soft"], 0.34)
        color = C["blue"]
    add_text(slide, txt, 7.58, y + 0.03, 4.2, 0.24, 10.8, color, not done)
add_rect(slide, 7.05, 5.85, 4.85, 0.75, C["coral_soft"], None, True)
add_text(slide, "“Hi” or “Thanks”", 7.28, 6.04, 1.55, 0.28, 11, C["coral"], True, TITLE_FONT)
add_text(slide, "shows one neutral ‘Thinking…’ stage — no misleading pipeline.", 8.92, 6.03, 2.72, 0.36, 9.6, C["muted"])

# ---------------------------------------------------------------------------
# 11 — Hybrid provider strategy
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 11, "Provider strategy", "A cloud brain with local semantic memory.",
                 "The active mix optimizes reasoning quality, data locality, cost and resilience.", C["plum"])
# Current mix band
add_rect(slide, 0.9, 1.92, 11.65, 1.15, C["navy"], None, True)
add_text(slide, "ACTIVE", 1.18, 2.14, 0.75, 0.25, 9.5, C["mustard"], True, MONO_FONT)
add_text(slide, "GPT-4o", 2.08, 2.06, 1.3, 0.32, 18, C["white"], True, TITLE_FONT)
add_text(slide, "+", 3.52, 2.05, 0.3, 0.34, 18, C["mustard"], True, TITLE_FONT, PP_ALIGN.CENTER)
add_text(slide, "mxbai-embed-large", 3.98, 2.06, 2.7, 0.32, 18, C["white"], True, TITLE_FONT)
add_text(slide, "+", 6.8, 2.05, 0.3, 0.34, 18, C["mustard"], True, TITLE_FONT, PP_ALIGN.CENTER)
add_text(slide, "Qdrant", 7.26, 2.06, 1.3, 0.32, 18, C["white"], True, TITLE_FONT)
add_text(slide, "Cloud reasoning · local embeddings · local vector search", 8.7, 2.12, 3.35, 0.28, 10, "CFD9E5", False, BODY_FONT, PP_ALIGN.RIGHT)
# matrix
cols = [
    ("Reasoning", "GitHub Models", "openai/gpt-4o", "High-quality executive + SRE explanations", C["coral"], C["coral_soft"]),
    ("Embedding", "Docker Model Runner", "ai/mxbai-embed-large", "CPU/GGUF · 1024-d · no API quota", C["teal"], C["teal_soft"]),
    ("Vector store", "Qdrant", "localhost:6333", "Cosine retrieval · typed metadata filters", C["mustard"], C["mustard_soft"]),
]
for i, (label, title, code, body, a, f) in enumerate(cols):
    x = 0.9 + i * 4.02
    add_rect(slide, x, 3.45, 3.68, 2.25, f, None, True)
    add_text(slide, label.upper(), x + 0.22, 3.67, 1.45, 0.25, 9.5, a, True, MONO_FONT)
    add_text(slide, title, x + 0.22, 4.05, 3.05, 0.37, 16.5, C["ink"], True, TITLE_FONT)
    add_text(slide, code, x + 0.22, 4.52, 3.05, 0.28, 9.2, a, True, MONO_FONT)
    add_text(slide, body, x + 0.22, 5.03, 3.04, 0.43, 10.2, C["muted"])
add_text(slide, "Fallback posture", 0.93, 6.15, 1.38, 0.25, 10, C["muted"], True)
add_pill(slide, "NEW · GitHub + Qdrant", 2.33, 6.08, 1.86, C["blue_soft"], C["blue"])
add_pill(slide, "OLD · Ollama + Chroma", 4.34, 6.08, 1.82, C["plum_soft"], C["plum"])
add_pill(slide, "MIX · independent overrides", 6.31, 6.08, 2.15, C["teal_soft"], C["teal"])

# ---------------------------------------------------------------------------
# 12 — Safety and resilience
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 12, "Controls + resilience", "Designed to remain useful when models or providers misbehave.",
                 "Facts are guarded, queries are constrained, and critical paths have deterministic fallbacks.", C["green"])
controls = [
    ("Guardrails", "Allowlisted performance domain; deny-by-default outside scope.", C["coral"], C["coral_soft"]),
    ("Safe NL→SQL", "LLM returns a validated JSON spec; app assembles parameterized SELECT only.", C["blue"], C["blue_soft"]),
    ("Grounded fallbacks", "Prompt leakage or rambling is rejected; deterministic insights replace it.", C["plum"], C["plum_soft"]),
    ("Provider isolation", "Chat, embedding and vector backends can fail or switch independently.", C["teal"], C["teal_soft"]),
    ("Batch resilience", "64 texts per embedding call; failed chunks skip without terminating the job.", C["mustard"], C["mustard_soft"]),
    ("Persistent memory", "Conversation history, bookmarks and incident knowledge survive individual calls.", C["green"], C["green_soft"]),
]
for i, (t, b, a, f) in enumerate(controls):
    row, col = divmod(i, 2)
    x = 0.9 + col * 6.05
    y = 1.95 + row * 1.48
    add_rect(slide, x, y, 5.65, 1.18, f, None, True)
    add_icon_badge(slide, str(i + 1), x + 0.2, y + 0.22, a, C["white"], 0.5)
    add_text(slide, t, x + 0.9, y + 0.18, 2.1, 0.32, 14, C["ink"], True, TITLE_FONT)
    add_text(slide, b, x + 2.98, y + 0.16, 2.38, 0.65, 9.8, C["muted"])
add_rect(slide, 0.9, 6.55, 11.65, 0.14, C["green"], None, False)
add_text(slide, "Control philosophy: calculations remain deterministic; models communicate and prioritize the evidence.", 0.92, 6.14, 11.2, 0.28, 11.2, C["ink"], True, BODY_FONT, PP_ALIGN.CENTER)

# ---------------------------------------------------------------------------
# 13 — Management value
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 13, "Management value", "From monitoring spend to operational intelligence.",
                 "The platform is positioned to reduce diagnosis time while preserving deployment choice and governance.", C["mustard"])
value_rows = [
    ("Faster triage", "Rank issues, show priority and bring forward prior fixes.", "MTTR", C["coral"], C["coral_soft"]),
    ("Capacity clarity", "Trend, forecast and explain headroom before service impact.", "RISK", C["blue"], C["blue_soft"]),
    ("Knowledge continuity", "Turn incidents into searchable organizational memory.", "LEARN", C["teal"], C["teal_soft"]),
    ("Cost control", "Local embeddings remove API quota and per-vector charges.", "COST", C["green"], C["green_soft"]),
]
for i, (t, b, badge, a, f) in enumerate(value_rows):
    y = 1.95 + i * 1.03
    add_rect(slide, 0.9, y, 7.15, 0.82, f, None, True)
    add_text(slide, badge, 1.12, y + 0.24, 0.62, 0.25, 9.5, a, True, MONO_FONT)
    add_text(slide, t, 1.93, y + 0.17, 1.9, 0.3, 14.5, C["ink"], True, TITLE_FONT)
    add_text(slide, b, 3.98, y + 0.18, 3.65, 0.38, 10.3, C["muted"])
# KPI panel
add_rect(slide, 8.55, 1.95, 3.7, 4.65, C["navy"], None, True)
add_text(slide, "RECOMMENDED KPIs", 8.88, 2.27, 2.95, 0.28, 10, C["mustard"], True, MONO_FONT)
kpis = [
    ("Time to first diagnosis", "↓"),
    ("Repeat incident resolution", "↑"),
    ("Alert-to-action conversion", "↑"),
    ("Forecasted capacity events", "↑"),
    ("Analyst hours per report", "↓"),
]
for i, (t, trend) in enumerate(kpis):
    y = 2.87 + i * 0.62
    add_text(slide, trend, 8.88, y, 0.35, 0.3, 17, C["mustard"], True, TITLE_FONT)
    add_text(slide, t, 9.36, y + 0.03, 2.3, 0.27, 10.5, C["white"], False, BODY_FONT)
add_text(slide, "Baseline these measures in pilot; report trend monthly.", 8.9, 6.0, 2.85, 0.35, 9.5, "C7D2DF", False, BODY_FONT)

# ---------------------------------------------------------------------------
# 14 — Roadmap
# ---------------------------------------------------------------------------
slide = prs.slides.add_slide(blank); set_bg(slide)
add_slide_header(slide, 14, "Path forward", "From proven prototype to managed operational capability.",
                 "The foundation is live; the next phase is adoption, governance and measurable operational impact.", C["blue"])
add_section_band(slide, 0.9, 1.95, 3.62, 3.95, "NOW", "Proven foundation",
                 "• June data fully seeded\n• Four metric families\n• GPT-4o explanations\n• Local 1024-d embeddings\n• 1,500 temporal windows\n• SSE progress UX", C["green"], C["green_soft"])
add_section_band(slide, 4.86, 1.95, 3.62, 3.95, "NEXT", "Operational pilot",
                 "• Wire temporal recall into every relevant chat path\n• Define management KPIs\n• Add scheduled incremental embedding\n• Establish model + incident governance\n• Pilot with SRE / operations team", C["mustard"], C["mustard_soft"])
add_section_band(slide, 8.82, 1.95, 3.62, 3.95, "SCALE", "Enterprise readiness",
                 "• SSO / RBAC expansion\n• Production deployment topology\n• Event-driven ingestion\n• Ticketing + alert integrations\n• SLA and cost observability\n• Multi-environment knowledge", C["blue"], C["blue_soft"])
add_text(slide, "Management decision", 0.92, 6.28, 1.52, 0.27, 10, C["muted"], True)
add_text(slide, "Authorize a focused operations pilot with clear MTTR, capacity and knowledge-reuse measures.", 2.48, 6.21, 8.6, 0.36, 13, C["ink"], True, TITLE_FONT)
add_pill(slide, "PILOT READY", 11.1, 6.15, 1.32, C["coral"], C["white"])

# ---------------------------------------------------------------------------
# 15 — Capability one-slide
# ---------------------------------------------------------------------------
add_capability_one_slide(prs, blank, 15)

# ---------------------------------------------------------------------------
# Metadata + save
# ---------------------------------------------------------------------------
prs.core_properties.title = "ServerSense AI — Management Overview"
prs.core_properties.subject = "Project architecture, data, product capabilities and roadmap"
prs.core_properties.author = "ServerSense AI Project Team"
prs.core_properties.keywords = "ServerSense, AI, monitoring, TimescaleDB, Qdrant, GPT-4o, management"
prs.core_properties.comments = "Generated from the live ServerSense project workspace."

prs.save(OUT)
print(f"Created: {OUT}")
print(f"Slides: {len(prs.slides)}")

# Standalone one-slide file for management reuse.
one_slide = Presentation()
one_slide.slide_width = Inches(SW)
one_slide.slide_height = Inches(SH)
one_blank = one_slide.slide_layouts[6]
add_capability_one_slide(one_slide, one_blank, 1)
one_slide.core_properties.title = "ServerSense AI — Capability One-Slide"
one_slide.core_properties.subject = "Platform capabilities with explicit chatbot experience"
one_slide.core_properties.author = "ServerSense AI Project Team"
one_slide.core_properties.keywords = "ServerSense, capability, chatbot, AI, monitoring"
one_slide.save(ONE_SLIDE_OUT)
print(f"Created: {ONE_SLIDE_OUT}")
print(f"Slides: {len(one_slide.slides)}")
