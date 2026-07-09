from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN
from pptx.dml.color import RGBColor

# Create presentation
prs = Presentation()
prs.slide_width = Inches(10)
prs.slide_height = Inches(7.5)

# Add blank slide
blank_slide_layout = prs.slide_layouts[6]
slide = prs.slides.add_slide(blank_slide_layout)

# Title
title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(9), Inches(0.6))
title_frame = title_box.text_frame
title_frame.text = "ServerSense AI Chatbot - Data Flow Architecture"
title_para = title_frame.paragraphs[0]
title_para.font.size = Pt(32)
title_para.font.bold = True
title_para.font.color.rgb = RGBColor(31, 78, 120)
title_para.alignment = PP_ALIGN.CENTER

# Example query box
example_box = slide.shapes.add_shape(1, Inches(0.5), Inches(1), Inches(4), Inches(0.5))
example_box.fill.solid()
example_box.fill.fore_color.rgb = RGBColor(240, 248, 255)
example_box.line.color.rgb = RGBColor(70, 130, 180)
example_box.line.width = Pt(2)
example_frame = example_box.text_frame
example_frame.text = '💬 User: "Why is server2 slow?"'
example_para = example_frame.paragraphs[0]
example_para.font.size = Pt(16)
example_para.font.bold = True
example_para.alignment = PP_ALIGN.CENTER

# Step 1: Intent Detection
step1_box = slide.shapes.add_shape(1, Inches(0.5), Inches(1.8), Inches(4), Inches(1.2))
step1_box.fill.solid()
step1_box.fill.fore_color.rgb = RGBColor(255, 245, 230)
step1_box.line.color.rgb = RGBColor(255, 140, 0)
step1_box.line.width = Pt(2.5)
step1_frame = step1_box.text_frame
step1_frame.word_wrap = True
step1_text = step1_frame.paragraphs[0]
step1_text.text = "1️⃣ DJANGO INTENT DETECTION"
step1_text.font.size = Pt(14)
step1_text.font.bold = True
step1_text.font.color.rgb = RGBColor(255, 140, 0)

p = step1_frame.add_paragraph()
p.text = "• Keyword: 'why' → ROOT_CAUSE intent"
p.font.size = Pt(11)
p.level = 0

p = step1_frame.add_paragraph()
p.text = "• Extract: server='Sampleserver2'"
p.font.size = Pt(11)

p = step1_frame.add_paragraph()
p.text = "• Metrics: cpu, memory, disk, network"
p.font.size = Pt(11)

# Arrow 1
arrow1 = slide.shapes.add_shape(13, Inches(2.5), Inches(3.1), Inches(0.3), Inches(0.5))
arrow1.fill.solid()
arrow1.fill.fore_color.rgb = RGBColor(100, 100, 100)
arrow1.line.color.rgb = RGBColor(100, 100, 100)

# Step 2: Data Fetching
step2a_box = slide.shapes.add_shape(1, Inches(0.3), Inches(3.8), Inches(2), Inches(1.3))
step2a_box.fill.solid()
step2a_box.fill.fore_color.rgb = RGBColor(230, 244, 255)
step2a_box.line.color.rgb = RGBColor(30, 144, 255)
step2a_box.line.width = Pt(2.5)
step2a_frame = step2a_box.text_frame
step2a_frame.word_wrap = True
step2a_text = step2a_frame.paragraphs[0]
step2a_text.text = "2A️⃣ TIMESCALEDB"
step2a_text.font.size = Pt(13)
step2a_text.font.bold = True
step2a_text.font.color.rgb = RGBColor(30, 144, 255)

p = step2a_frame.add_paragraph()
p.text = "📊 Raw Metrics:"
p.font.size = Pt(10)
p.font.bold = True

p = step2a_frame.add_paragraph()
p.text = "• CPU: 47.8% avg, 100% peak"
p.font.size = Pt(9)

p = step2a_frame.add_paragraph()
p.text = "• Memory: 5.1% avg, 7% peak"
p.font.size = Pt(9)

p = step2a_frame.add_paragraph()
p.text = "• 2013 saturation events"
p.font.size = Pt(9)

step2b_box = slide.shapes.add_shape(1, Inches(2.5), Inches(3.8), Inches(2), Inches(1.3))
step2b_box.fill.solid()
step2b_box.fill.fore_color.rgb = RGBColor(240, 255, 240)
step2b_box.line.color.rgb = RGBColor(34, 139, 34)
step2b_box.line.width = Pt(2.5)
step2b_frame = step2b_box.text_frame
step2b_frame.word_wrap = True
step2b_text = step2b_frame.paragraphs[0]
step2b_text.text = "2B️⃣ VECTOR DB"
step2b_text.font.size = Pt(13)
step2b_text.font.bold = True
step2b_text.font.color.rgb = RGBColor(34, 139, 34)

p = step2b_frame.add_paragraph()
p.text = "🧠 AI Analysis:"
p.font.size = Pt(10)
p.font.bold = True

p = step2b_frame.add_paragraph()
p.text = "• Anomaly detected"
p.font.size = Pt(9)

p = step2b_frame.add_paragraph()
p.text = "• 46% deviation from normal"
p.font.size = Pt(9)

p = step2b_frame.add_paragraph()
p.text = "• Similar incident: #1275"
p.font.size = Pt(9)

# Arrow 2 (combine)
arrow2a = slide.shapes.add_shape(13, Inches(1.3), Inches(5.2), Inches(0.3), Inches(0.4))
arrow2a.fill.solid()
arrow2a.fill.fore_color.rgb = RGBColor(100, 100, 100)
arrow2a.line.color.rgb = RGBColor(100, 100, 100)

