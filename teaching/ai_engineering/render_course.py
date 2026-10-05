from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt


ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
FONTS = WORKSPACE / "static" / "fonts"
OUTPUT = ROOT / "output"
ASSETS = ROOT / "assets"
WIDTH = 13.333333
HEIGHT = 7.5
COLORS = {
    "paper": "F7F8FA", "white": "FFFFFF", "ink": "20252B", "muted": "58636D",
    "line": "D9DFE4", "teal": "087F83", "teal_light": "E1F2F0",
    "coral": "DB5345", "coral_light": "FCEBE7", "gold": "E8B544", "gray": "EEF1F3",
}
FONT_FILES = {
    "Bahnschrift": Path("C:/Windows/Fonts/bahnschrift.ttf"),
    "Aptos": FONTS / "PlusJakartaSans-Regular.ttf",
    "Consolas": Path("C:/Windows/Fonts/consola.ttf"),
}
TEXT_AUDIT: list[dict] = []


def rgb(color):
    return RGBColor.from_string(COLORS.get(color, color))


def rectangle(slide, left, top, width, height, fill, line_color=None):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill)
    if line_color:
        shape.line.color.rgb = rgb(line_color)
        shape.line.width = Pt(1)
    else:
        shape.line.fill.background()
    return shape


def measured_lines(value, width_pixels, font):
    count = 0
    for explicit_line in value.split("\n"):
        current = ""
        for word in explicit_line.split(" "):
            proposed = f"{current} {word}".strip()
            if current and font.getlength(proposed) > width_pixels:
                count += 1
                current = word
            else:
                current = proposed
        count += 1
    return count


def text(slide, value, left, top, width, height, size=20, color="ink", bold=False,
         font="Aptos", align=PP_ALIGN.LEFT, minimum=None, code=False):
    minimum = size if minimum is None else minimum
    chosen = size
    while chosen >= minimum:
        measure_font = ImageFont.truetype(str(FONT_FILES[font]), round(chosen * 96 / 72))
        count = len(value.split("\n")) if code else measured_lines(value, (width - 0.09) * 96, measure_font)
        spacing = 1.22 if code else 1.20
        if count * chosen * 96 / 72 * spacing <= (height - 0.04) * 96:
            break
        chosen -= 0.5
    if chosen < minimum:
        raise ValueError(f"Text does not fit at {minimum}pt: {value[:100]}")
    if code and any(measure_font.getlength(row) > (width - 0.09) * 96 for row in value.split("\n")):
        raise ValueError(f"Code line exceeds width: {value[:100]}")
    shape = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = not code
    frame.margin_left = Inches(0.025)
    frame.margin_right = Inches(0.025)
    frame.margin_top = Inches(0.015)
    frame.margin_bottom = Inches(0.015)
    frame.vertical_anchor = MSO_ANCHOR.TOP
    for index, row in enumerate(value.split("\n")):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = row
        paragraph.alignment = align
        paragraph.space_before = Pt(0)
        paragraph.space_after = Pt(0)
        paragraph.line_spacing = Pt(chosen * spacing)
        paragraph.font.name = font
        paragraph.font.size = Pt(chosen)
        paragraph.font.bold = bold
        paragraph.font.color.rgb = rgb(color)
    TEXT_AUDIT.append({"text": value[:100], "font_size": chosen, "lines": count})
    return shape


def arrow(slide, left, top, width, color="muted"):
    shape = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(left), Inches(top), Inches(width), Inches(0.15))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(color)
    shape.line.fill.background()


def line(slide, start_x, start_y, end_x, end_y, color="line"):
    shape = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(start_x), Inches(start_y), Inches(end_x), Inches(end_y))
    shape.line.color.rgb = rgb(color)
    shape.line.width = Pt(1.2)


def new_slide(prs, topic, lesson, kind, page):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = rgb("paper")
    rectangle(slide, 0, 0, WIDTH, 0.08, "coral" if kind == "THE HOOK" else "teal")
    text(slide, f"AI ENGINEERING  /  {topic['number']:02d}  {topic['title'].upper()}", 0.6, 0.24, 11.8, 0.30, size=10, color="muted", bold=True)
    text(slide, lesson["title"], 0.6, 0.69, 12.1, 0.98, size=32, minimum=26, bold=True, font="Bahnschrift")
    line(slide, 0.6, 7.08, 12.73, 7.08)
    footer_text = f"{lesson['id']}  /  {kind}"
    text(slide, footer_text, 0.6, 7.15, 8.7, 0.26, size=9, color="muted")
    text(slide, f"{page:03d}", 11.8, 7.14, 0.9, 0.26, size=11, color="muted", align=PP_ALIGN.RIGHT)
    return slide


