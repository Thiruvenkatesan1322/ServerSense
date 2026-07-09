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

# Background gradient (dark blue to purple)
background = slide.background
fill = background.fill
fill.solid()
fill.fore_color.rgb = RGBColor(15, 23, 42)  # Dark blue

# Title
title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(15), Inches(0.8))
title_frame = title_box.text_frame
title_frame.text = "ServerSense AI Performance Insights: AI-Powered Data Pipeline"
title_para = title_frame.paragraphs[0]
title_para.font.size = Pt(44)
title_para.font.bold = True
title_para.font.color.rgb = RGBColor(255, 255, 255)
title_para.alignment = PP_ALIGN.CENTER

# Subtitle
subtitle_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.95), Inches(15), Inches(0.4))
subtitle_frame = subtitle_box.text_frame
subtitle_frame.text = "From Server Data to Intelligent Insights in <500ms"
subtitle_para = subtitle_frame.paragraphs[0]
subtitle_para.font.size = Pt(18)
subtitle_para.font.italic = True
subtitle_para.font.color.rgb = RGBColor(147, 197, 253)
subtitle_para.alignment = PP_ALIGN.CENTER

# Define colors
color_ingestion = RGBColor(34, 197, 94)      # Green
color_processing = RGBColor(59, 130, 246)     # Blue
color_ai = RGBColor(168, 85, 247)             # Purple
color_retrieval = RGBColor(251, 146, 60)      # Orange
color_output = RGBColor(236, 72, 153)         # Pink

# Flow positions
y_start = 2.0
box_height = 1.1
box_width = 2.6
spacing = 0.15
arrow_y = y_start + box_height / 2

# Step 1: Data Ingestion
step1 = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(0.5), Inches(y_start), Inches(box_width), Inches(box_height)
)
step1.fill.solid()
step1.fill.fore_color.rgb = color_ingestion
step1.line.color.rgb = RGBColor(255, 255, 255)
step1.line.width = Pt(2)
tf1 = step1.text_frame
tf1.text = "📊 DATA INGESTION\n\nNMON Files\n↓\nPython Parser\n↓\nTimescaleDB\n(Hourly Aggregates)"
tf1.paragraphs[0].font.size = Pt(13)
tf1.paragraphs[0].font.bold = True
tf1.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
tf1.paragraphs[0].alignment = PP_ALIGN.CENTER
for para in tf1.paragraphs[1:]:
    para.font.size = Pt(11)
    para.font.color.rgb = RGBColor(255, 255, 255)
    para.alignment = PP_ALIGN.CENTER

# Arrow 1
arrow1 = slide.shapes.add_shape(
    MSO_SHAPE.RIGHT_ARROW,
    Inches(0.5 + box_width + spacing), Inches(arrow_y - 0.15), Inches(0.5), Inches(0.3)
)
arrow1.fill.solid()
arrow1.fill.fore_color.rgb = RGBColor(255, 255, 255)
arrow1.line.color.rgb = RGBColor(255, 255, 255)

# Step 2: Vector DB
step2 = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(3.75), Inches(y_start), Inches(box_width), Inches(box_height)
)
step2.fill.solid()
step2.fill.fore_color.rgb = color_processing
step2.line.color.rgb = RGBColor(255, 255, 255)
step2.line.width = Pt(2)
tf2 = step2.text_frame
tf2.text = "🧠 VECTOR DB\n\nChromaDB\n11D Embeddings\n\n3 Collections:\nPatterns &\nIncidents"
tf2.paragraphs[0].font.size = Pt(13)
tf2.paragraphs[0].font.bold = True
tf2.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
tf2.paragraphs[0].alignment = PP_ALIGN.CENTER
for para in tf2.paragraphs[1:]:
    para.font.size = Pt(11)
    para.font.color.rgb = RGBColor(255, 255, 255)
    para.alignment = PP_ALIGN.CENTER

# Arrow 2
arrow2 = slide.shapes.add_shape(
    MSO_SHAPE.RIGHT_ARROW,
    Inches(3.75 + box_width + spacing), Inches(arrow_y - 0.15), Inches(0.5), Inches(0.3)
)
arrow2.fill.solid()
arrow2.fill.fore_color.rgb = RGBColor(255, 255, 255)
arrow2.line.color.rgb = RGBColor(255, 255, 255)

# Step 3: User Query + AI
step3 = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(7.0), Inches(y_start), Inches(box_width), Inches(box_height)
)
step3.fill.solid()
step3.fill.fore_color.rgb = color_ai
step3.line.color.rgb = RGBColor(255, 255, 255)
step3.line.width = Pt(2)
tf3 = step3.text_frame
tf3.text = "🤖 AI PROCESSING\n\nUser Query\n↓\nOllama Model\n(Intent Detection)\n↓\n9 Intent Types"
tf3.paragraphs[0].font.size = Pt(13)
tf3.paragraphs[0].font.bold = True
tf3.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
tf3.paragraphs[0].alignment = PP_ALIGN.CENTER
for para in tf3.paragraphs[1:]:
    para.font.size = Pt(11)
    para.font.color.rgb = RGBColor(255, 255, 255)
    para.alignment = PP_ALIGN.CENTER

# Arrow 3
arrow3 = slide.shapes.add_shape(
    MSO_SHAPE.RIGHT_ARROW,
    Inches(7.0 + box_width + spacing), Inches(arrow_y - 0.15), Inches(0.5), Inches(0.3)
)
arrow3.fill.solid()
arrow3.fill.fore_color.rgb = RGBColor(255, 255, 255)
arrow3.line.color.rgb = RGBColor(255, 255, 255)

