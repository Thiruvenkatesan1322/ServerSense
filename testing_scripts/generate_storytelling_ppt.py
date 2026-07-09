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

# Background - Professional gradient simulation with solid color
background = slide.background
fill = background.fill
fill.solid()
fill.fore_color.rgb = RGBColor(250, 251, 255)  # Very light blue-white

# Main Title
title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.2), Inches(15), Inches(0.6))
title_frame = title_box.text_frame
title_frame.text = "The Journey from Data to Intelligence"
title_para = title_frame.paragraphs[0]
title_para.font.size = Pt(42)
title_para.font.bold = True
title_para.font.color.rgb = RGBColor(15, 23, 42)
title_para.alignment = PP_ALIGN.CENTER

# Subtitle
subtitle_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.75), Inches(15), Inches(0.35))
subtitle_frame = subtitle_box.text_frame
subtitle_frame.text = "How AI-Powered Monitoring Transforms Server Data into Business Insights"
subtitle_para = subtitle_frame.paragraphs[0]
subtitle_para.font.size = Pt(17)
subtitle_para.font.italic = True
subtitle_para.font.color.rgb = RGBColor(71, 85, 105)
subtitle_para.alignment = PP_ALIGN.CENTER

# Define storytelling colors
colors = {
    'source': RGBColor(99, 102, 241),       # Indigo - Data Source
    'ingestion': RGBColor(14, 165, 233),    # Sky Blue - Ingestion
    'processing': RGBColor(6, 182, 212),    # Cyan - Processing
    'intelligence': RGBColor(168, 85, 247), # Purple - Intelligence
    'knowledge': RGBColor(236, 72, 153),    # Pink - Knowledge
    'chatbot': RGBColor(251, 146, 60),      # Orange - Interface
    'value': RGBColor(34, 197, 94)          # Green - Business Value
}

# Flow layout - Top row (Steps 1-4), Bottom row (Steps 5-7)
top_y = 1.5
bottom_y = 5.0
box_width = 3.2
box_height = 1.8
top_spacing = 0.25
bottom_spacing = 0.5

# Top row positions
top_positions = [
    0.4,  # Step 1
    0.4 + box_width + top_spacing,  # Step 2
    0.4 + 2 * (box_width + top_spacing),  # Step 3
    0.4 + 3 * (box_width + top_spacing)   # Step 4
]

# Bottom row positions (centered, 3 boxes)
bottom_start_x = 2.0
bottom_positions = [
    bottom_start_x,
    bottom_start_x + box_width + bottom_spacing,
    bottom_start_x + 2 * (box_width + bottom_spacing)
]

# Helper function to create a step box
def create_step_box(slide, x, y, width, height, color, number, icon, title, description):
    # Main box
    box = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(x), Inches(y), Inches(width), Inches(height)
    )
    box.fill.solid()
    box.fill.fore_color.rgb = color
    box.line.color.rgb = RGBColor(255, 255, 255)
    box.line.width = Pt(3)
    box.shadow.inherit = False
    
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_top = Inches(0.1)
    tf.margin_bottom = Inches(0.1)
    tf.margin_left = Inches(0.15)
    tf.margin_right = Inches(0.15)
    
    # Number badge
    p_number = tf.paragraphs[0]
    p_number.text = f"STEP {number}"
    p_number.font.size = Pt(11)
    p_number.font.bold = True
    p_number.font.color.rgb = RGBColor(255, 255, 255)
    p_number.alignment = PP_ALIGN.CENTER
    p_number.space_after = Pt(4)
    
    # Icon
    p_icon = tf.add_paragraph()
    p_icon.text = icon
    p_icon.font.size = Pt(32)
    p_icon.alignment = PP_ALIGN.CENTER
    p_icon.space_after = Pt(6)
    
    # Title
    p_title = tf.add_paragraph()
    p_title.text = title
    p_title.font.size = Pt(15)
    p_title.font.bold = True
    p_title.font.color.rgb = RGBColor(255, 255, 255)
    p_title.alignment = PP_ALIGN.CENTER
    p_title.space_after = Pt(6)
    
    # Description
    p_desc = tf.add_paragraph()
    p_desc.text = description
    p_desc.font.size = Pt(11)
    p_desc.font.color.rgb = RGBColor(255, 255, 255)
    p_desc.alignment = PP_ALIGN.CENTER
    p_desc.line_spacing = 1.2

# Helper function to create arrows
def create_arrow(slide, x, y, width, color):
    arrow = slide.shapes.add_shape(
        MSO_SHAPE.RIGHT_ARROW,
        Inches(x), Inches(y), Inches(width), Inches(0.3)
    )
    arrow.fill.solid()
    arrow.fill.fore_color.rgb = color
    arrow.line.color.rgb = color
    return arrow

# STEP 1: Data Source
create_step_box(
    slide, top_positions[0], top_y, box_width, box_height,
    colors['source'], 1, "🖥️",
    "Data Source",
    "Servers running 24/7\nCPU, Memory, Disk,\nNetwork performance\nmetrics generated\nevery minute"
)

# Arrow 1
arrow_y = top_y + box_height / 2 - 0.15
create_arrow(slide, top_positions[0] + box_width + 0.05, arrow_y, top_spacing - 0.1, RGBColor(148, 163, 184))

# STEP 2: Data Ingestion
create_step_box(
    slide, top_positions[1], top_y, box_width, box_height,
    colors['ingestion'], 2, "📥",
    "Data Ingestion",
    "Automated collection\nSecure & reliable\nNo manual effort\nContinuous monitoring"
)