def illustration(lesson, mood):
    ASSETS.mkdir(parents=True, exist_ok=True)
    path = ASSETS / f"{lesson['id'].replace('.', '_')}_{mood}.png"
    image = Image.new("RGB", (1000, 530), "#E1F2F0" if mood == "hope" else "#FCEBE7")
    draw = ImageDraw.Draw(image)
    ink = "#20252B"
    accent = "#087F83" if mood == "hope" else "#DB5345"
    draw.rounded_rectangle((170, 130, 480, 365), radius=34, fill="white", outline=ink, width=9)
    draw.line((325, 130, 325, 77), fill=ink, width=9)
    draw.ellipse((306, 49, 345, 88), fill=accent, outline=ink, width=5)
    if mood == "hope":
        draw.arc((229, 191, 283, 233), 185, 355, fill=ink, width=9)
        draw.arc((365, 191, 419, 233), 185, 355, fill=ink, width=9)
        draw.arc((277, 234, 378, 306), 5, 175, fill=accent, width=10)
    else:
        draw.ellipse((240, 197, 266, 225), fill=ink)
        draw.ellipse((378, 197, 404, 225), fill=ink)
        draw.line((296, 294, 357, 275), fill=accent, width=10)
        draw.line((395, 102, 424, 69), fill=accent, width=8)
        draw.line((431, 117, 472, 98), fill=accent, width=8)
    draw.rounded_rectangle((228, 386, 429, 497), radius=18, fill=accent)
    draw.line((201, 402, 132, 455), fill=ink, width=15)
    draw.line((454, 402, 536, 385), fill=ink, width=15)
    prop = lesson["meme"].get("prop", "documents")
    if prop in {"documents", "data", "prompt"}:
        for offset in (30, 15, 0):
            draw.rounded_rectangle((645 + offset, 119 + offset, 837 + offset, 380 + offset), radius=8, fill="white", outline=ink, width=6)
        for row in range(5):
            draw.line((674, 174 + row * 35, 803, 174 + row * 35), fill=accent, width=10)
    elif prop in {"model", "tokens", "embedding"}:
        draw.rounded_rectangle((641, 150, 855, 356), radius=14, fill="white", outline=ink, width=8)
        for position in range(4):
            coordinate = 668 + position * 52
            draw.line((coordinate, 118, coordinate, 150), fill=ink, width=8)
            draw.line((coordinate, 356, coordinate, 388), fill=ink, width=8)
        for row in range(3):
            for column in range(3):
                draw.ellipse((679 + column * 48, 192 + row * 48, 702 + column * 48, 215 + row * 48), fill=accent)
    elif prop in {"security", "approval", "test"}:
        draw.polygon([(744, 105), (872, 153), (852, 318), (744, 404), (636, 318), (616, 153)], fill="white", outline=ink, width=8)
        draw.line((679, 251, 722, 290, 807, 194), fill=accent, width=16, joint="curve")
    elif prop in {"cost", "ops"}:
        for row in range(4):
            vertical = 321 - row * 40
            draw.rounded_rectangle((628, vertical, 872, vertical + 49), radius=22, fill="#E8B544", outline=ink, width=6)
        draw.line((744, 158, 744, 269), fill=ink, width=9)
    else:
        draw.rounded_rectangle((616, 128, 884, 330), radius=12, fill="white", outline=ink, width=8)
        draw.rectangle((639, 152, 861, 304), fill=accent)
        draw.polygon([(592, 343), (908, 343), (939, 378), (561, 378)], fill=ink)
    image.save(path)
    return path


def add_notes(slide, lesson, key):
    sources = "\n".join(f"- {url}" for url in lesson["references"])
    slide.notes_slide.notes_text_frame.text = (
        f"SUBTOPIC {lesson['id']}: {lesson['title']}\n"
        f"LEARNING OBJECTIVE: {lesson['objective']}\n\n{lesson['notes'][key]}\n\n"
        "AUDIENCE: Start with the everyday explanation and unpack each new term. "
        "Use the tradeoffs and stretch prompt with experienced learners. "
        "Code sketches illustrate concepts; named project helpers are teaching adapters, "
        "not a complete runnable application.\n\n"
        f"REFERENCES\n{sources}\n\n"
        "DocAssist documents, answers, and identifiers are fictional classroom fixtures."
    )


