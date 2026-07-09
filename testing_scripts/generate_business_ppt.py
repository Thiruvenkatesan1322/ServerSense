from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.dml.color import RGBColor

# Create presentation
prs = Presentation()
prs.slide_width = Inches(16)
prs.slide_height = Inches(9)

# Add blank slide
blank_slide_layout = prs.slide_layouts[6]
slide = prs.slides.add_slide(blank_slide_layout)

# Background - Clean white
background = slide.background
fill = background.fill
fill.solid()
fill.fore_color.rgb = RGBColor(255, 255, 255)

# Title
title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(15), Inches(0.7))
title_frame = title_box.text_frame
title_frame.text = "How ServerSense AI Performance Insights Works"
title_para = title_frame.paragraphs[0]
title_para.font.size = Pt(48)
title_para.font.bold = True
title_para.font.color.rgb = RGBColor(30, 58, 138)  # Dark blue
title_para.alignment = PP_ALIGN.CENTER

# Subtitle
subtitle_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.95), Inches(15), Inches(0.4))
subtitle_frame = subtitle_box.text_frame
subtitle_frame.text = "Transforming Server Data into Actionable Insights in Real-Time"
subtitle_para = subtitle_frame.paragraphs[0]
subtitle_para.font.size = Pt(20)
subtitle_para.font.italic = True
subtitle_para.font.color.rgb = RGBColor(71, 85, 105)
subtitle_para.alignment = PP_ALIGN.CENTER

# Define business-friendly colors
color_input = RGBColor(16, 185, 129)         # Green - Input
color_processing = RGBColor(59, 130, 246)    # Blue - Processing
color_intelligence = RGBColor(139, 92, 246)  # Purple - Intelligence
color_output = RGBColor(244, 63, 94)         # Red - Output

# Flow positions
y_start = 2.0
box_height = 2.2
box_width = 3.2
spacing_x = 0.4
arrow_y = y_start + box_height / 2

# STEP 1: INPUT - Data Collection
step1_x = 0.8
step1 = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(step1_x), Inches(y_start), Inches(box_width), Inches(box_height)
)
step1.fill.solid()
step1.fill.fore_color.rgb = color_input
step1.line.color.rgb = RGBColor(255, 255, 255)
step1.line.width = Pt(3)
step1.shadow.inherit = False

tf1 = step1.text_frame
tf1.word_wrap = True
tf1.margin_top = Inches(0.1)
tf1.margin_bottom = Inches(0.1)

p1_title = tf1.paragraphs[0]
p1_title.text = "① INPUT"
p1_title.font.size = Pt(20)
p1_title.font.bold = True
p1_title.font.color.rgb = RGBColor(255, 255, 255)
p1_title.alignment = PP_ALIGN.CENTER
p1_title.space_after = Pt(8)

p1_subtitle = tf1.add_paragraph()
p1_subtitle.text = "Data Collection"
p1_subtitle.font.size = Pt(15)
p1_subtitle.font.bold = True
p1_subtitle.font.color.rgb = RGBColor(255, 255, 255)
p1_subtitle.alignment = PP_ALIGN.CENTER
p1_subtitle.space_after = Pt(12)

p1_content = tf1.add_paragraph()
p1_content.text = "• Servers generate performance data\n• CPU, Memory, Disk, Network metrics\n• Collected 24/7 automatically\n• Raw performance logs"
p1_content.font.size = Pt(13)
p1_content.font.color.rgb = RGBColor(255, 255, 255)
p1_content.alignment = PP_ALIGN.LEFT
p1_content.line_spacing = 1.3

# Arrow 1
arrow1_x = step1_x + box_width + 0.1
arrow1 = slide.shapes.add_shape(
    MSO_SHAPE.RIGHT_ARROW,
    Inches(arrow1_x), Inches(arrow_y - 0.2), Inches(0.3), Inches(0.4)
)
arrow1.fill.solid()
arrow1.fill.fore_color.rgb = RGBColor(100, 116, 139)
arrow1.line.color.rgb = RGBColor(100, 116, 139)

# STEP 2: PROCESSING - Data Organization
step2_x = arrow1_x + 0.3 + 0.1
step2 = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(step2_x), Inches(y_start), Inches(box_width), Inches(box_height)
)
step2.fill.solid()
step2.fill.fore_color.rgb = color_processing
step2.line.color.rgb = RGBColor(255, 255, 255)
step2.line.width = Pt(3)