arrow2b = slide.shapes.add_shape(13, Inches(3.5), Inches(5.2), Inches(0.3), Inches(0.4))
arrow2b.fill.solid()
arrow2b.fill.fore_color.rgb = RGBColor(100, 100, 100)
arrow2b.line.color.rgb = RGBColor(100, 100, 100)

# Step 3: Combine Data
step3_box = slide.shapes.add_shape(1, Inches(0.5), Inches(5.8), Inches(4), Inches(0.6))
step3_box.fill.solid()
step3_box.fill.fore_color.rgb = RGBColor(255, 250, 240)
step3_box.line.color.rgb = RGBColor(139, 69, 19)
step3_box.line.width = Pt(2)
step3_frame = step3_box.text_frame
step3_text = step3_frame.paragraphs[0]
step3_text.text = "3️⃣ COMBINE: data_summary = metrics + AI insights"
step3_text.font.size = Pt(12)
step3_text.font.bold = True
step3_text.alignment = PP_ALIGN.CENTER

# Arrow 3
arrow3 = slide.shapes.add_shape(13, Inches(5), Inches(2.3), Inches(0.5), Inches(0.3))
arrow3.rotation = 90
arrow3.fill.solid()
arrow3.fill.fore_color.rgb = RGBColor(100, 100, 100)
arrow3.line.color.rgb = RGBColor(100, 100, 100)

# Step 4: Ollama
step4_box = slide.shapes.add_shape(1, Inches(5.5), Inches(1.8), Inches(4), Inches(1.2))
step4_box.fill.solid()
step4_box.fill.fore_color.rgb = RGBColor(248, 231, 255)
step4_box.line.color.rgb = RGBColor(138, 43, 226)
step4_box.line.width = Pt(2.5)
step4_frame = step4_box.text_frame
step4_frame.word_wrap = True
step4_text = step4_frame.paragraphs[0]
step4_text.text = "4️⃣ OLLAMA GEMMA (Formatting Only)"
step4_text.font.size = Pt(13)
step4_text.font.bold = True
step4_text.font.color.rgb = RGBColor(138, 43, 226)

p = step4_frame.add_paragraph()
p.text = "📝 Input: question + data_summary"
p.font.size = Pt(10)

p = step4_frame.add_paragraph()
p.text = "🎯 Intent: ROOT_CAUSE format"
p.font.size = Pt(10)

p = step4_frame.add_paragraph()
p.text = "✨ Output: Natural language explanation"
p.font.size = Pt(10)

# Arrow 4
arrow4 = slide.shapes.add_shape(13, Inches(7.5), Inches(3.1), Inches(0.3), Inches(0.5))
arrow4.fill.solid()
arrow4.fill.fore_color.rgb = RGBColor(100, 100, 100)
arrow4.line.color.rgb = RGBColor(100, 100, 100)

# Step 5: Final Output
step5_box = slide.shapes.add_shape(1, Inches(5.5), Inches(3.8), Inches(4), Inches(1.4))
step5_box.fill.solid()
step5_box.fill.fore_color.rgb = RGBColor(240, 255, 240)
step5_box.line.color.rgb = RGBColor(0, 128, 0)
step5_box.line.width = Pt(3)
step5_frame = step5_box.text_frame
step5_frame.word_wrap = True
step5_text = step5_frame.paragraphs[0]
step5_text.text = "5️⃣ RESPONSE TO USER"
step5_text.font.size = Pt(14)
step5_text.font.bold = True
step5_text.font.color.rgb = RGBColor(0, 128, 0)
step5_text.alignment = PP_ALIGN.CENTER

p = step5_frame.add_paragraph()
p.text = '"Server2 is experiencing slowness due to CPU saturation.'
p.font.size = Pt(9)
p.font.italic = True

p = step5_frame.add_paragraph()
p.text = 'Analysis shows 2013 saturation events with 100% peak CPU,'
p.font.size = Pt(9)
p.font.italic = True

p = step5_frame.add_paragraph()
p.text = 'which is 46% higher than normal patterns. This indicates'
p.font.size = Pt(9)
p.font.italic = True

p = step5_frame.add_paragraph()
p.text = 'sustained CPU pressure causing performance degradation."'
p.font.size = Pt(9)
p.font.italic = True

# Key insight box
insight_box = slide.shapes.add_shape(1, Inches(5.5), Inches(5.4), Inches(4), Inches(0.8))
insight_box.fill.solid()
insight_box.fill.fore_color.rgb = RGBColor(255, 240, 240)
insight_box.line.color.rgb = RGBColor(220, 20, 60)
insight_box.line.width = Pt(2)
insight_frame = insight_box.text_frame
insight_frame.word_wrap = True
insight_text = insight_frame.paragraphs[0]
insight_text.text = "🔑 KEY INSIGHT"
insight_text.font.size = Pt(11)
insight_text.font.bold = True
insight_text.font.color.rgb = RGBColor(220, 20, 60)

p = insight_frame.add_paragraph()
p.text = "Django detects intent → Data sources provide facts → "
p.font.size = Pt(9)

p = insight_frame.add_paragraph()
p.text = "Gemma formats response (does NOT determine intent)"
p.font.size = Pt(9)

# Footer
footer_box = slide.shapes.add_textbox(Inches(0.5), Inches(6.8), Inches(9), Inches(0.4))
footer_frame = footer_box.text_frame
footer_frame.text = "8 Intent Types: metric | trend | comparison | recommendation | troubleshooting | root_cause | alerts | full_analysis"
footer_para = footer_frame.paragraphs[0]
footer_para.font.size = Pt(9)
footer_para.font.color.rgb = RGBColor(100, 100, 100)
footer_para.alignment = PP_ALIGN.CENTER

# Save
prs.save('ServerSense_AI_Chatbot_Flow.pptx')
print("✅ PowerPoint created: ServerSense_AI_Chatbot_Flow.pptx")