# Arrow 2
create_arrow(slide, top_positions[1] + box_width + 0.05, arrow_y, top_spacing - 0.1, RGBColor(148, 163, 184))

# STEP 3: Data Processing
create_step_box(
    slide, top_positions[2], top_y, box_width, box_height,
    colors['processing'], 3, "⚙️",
    "Data Processing",
    "Cleaned & validated\nAggregated by time\nPatterns identified\nReady for analysis"
)

# Arrow 3
create_arrow(slide, top_positions[2] + box_width + 0.05, arrow_y, top_spacing - 0.1, RGBColor(148, 163, 184))

# STEP 4: Intelligence Layer
create_step_box(
    slide, top_positions[3], top_y, box_width, box_height,
    colors['intelligence'], 4, "🤖",
    "Intelligence Layer",
    "AI understands intent\nML finds anomalies\nRules detect issues\nInsights generated"
)

# Curved connector from Step 4 to Step 5
connector_start_x = top_positions[3] + box_width / 2
connector_start_y = top_y + box_height + 0.1
connector_end_x = bottom_positions[0] + box_width / 2
connector_end_y = bottom_y - 0.1

# Create curved path using a line with arrow
mid_y = (connector_start_y + connector_end_y) / 2
curve_line = slide.shapes.add_connector(
    1,  # MSO_CONNECTOR_TYPE.STRAIGHT
    Inches(connector_start_x), Inches(connector_start_y),
    Inches(connector_end_x), Inches(connector_end_y)
)
curve_line.line.color.rgb = RGBColor(148, 163, 184)
curve_line.line.width = Pt(3)

# STEP 5: Knowledge Layer
create_step_box(
    slide, bottom_positions[0], bottom_y, box_width, box_height,
    colors['knowledge'], 5, "📚",
    "Knowledge Layer",
    "Historical patterns\nPast incidents\nBest practices\nReady-to-use insights"
)

# Arrow 5
bottom_arrow_y = bottom_y + box_height / 2 - 0.15
create_arrow(slide, bottom_positions[0] + box_width + 0.1, bottom_arrow_y, bottom_spacing - 0.2, RGBColor(148, 163, 184))

# STEP 6: Chatbot Interface
create_step_box(
    slide, bottom_positions[1], bottom_y, box_width, box_height,
    colors['chatbot'], 6, "💬",
    "Chatbot Interface",
    "Ask in plain English\nGet instant answers\nInteractive charts\nDownload reports"
)

# Arrow 6
create_arrow(slide, bottom_positions[1] + box_width + 0.1, bottom_arrow_y, bottom_spacing - 0.2, RGBColor(148, 163, 184))

# STEP 7: Business Value
create_step_box(
    slide, bottom_positions[2], bottom_y, box_width, box_height,
    colors['value'], 7, "📈",
    "Business Value",
    "Faster decisions\nReduced downtime\nCost optimization\nAutomated insights"
)

# Key Benefits Section at bottom
benefits_y = bottom_y + box_height + 0.4
benefits_box = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(1.0), Inches(benefits_y), Inches(14), Inches(0.9)
)
benefits_box.fill.solid()
benefits_box.fill.fore_color.rgb = RGBColor(241, 245, 249)
benefits_box.line.color.rgb = RGBColor(203, 213, 225)
benefits_box.line.width = Pt(2)

tf_benefits = benefits_box.text_frame
tf_benefits.word_wrap = True
tf_benefits.margin_top = Inches(0.12)
tf_benefits.margin_left = Inches(0.3)
tf_benefits.margin_right = Inches(0.3)

p_benefits_title = tf_benefits.paragraphs[0]
p_benefits_title.text = "WHY IT MATTERS"
p_benefits_title.font.size = Pt(14)
p_benefits_title.font.bold = True
p_benefits_title.font.color.rgb = RGBColor(15, 23, 42)
p_benefits_title.alignment = PP_ALIGN.CENTER
p_benefits_title.space_after = Pt(6)

p_benefits_content = tf_benefits.add_paragraph()
p_benefits_content.text = "From thousands of data points per minute to actionable insights in under 1 second  •  No technical expertise required  •  24/7 intelligent monitoring  •  Proactive problem detection before users are impacted"
p_benefits_content.font.size = Pt(13)
p_benefits_content.font.color.rgb = RGBColor(51, 65, 85)
p_benefits_content.alignment = PP_ALIGN.CENTER
p_benefits_content.line_spacing = 1.3

# Footer tagline
footer_y = 8.5
footer_box = slide.shapes.add_textbox(Inches(0.5), Inches(footer_y), Inches(15), Inches(0.35))
footer_frame = footer_box.text_frame
footer_frame.text = "ServerSense AI Performance Insights: Turning Data into Decisions"
footer_para = footer_frame.paragraphs[0]
footer_para.font.size = Pt(13)
footer_para.font.bold = True
footer_para.font.color.rgb = RGBColor(100, 116, 139)
footer_para.alignment = PP_ALIGN.CENTER

# Save presentation
prs.save('NMON_Data_Journey_Storytelling.pptx')
print("✅ Storytelling presentation created successfully!")
print("📁 File: NMON_Data_Journey_Storytelling.pptx")
print("🎯 Flow-based design showing the complete data journey")
print("👔 Business-friendly language for stakeholders")