tf2 = step2.text_frame
tf2.word_wrap = True
tf2.margin_top = Inches(0.1)
tf2.margin_bottom = Inches(0.1)

p2_title = tf2.paragraphs[0]
p2_title.text = "② PROCESSING"
p2_title.font.size = Pt(20)
p2_title.font.bold = True
p2_title.font.color.rgb = RGBColor(255, 255, 255)
p2_title.alignment = PP_ALIGN.CENTER
p2_title.space_after = Pt(8)

p2_subtitle = tf2.add_paragraph()
p2_subtitle.text = "Data Organization"
p2_subtitle.font.size = Pt(15)
p2_subtitle.font.bold = True
p2_subtitle.font.color.rgb = RGBColor(255, 255, 255)
p2_subtitle.alignment = PP_ALIGN.CENTER
p2_subtitle.space_after = Pt(12)

p2_content = tf2.add_paragraph()
p2_content.text = "• Data cleaned & validated\n• Organized by time & server\n• Aggregated into trends\n• Stored for fast access"
p2_content.font.size = Pt(13)
p2_content.font.color.rgb = RGBColor(255, 255, 255)
p2_content.alignment = PP_ALIGN.LEFT
p2_content.line_spacing = 1.3

# Arrow 2
arrow2_x = step2_x + box_width + 0.1
arrow2 = slide.shapes.add_shape(
    MSO_SHAPE.RIGHT_ARROW,
    Inches(arrow2_x), Inches(arrow_y - 0.2), Inches(0.3), Inches(0.4)
)
arrow2.fill.solid()
arrow2.fill.fore_color.rgb = RGBColor(100, 116, 139)
arrow2.line.color.rgb = RGBColor(100, 116, 139)

# STEP 3: INTELLIGENCE - AI Analysis
step3_x = arrow2_x + 0.3 + 0.1
step3 = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(step3_x), Inches(y_start), Inches(box_width), Inches(box_height)
)
step3.fill.solid()
step3.fill.fore_color.rgb = color_intelligence
step3.line.color.rgb = RGBColor(255, 255, 255)
step3.line.width = Pt(3)

tf3 = step3.text_frame
tf3.word_wrap = True
tf3.margin_top = Inches(0.1)
tf3.margin_bottom = Inches(0.1)

p3_title = tf3.paragraphs[0]
p3_title.text = "③ INTELLIGENCE"
p3_title.font.size = Pt(20)
p3_title.font.bold = True
p3_title.font.color.rgb = RGBColor(255, 255, 255)
p3_title.alignment = PP_ALIGN.CENTER
p3_title.space_after = Pt(8)

p3_subtitle = tf3.add_paragraph()
p3_subtitle.text = "AI-Powered Analysis"
p3_subtitle.font.size = Pt(15)
p3_subtitle.font.bold = True
p3_subtitle.font.color.rgb = RGBColor(255, 255, 255)
p3_subtitle.alignment = PP_ALIGN.CENTER
p3_subtitle.space_after = Pt(12)

p3_content = tf3.add_paragraph()
p3_content.text = "• AI understands your question\n• Finds relevant patterns\n• Compares to historical data\n• Generates insights"
p3_content.font.size = Pt(13)
p3_content.font.color.rgb = RGBColor(255, 255, 255)
p3_content.alignment = PP_ALIGN.LEFT
p3_content.line_spacing = 1.3

# Arrow 3
arrow3_x = step3_x + box_width + 0.1
arrow3 = slide.shapes.add_shape(
    MSO_SHAPE.RIGHT_ARROW,
    Inches(arrow3_x), Inches(arrow_y - 0.2), Inches(0.3), Inches(0.4)
)
arrow3.fill.solid()
arrow3.fill.fore_color.rgb = RGBColor(100, 116, 139)
arrow3.line.color.rgb = RGBColor(100, 116, 139)

# STEP 4: OUTPUT - User Interface
step4_x = arrow3_x + 0.3 + 0.1
step4 = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(step4_x), Inches(y_start), Inches(box_width), Inches(box_height)
)
step4.fill.solid()
step4.fill.fore_color.rgb = color_output
step4.line.color.rgb = RGBColor(255, 255, 255)
step4.line.width = Pt(3)

tf4 = step4.text_frame
tf4.word_wrap = True
tf4.margin_top = Inches(0.1)
tf4.margin_bottom = Inches(0.1)

p4_title = tf4.paragraphs[0]
p4_title.text = "④ OUTPUT"
p4_title.font.size = Pt(20)
p4_title.font.bold = True
p4_title.font.color.rgb = RGBColor(255, 255, 255)
p4_title.alignment = PP_ALIGN.CENTER
p4_title.space_after = Pt(8)

