"""Generate a management-ready one-slide summary of Agentic_Memory_CPU_plan.docx."""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "files" / "Agentic_Memory_CPU_One_Slide.pptx"
SW, SH = 13.333, 7.5

# Light editorial palette distinct from the ServerSense deck.
C = {
    "paper": "F5F2EA",
    "white": "FFFFFF",
    "ink": "17201C",
    "muted": "68716B",
    "line": "D8D8CF",
    "petrol": "006D77",
    "petrol_soft": "DCEFED",
    "tomato": "E4572E",
    "tomato_soft": "F9E3DB",
    "indigo": "4059AD",
    "indigo_soft": "E2E7F8",
    "lime": "79A838",
    "lime_soft": "E8F0D9",
    "mustard": "D89B00",
    "mustard_soft": "F7EAC5",
    "aubergine": "643A71",
    "aubergine_soft": "EEE2F1",
    "navy": "183446",
}

TITLE_FONT = "Aptos Display"
BODY_FONT = "Aptos"
MONO_FONT = "Aptos Mono"


def rgb(value):
    return RGBColor.from_string(value)


def add_rect(slide, x, y, w, h, fill, line=None, rounded=True):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill)
    if line:
        shape.line.color.rgb = rgb(line)
        shape.line.width = Pt(1)
    else:
        shape.line.fill.background()
    if rounded and len(shape.adjustments):
        try:
            shape.adjustments[0] = 0.1
        except Exception:
            pass
    return shape


def add_text(slide, text, x, y, w, h, size=14, color=None, bold=False,
             font=BODY_FONT, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = valign
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color or C["ink"])
    return box


def add_pill(slide, text, x, y, w, fill, color, line=None, size=9):
    add_rect(slide, x, y, w, 0.34, fill, line, True)
    add_text(slide, text, x + 0.06, y + 0.055, w - 0.12, 0.2, size, color, True,
             MONO_FONT, PP_ALIGN.CENTER)


def add_circle(slide, x, y, d, fill, text, text_color="FFFFFF", size=13):
    shape = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill)
    shape.line.fill.background()
    add_text(slide, text, x, y, d, d, size, text_color, True, TITLE_FONT,
             PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)
    return shape


def add_line(slide, x1, y1, x2, y2, color, width=1.6):
    line = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2)
    )
    line.line.color.rgb = rgb(color)
    line.line.width = Pt(width)
    return line


def add_chevron(slide, x, y, color):
    shape = slide.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(x), Inches(y), Inches(0.2), Inches(0.2))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(color)
    shape.line.fill.background()


def add_flow_node(slide, number, title, body, x, y, w, accent, fill):
    add_rect(slide, x, y, w, 0.82, fill, None, True)
    add_circle(slide, x + 0.12, y + 0.15, 0.5, accent, number, "FFFFFF", 10)
    add_text(slide, title, x + 0.74, y + 0.12, w - 0.85, 0.24, 11.5, C["ink"], True, TITLE_FONT)
    add_text(slide, body, x + 0.74, y + 0.41, w - 0.85, 0.28, 8.6, C["muted"])


prs = Presentation()
prs.slide_width = Inches(SW)
prs.slide_height = Inches(SH)
slide = prs.slides.add_slide(prs.slide_layouts[6])
slide.background.fill.solid()
slide.background.fill.fore_color.rgb = rgb(C["paper"])

# Header
add_rect(slide, 0, 0, 0.15, SH, C["tomato"], None, False)
add_text(slide, "AGENTIC OPERATIONS · WINTEL", 0.55, 0.35, 3.3, 0.25, 10, C["petrol"], True, MONO_FONT)
add_text(slide, "CPU + Memory remediation that learns after every incident.",
         0.55, 0.75, 11.75, 0.53, 27, C["ink"], True, TITLE_FONT)
add_text(slide,
         "LangGraph orchestrates correlated detection, precedent retrieval, governed action and verified recovery — with humans retaining control of disruptive changes.",
         0.58, 1.34, 11.7, 0.5, 11.4, C["muted"])
add_pill(slide, "LANGGRAPH", 10.6, 0.34, 1.05, C["indigo_soft"], C["indigo"])
add_pill(slide, "HUMAN-GOVERNED", 11.76, 0.34, 1.15, C["tomato_soft"], C["tomato"], None, 8.3)

# Left: signal intelligence
add_text(slide, "CORRELATE BEFORE ACTING", 0.62, 2.04, 2.7, 0.23, 9.5, C["petrol"], True, MONO_FONT)
add_rect(slide, 0.55, 2.36, 2.5, 2.98, C["white"], C["line"], True)
add_text(slide, "Joint signal", 0.78, 2.62, 1.45, 0.3, 16, C["ink"], True, TITLE_FONT)
signals = [
    ("CPU", "compute saturation", C["tomato"], C["tomato_soft"]),
    ("MEM", "pressure / leak", C["petrol"], C["petrol_soft"]),
    ("FAULTS", "paging / thrash", C["mustard"], C["mustard_soft"]),
]
for i, (label, body, accent, fill) in enumerate(signals):
    y = 3.08 + i * 0.6
    add_pill(slide, label, 0.78, y, 0.72, fill, accent, None, 8.2)
    add_text(slide, body, 1.62, y + 0.05, 1.08, 0.22, 9.3, C["muted"])
add_text(slide, "Learned baseline", 0.78, 4.99, 1.22, 0.23, 10.3, C["ink"], True, TITLE_FONT)
add_text(slide, "Server + time-of-day + day-of-week\nwith sustained-deviation debounce",
         0.78, 5.29, 1.93, 0.52, 8.7, C["muted"])