def hook_slide(prs, topic, lesson, page):
    slide = new_slide(prs, topic, lesson, "THE HOOK", page)
    panels = [("setup", "hope", "teal_light", "ME, BEFORE THE DEMO"), ("payoff", "reality", "coral_light", "THE DEMO")]
    for index, (field, mood, fill, label) in enumerate(panels):
        left = 0.6 + index * 6.2
        rectangle(slide, left, 1.82, 5.94, 3.08, fill)
        text(slide, label, left + 0.18, 1.98, 5.5, 0.28, size=10, bold=True, color="muted")
        text(slide, lesson["meme"][field], left + 0.18, 2.31, 5.55, 0.81, size=21, minimum=18, bold=True, font="Bahnschrift")
        slide.shapes.add_picture(str(illustration(lesson, mood)), Inches(left + 0.95), Inches(3.15), width=Inches(4.0), height=Inches(1.65))
    text(slide, lesson["meme"]["analogy"], 0.62, 5.17, 12.03, 1.01, size=24, minimum=21, font="Bahnschrift", bold=True)
    text(slide, "WHERE THE ANALOGY STOPS", 0.62, 6.35, 3.0, 0.28, size=10, bold=True, color="coral")
    text(slide, lesson["meme"]["boundary"], 3.64, 6.30, 9.0, 0.53, size=15, minimum=14, color="muted")
    add_notes(slide, lesson, "hook")


def overview_slide(prs, topic, lesson, page):
    slide = new_slide(prs, topic, lesson, "BIG PICTURE", page)
    text(slide, lesson["overview"]["definition"], 0.62, 1.80, 12.05, 1.0, size=24, minimum=21, font="Bahnschrift")
    for index, step in enumerate(lesson["overview"]["steps"]):
        left = 0.63 + index * 4.12
        rectangle(slide, left, 3.08, 3.74, 0.85, "teal_light")
        text(slide, f"{index + 1:02d}", left + 0.12, 3.29, 0.46, 0.38, size=17, bold=True, color="teal")
        text(slide, step, left + 0.64, 3.23, 2.92, 0.61, size=20, minimum=17, bold=True)
        if index < 2:
            arrow(slide, left + 3.82, 3.42, 0.24)
    for index, point in enumerate(lesson["overview"]["points"]):
        top = 4.12 + index * 0.66
        rectangle(slide, 0.66, top + 0.09, 0.08, 0.08, "coral")
        text(slide, point, 0.93, top, 11.60, 0.64, size=20, minimum=18)
    line(slide, 0.64, 6.18, 12.65, 6.18)
    text(slide, lesson["overview"]["takeaway"], 0.64, 6.33, 12.0, 0.54, size=19, minimum=17, color="teal", bold=True)
    add_notes(slide, lesson, "overview")