# Step 4: Data Retrieval
step4 = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(10.25), Inches(y_start), Inches(box_width), Inches(box_height)
)
step4.fill.solid()
step4.fill.fore_color.rgb = color_retrieval
step4.line.color.rgb = RGBColor(255, 255, 255)
step4.line.width = Pt(2)
tf4 = step4.text_frame
tf4.text = "🔍 QUERY ENGINE\n\nDjango ORM\nTimescaleDB Query\nVector Search\n\nCSV Export"
tf4.paragraphs[0].font.size = Pt(13)
tf4.paragraphs[0].font.bold = True
tf4.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
tf4.paragraphs[0].alignment = PP_ALIGN.CENTER
for para in tf4.paragraphs[1:]:
    para.font.size = Pt(11)
    para.font.color.rgb = RGBColor(255, 255, 255)
    para.alignment = PP_ALIGN.CENTER

# Arrow 4
arrow4 = slide.shapes.add_shape(
    MSO_SHAPE.RIGHT_ARROW,
    Inches(10.25 + box_width + spacing), Inches(arrow_y - 0.15), Inches(0.5), Inches(0.3)
)
arrow4.fill.solid()
arrow4.fill.fore_color.rgb = RGBColor(255, 255, 255)
arrow4.line.color.rgb = RGBColor(255, 255, 255)

# Step 5: Output
step5 = slide.shapes.add_shape(
    MSO_SHAPE.ROUNDED_RECTANGLE,
    Inches(13.5), Inches(y_start), Inches(box_width), Inches(box_height)
)
step5.fill.solid()
step5.fill.fore_color.rgb = color_output
step5.line.color.rgb = RGBColor(255, 255, 255)
step5.line.width = Pt(2)
tf5 = step5.text_frame
tf5.text = "📈 VISUAL OUTPUT\n\nJSON Response\n↓\nECharts Graphs\nText Analysis\nCSV Downloads"
tf5.paragraphs[0].font.size = Pt(13)
tf5.paragraphs[0].font.bold = True
tf5.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
tf5.paragraphs[0].alignment = PP_ALIGN.CENTER
for para in tf5.paragraphs[1:]:
    para.font.size = Pt(11)
    para.font.color.rgb = RGBColor(255, 255, 255)
    para.alignment = PP_ALIGN.CENTER

# Bottom section - Key Metrics
metrics_y = y_start + box_height + 0.6

# Metric boxes
metrics = [
    ("⚡ Response Time", "<500ms", RGBColor(34, 197, 94)),
    ("🗄️ Database", "TimescaleDB", RGBColor(59, 130, 246)),
    ("🤖 AI Model", "Ollama Gemma3", RGBColor(168, 85, 247)),
    ("📊 Metrics", "CPU/Mem/Disk/Net", RGBColor(251, 146, 60)),
    ("💾 Export", "50K Rows/CSV", RGBColor(236, 72, 153))
]

metric_width = 2.8
metric_spacing = 0.3
start_x = 0.7

for i, (label, value, color) in enumerate(metrics):
    x_pos = start_x + i * (metric_width + metric_spacing)
    
    metric_box = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(x_pos), Inches(metrics_y), Inches(metric_width), Inches(0.8)
    )
    metric_box.fill.solid()
    metric_box.fill.fore_color.rgb = color
    metric_box.line.color.rgb = RGBColor(255, 255, 255)
    metric_box.line.width = Pt(1.5)
    
    tf_metric = metric_box.text_frame
    tf_metric.text = f"{label}\n{value}"
    tf_metric.paragraphs[0].font.size = Pt(12)
    tf_metric.paragraphs[0].font.bold = True
    tf_metric.paragraphs[0].font.color.rgb = RGBColor(255, 255, 255)
    tf_metric.paragraphs[0].alignment = PP_ALIGN.CENTER
    tf_metric.paragraphs[1].font.size = Pt(14)
    tf_metric.paragraphs[1].font.bold = True
    tf_metric.paragraphs[1].font.color.rgb = RGBColor(255, 255, 255)
    tf_metric.paragraphs[1].alignment = PP_ALIGN.CENTER

# Bottom tech stack
tech_y = metrics_y + 1.1
tech_box = slide.shapes.add_textbox(Inches(0.5), Inches(tech_y), Inches(15), Inches(0.5))
tech_frame = tech_box.text_frame
tech_frame.text = "Tech Stack: Django 5 • PostgreSQL 16 + TimescaleDB • ChromaDB • Ollama AI • ECharts • REST API"
tech_para = tech_frame.paragraphs[0]
tech_para.font.size = Pt(14)
tech_para.font.bold = True
tech_para.font.color.rgb = RGBColor(203, 213, 225)
tech_para.alignment = PP_ALIGN.CENTER

# Footer
footer_box = slide.shapes.add_textbox(Inches(0.5), Inches(8.3), Inches(15), Inches(0.4))
footer_frame = footer_box.text_frame
footer_frame.text = "Real-time ServerSense AI Performance Analytics with AI-Powered Insights | Django + TimescaleDB + Ollama"
footer_para = footer_frame.paragraphs[0]
footer_para.font.size = Pt(12)
footer_para.font.italic = True
footer_para.font.color.rgb = RGBColor(148, 163, 184)
footer_para.alignment = PP_ALIGN.CENTER

# Save presentation
prs.save('NMON_Performance_Insights_Technical_Flow.pptx')
print("✅ Creative PowerPoint presentation created successfully!")
print("📁 File: NMON_Performance_Insights_Technical_Flow.pptx")