p4_subtitle = tf4.add_paragraph()
p4_subtitle.text = "Chatbot Interface"
p4_subtitle.font.size = Pt(15)
p4_subtitle.font.bold = True
p4_subtitle.font.color.rgb = RGBColor(255, 255, 255)
p4_subtitle.alignment = PP_ALIGN.CENTER
p4_subtitle.space_after = Pt(12)

p4_content = tf4.add_paragraph()
p4_content.text = "• Natural conversation\n• Visual charts & graphs\n• Downloadable reports\n• Instant answers (<1 sec)"
p4_content.font.size = Pt(13)
p4_content.font.color.rgb = RGBColor(255, 255, 255)
p4_content.alignment = PP_ALIGN.LEFT
p4_content.line_spacing = 1.3

# Value Proposition Section
value_y = y_start + box_height + 0.5

# Value proposition box
value_box = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(1.5), Inches(value_y), Inches(13), Inches(1.4)
)
value_box.fill.solid()
value_box.fill.fore_color.rgb = RGBColor(248, 250, 252)  # Light gray
value_box.line.color.rgb = RGBColor(203, 213, 225)
value_box.line.width = Pt(2)

tf_value = value_box.text_frame
tf_value.word_wrap = True
tf_value.margin_top = Inches(0.15)
tf_value.margin_left = Inches(0.2)
tf_value.margin_right = Inches(0.2)

p_value_title = tf_value.paragraphs[0]
p_value_title.text = "Business Value"
p_value_title.font.size = Pt(18)
p_value_title.font.bold = True
p_value_title.font.color.rgb = RGBColor(30, 58, 138)
p_value_title.alignment = PP_ALIGN.CENTER
p_value_title.space_after = Pt(10)

p_value_content = tf_value.add_paragraph()
p_value_content.text = "✓ Ask questions in plain English – no technical expertise needed    ✓ Get answers instantly – no waiting for reports    ✓ Identify issues before they impact users    ✓ Make data-driven decisions with confidence"
p_value_content.font.size = Pt(14)
p_value_content.font.color.rgb = RGBColor(51, 65, 85)
p_value_content.alignment = PP_ALIGN.CENTER
p_value_content.line_spacing = 1.4

# Example section at bottom
example_y = value_y + 1.6

example_box = slide.shapes.add_textbox(Inches(1.0), Inches(example_y), Inches(14), Inches(0.9))
example_frame = example_box.text_frame
example_frame.word_wrap = True

p_example_title = example_frame.paragraphs[0]
p_example_title.text = "Example: "
p_example_title.font.size = Pt(15)
p_example_title.font.bold = True
p_example_title.font.color.rgb = RGBColor(30, 58, 138)
p_example_title.alignment = PP_ALIGN.LEFT

p_example_q = example_frame.add_paragraph()
p_example_q.text = '   User asks: "Show me CPU performance for Server1 yesterday"'
p_example_q.font.size = Pt(14)
p_example_q.font.italic = True
p_example_q.font.color.rgb = RGBColor(71, 85, 105)
p_example_q.alignment = PP_ALIGN.LEFT
p_example_q.space_after = Pt(6)

p_example_a = example_frame.add_paragraph()
p_example_a.text = '   System responds: Retrieves data → AI analyzes trends → Displays interactive chart showing average CPU was 45%, peak was 78%, with 12 performance alerts'
p_example_a.font.size = Pt(14)
p_example_a.font.color.rgb = RGBColor(22, 163, 74)
p_example_a.alignment = PP_ALIGN.LEFT

# Footer
footer_y = 8.4
footer_box = slide.shapes.add_textbox(Inches(0.5), Inches(footer_y), Inches(15), Inches(0.4))
footer_frame = footer_box.text_frame
footer_frame.text = "ServerSense AI Performance Insights: Empowering Teams with AI-Driven Server Performance Analytics"
footer_para = footer_frame.paragraphs[0]
footer_para.font.size = Pt(13)
footer_para.font.bold = True
footer_para.font.color.rgb = RGBColor(100, 116, 139)
footer_para.alignment = PP_ALIGN.CENTER

# Save presentation
prs.save('NMON_Business_Overview.pptx')
print("✅ Business-friendly PowerPoint presentation created successfully!")
print("📁 File: NMON_Business_Overview.pptx")
print("📊 One slide showing the complete end-to-end flow for business stakeholders")