def detail_slide(prs, topic, lesson, page):
    slide = new_slide(prs, topic, lesson, "TECHNICAL DETAIL", page)
    for index, section in enumerate(lesson["detail"]["sections"]):
        left = 0.63 + (index % 2) * 3.77
        top = 1.91 + (index // 2) * 2.10
        text(slide, section["heading"].upper(), left, top, 3.50, 0.37, size=12, bold=True, color="teal")
        body = "\n".join(f"- {point}" for point in section["points"])
        text(slide, body, left, top + 0.45, 3.49, 1.57, size=17, minimum=16)
    line(slide, 4.16, 1.94, 4.16, 5.98)
    rectangle(slide, 8.40, 1.88, 4.30, 4.67, "ink")
    text(slide, lesson["detail"]["code_label"].upper(), 8.61, 2.08, 3.88, 0.54, size=10, bold=True, color="gold")
    text(slide, lesson["detail"]["code"], 8.62, 2.76, 3.86, 3.48, size=14, minimum=12, font="Consolas", color="white", code=True)
    text(slide, lesson["detail"]["bottom_line"], 0.64, 6.44, 7.35, 0.55, size=16, minimum=15, bold=True, color="coral")
    add_notes(slide, lesson, "detail")


def architecture(slide, focus):
    components = [
        ("ui", "User", 0.68, 1.96), ("api", "App API", 3.08, 1.96),
        ("retrieval", "Retrieval", 5.48, 1.96), ("model", "LLM", 7.88, 1.96),
        ("answer", "Answer", 10.28, 1.96), ("data", "Docs + index", 5.48, 3.04),
        ("policy", "Approval gate", 7.88, 3.04), ("tools", "Allowed tools", 10.28, 3.04),
    ]
    for key, label, left, top in components:
        active = key in focus
        rectangle(slide, left, top, 2.12, 0.61, "teal" if active else "gray", None if active else "line")
        text(slide, label, left + 0.07, top + 0.14, 1.98, 0.34, size=14, bold=True, color="white" if active else "muted", align=PP_ALIGN.CENTER)
    for index in range(4):
        arrow(slide, 2.89 + index * 2.4, 2.19, 0.13)
    line(slide, 6.54, 3.04, 6.54, 2.58, "muted")
    line(slide, 8.94, 2.57, 8.94, 3.04, "coral")
    arrow(slide, 10.09, 3.28, 0.13, "coral")
    text(slide, "optional evidence", 5.44, 2.64, 2.24, 0.23, size=9, color="muted", align=PP_ALIGN.CENTER)
    text(slide, "proposal", 8.98, 2.70, 1.01, 0.23, size=9, color="coral")
    text(slide, "Tool results return to the app; the model never grants itself permission.", 0.69, 3.10, 4.26, 0.60, size=13, color="muted")
    if "ops" in focus:
        text(slide, "OPERATIONS SPANS EVERY COMPONENT", 0.7, 2.77, 4.13, 0.23, size=9, bold=True, color="teal")


def project_slide(prs, topic, lesson, page):
    slide = new_slide(prs, topic, lesson, "DOCASSIST IN PRACTICE", page)
    architecture(slide, lesson["project"]["focus"])
    text(slide, lesson["project"]["where"], 0.65, 3.86, 12.0, 0.63, size=18, minimum=16, bold=True, color="teal")
    project = lesson["project"]
    columns = [
        ("WHAT CHANGES", "\n".join(f"- {change}" for change in project["changes"])),
        ("DEMO + EXPECTED RESULT", f"{project['demo']}\n{project['expected']}"),
        ("STUDENT TASK + PASS CHECK", f"{project['exercise']}\n{project['check']}"),
    ]
    for index, (heading, body) in enumerate(columns):
        left = 0.65 + index * 4.14
        text(slide, heading, left, 4.68, 3.76, 0.31, size=11, bold=True, color="muted")
        text(slide, body, left, 5.12, 3.73, 1.75, size=17, minimum=15)
        if index < 2:
            line(slide, left + 3.94, 4.68, left + 3.94, 6.86)
    add_notes(slide, lesson, "project")


def load_topics(paths):
    topics = []
    for path in paths:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        topics.extend(value if isinstance(value, list) else [value])
    return sorted(topics, key=lambda topic: topic["number"])


def validate_content(topics, complete=False):
    identifiers = set()
    for topic in topics:
        if complete and len(topic["subtopics"]) != 5:
            raise ValueError(f"Topic {topic['number']} must have five subtopics")
        for lesson in topic["subtopics"]:
            if lesson["id"] in identifiers:
                raise ValueError(f"Duplicate subtopic: {lesson['id']}")
            identifiers.add(lesson["id"])
            if len(lesson["overview"]["steps"]) != 3 or len(lesson["overview"]["points"]) != 3:
                raise ValueError(f"{lesson['id']}: need three steps and three overview points")
            if len(lesson["detail"]["sections"]) != 4:
                raise ValueError(f"{lesson['id']}: need four technical sections")
            if any(len(section["points"]) != 2 for section in lesson["detail"]["sections"]):
                raise ValueError(f"{lesson['id']}: need two points per technical section")
            if len(lesson["detail"]["code"].splitlines()) > 13:
                raise ValueError(f"{lesson['id']}: code exceeds thirteen lines")
            for key in ("hook", "overview", "detail", "project"):
                if len(lesson["notes"][key].split()) < 45:
                    raise ValueError(f"{lesson['id']}: missing substantive {key} notes")
    if complete and (len(topics) != 10 or len(identifiers) != 50):
        raise ValueError("The full course needs ten topics and fifty subtopics")


def build_deck(topics, destination):
    prs = Presentation()
    prs.slide_width = Inches(WIDTH)
    prs.slide_height = Inches(HEIGHT)
    prs.core_properties.title = "AI Engineering: From Documents to Approved Actions"
    prs.core_properties.subject = "50 subtopics, four slides each, one evolving DocAssist project"
    prs.core_properties.author = "AI Engineering Teaching Course"
    prs.core_properties.keywords = "AI engineering, LLM, RAG, agents, MCP, evaluation, LLMOps"
    for topic in topics:
        for lesson in topic["subtopics"]:
            for render in (hook_slide, overview_slide, detail_slide, project_slide):
                render(prs, topic, lesson, len(prs.slides) + 1)
    destination.parent.mkdir(parents=True, exist_ok=True)
    prs.save(destination)
    saved = Presentation(destination)
    assert len(saved.slides) == sum(len(topic["subtopics"]) * 4 for topic in topics)
    for slide in saved.slides:
        assert slide.has_notes_slide
        assert "LEARNING OBJECTIVE:" in slide.notes_slide.notes_text_frame.text
        for shape in slide.shapes:
            assert shape.left >= 0 and shape.top >= 0
            assert shape.left + shape.width <= prs.slide_width + Inches(0.01)
            assert shape.top + shape.height <= prs.slide_height + Inches(0.01)
    print(f"Created {destination.name}: {len(saved.slides)} slides; notes and shape bounds verified")


def write_guide(topics):
    lines = [
        "# AI Engineering Teaching Guide", "",
        "10 main topics, 5 subtopics each, 4 slides per subtopic: 200 slides.", "",
        "## Four-Slide Teaching Pattern", "",
        "1. Original meme or analogy: ask what students think will happen.",
        "2. Big picture: define the idea, walk the three-step flow, check understanding.",
        "3. Technical detail: explain implementation, tradeoffs, failure modes, and the code sketch.",
        "4. DocAssist project: locate the change, show the demo, and let students attempt the task.", "",
        "PowerPoint speaker notes contain deeper explanations, misconceptions, and stretch prompts.",
        "The diagrams show the target system. Unhighlighted components provide context; they are not all active from lesson one.",
        "DocAssist is a fictional document assistant that answers from approved HR and IT documents and later proposes IT tickets for explicit approval.",
        "The fictional annual-leave policy grants 20 days. The IT handbook routes laptop requests through approved IT tickets.",
        "No real company policies, credentials, personal data, or live infrastructure are used.", "",
        "## Audience Adaptation", "",
        "- New learners: teach the analogy first, define terms, and work the example together.",
        "- Developers: connect concepts to interfaces, tests, failure handling, and data flow.",
        "- Experienced learners: use tradeoffs, measurable checks, and stretch prompts in notes.",
        "- Complete programming beginners need guided support during Topic 1; slides do not replace coding practice.", "",
        "## Slide Index", "",
    ]
    page = 1
    for topic in topics:
        lines.extend([f"### {topic['number']}. {topic['title']}", ""])
        for lesson in topic["subtopics"]:
            lines.append(f"- {lesson['id']} {lesson['title']}: slides {page}-{page + 3}")
            page += 4
        lines.append("")
    lines.extend(["## Full Instructor Notes", ""])
    for topic in topics:
        for lesson in topic["subtopics"]:
            lines.extend([f"### {lesson['id']} {lesson['title']}", "", f"Objective: {lesson['objective']}", ""])
            for key, label in [("hook", "Hook"), ("overview", "Big Picture"), ("detail", "Technical Detail"), ("project", "Project")]:
                lines.extend([f"#### {label}", "", lesson["notes"][key], ""])
            lines.extend(["References:", ""])
            lines.extend(f"- {url}" for url in lesson["references"])
            lines.append("")
    (OUTPUT / "INSTRUCTOR_GUIDE.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--content", nargs="+", type=Path)
    parser.add_argument("--complete", action="store_true")
    args = parser.parse_args()
    paths = args.content or sorted((ROOT / "content").glob("topic_*.json"))
    topics = load_topics(paths)
    validate_content(topics, complete=args.complete)
    filename = "AI_Engineering_200_Slides.pptx" if args.complete else "AI_Engineering_Preview.pptx"
    build_deck(topics, OUTPUT / filename)
    if args.complete:
        for topic in topics:
            build_deck([topic], OUTPUT / "modules" / f"{topic['number']:02d}_{topic['slug']}.pptx")
    write_guide(topics)
    (OUTPUT / "text_fit_audit.json").write_text(json.dumps(TEXT_AUDIT, indent=2), encoding="utf-8")
    print(f"Validated {len(topics)} topics, {sum(len(topic['subtopics']) for topic in topics)} subtopics")


if __name__ == "__main__":
    main()