add_pill(slide, "FEWER FALSE PAGES", 0.77, 5.98, 1.63, C["lime_soft"], C["lime"], None, 8.2)

# Center: LangGraph loop
add_text(slide, "AGENTIC REMEDIATION LOOP", 3.43, 2.04, 3.0, 0.23, 9.5, C["indigo"], True, MONO_FONT)
center_x, center_y = 6.02, 4.18
add_circle(slide, 5.52, 3.68, 1.0, C["navy"], "STATE\n+ MEMORY", "FFFFFF", 11)

nodes = [
    ("1", "Detect", "baseline deviation", 3.45, 2.45, C["petrol"], C["petrol_soft"]),
    ("2", "Recall", "server → role → fleet", 5.62, 2.45, C["indigo"], C["indigo_soft"]),
    ("3", "Reason", "hypothesis + one action", 7.79, 2.45, C["aubergine"], C["aubergine_soft"]),
    ("4", "Govern", "risk + confidence policy", 7.79, 4.98, C["tomato"], C["tomato_soft"]),
    ("5", "Act + verify", "WinRM tool → recheck", 5.62, 4.98, C["mustard"], C["mustard_soft"]),
    ("6", "Learn", "write action + outcome", 3.45, 4.98, C["lime"], C["lime_soft"]),
]
for n, title, body, x, y, accent, fill in nodes:
    add_flow_node(slide, n, title, body, x, y, 1.88, accent, fill)

# Directional loop connectors.
connections = [
    (5.34, 2.86, 5.57, 2.86, C["indigo"], 5.43, 2.76),
    (7.51, 2.86, 7.74, 2.86, C["aubergine"], 7.6, 2.76),
    (8.73, 3.31, 8.73, 4.91, C["tomato"], 8.63, 4.72),
    (7.77, 5.39, 7.54, 5.39, C["mustard"], 7.48, 5.29),
    (5.6, 5.39, 5.37, 5.39, C["lime"], 5.31, 5.29),
    (4.39, 4.96, 4.39, 3.34, C["petrol"], 4.29, 3.25),
]
for x1, y1, x2, y2, color, cx, cy in connections:
    add_line(slide, x1, y1, x2, y2, color, 2)
    add_chevron(slide, cx, cy, color)

add_pill(slide, "CHECKPOINTER · INCIDENT STATE", 4.12, 6.12, 2.15, C["indigo_soft"], C["indigo"], None, 7.7)
add_pill(slide, "STORE · FLEET MEMORY", 6.43, 6.12, 1.77, C["lime_soft"], C["lime"], None, 7.7)

# Right: remediation and control boundary
add_text(slide, "REVERSIBLE-FIRST CONTROL", 10.14, 2.04, 2.3, 0.23, 9.5, C["tomato"], True, MONO_FONT)
add_rect(slide, 10.04, 2.36, 2.73, 2.98, C["white"], C["line"], True)
ladder = [
    ("AUTO", "Low risk", "trim cache · lower priority\ndefer task · working-set trim", C["lime"], C["lime_soft"]),
    ("POLICY", "Medium risk", "plan-cache clear · CPU cap\nservice / app-pool recycle", C["mustard"], C["mustard_soft"]),
    ("HUMAN", "High / critical", "kill process · live migrate\ncluster restart · reboot", C["tomato"], C["tomato_soft"]),
]
for i, (tag, title, body, accent, fill) in enumerate(ladder):
    y = 2.63 + i * 0.83
    add_pill(slide, tag, 10.28, y, 0.67, fill, accent, None, 7.8)
    add_text(slide, title, 11.08, y + 0.01, 1.25, 0.23, 10.2, C["ink"], True, TITLE_FONT)
    add_text(slide, body, 11.08, y + 0.29, 1.34, 0.37, 7.9, C["muted"])
add_text(slide, "Safety boundary", 10.28, 5.11, 1.15, 0.22, 9.5, C["ink"], True, TITLE_FONT)
add_text(slide, "Deterministic allowlist + blast radius + confidence gate — never an LLM decision.",
         10.28, 5.39, 2.08, 0.54, 8.6, C["muted"])
add_pill(slide, "FULL AUDIT TRAIL", 10.28, 6.01, 1.42, C["aubergine_soft"], C["aubergine"], None, 8)

# Management outcome strip
add_rect(slide, 0.55, 6.66, 12.22, 0.5, C["navy"], None, True)
outcomes = [
    ("↓ MTTR", C["tomato"]),
    ("↓ FALSE PAGES", C["mustard"]),
    ("↑ CONSISTENT RCA", C["petrol"]),
    ("↑ KNOWLEDGE REUSE", C["lime"]),
    ("100% GOVERNED ACTION", C["indigo"]),
]
positions = [0.8, 2.72, 5.05, 7.42, 9.9]
widths = [1.3, 1.7, 1.85, 1.9, 2.45]
for (label, color), x, w in zip(outcomes, positions, widths):
    add_text(slide, label, x, 6.81, w, 0.2, 8.7, color, True, MONO_FONT, PP_ALIGN.CENTER)

add_text(slide, "Source: Agentic Memory & CPU/Memory Threshold Intelligence · July 2026",
         8.7, 7.22, 4.0, 0.14, 7.2, C["muted"], False, BODY_FONT, PP_ALIGN.RIGHT)

prs.core_properties.title = "Agentic Memory CPU/Memory — One-Slide Architecture"
prs.core_properties.subject = "LangGraph reactive remediation for on-prem Wintel servers"
prs.core_properties.author = "Thiru"
prs.core_properties.keywords = "Agentic AI, LangGraph, CPU, memory, Wintel, remediation"
prs.save(OUT)
print(f"Created: {OUT}")
print(f"Slides: {len(prs.slides)}")