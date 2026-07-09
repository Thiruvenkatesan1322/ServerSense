"""
Chat conversation PDF export service.

Exports a chat session as a branded PDF with:
- ServerSense header + metadata
- Full conversation thread (user + assistant)
- AI insights / follow-ups / anomaly explanations from assistant metadata
- Embedded chart images (if metadata.graph contains image URLs or echarts options)
"""
import os
import re
from datetime import datetime
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether
)


def _make_styles():
    s = getSampleStyleSheet()
    s.add(ParagraphStyle(
        name='ChatTitle', parent=s['Heading1'], fontSize=22,
        textColor=colors.HexColor('#0f766e'), alignment=TA_CENTER, spaceAfter=4
    ))
    s.add(ParagraphStyle(
        name='ChatSubtitle', parent=s['Normal'], fontSize=10,
        textColor=colors.HexColor('#64748b'), alignment=TA_CENTER, spaceAfter=14
    ))
    s.add(ParagraphStyle(
        name='UserBubble', parent=s['Normal'], fontSize=10,
        leading=14, leftIndent=10, rightIndent=10,
        textColor=colors.HexColor('#1f2937'),
        backColor=colors.HexColor('#e0f2fe'),
        borderColor=colors.HexColor('#0284c7'),
        borderWidth=0.5, borderPadding=8, borderRadius=4,
        spaceAfter=8
    ))
    s.add(ParagraphStyle(
        name='AssistantBubble', parent=s['Normal'], fontSize=10,
        leading=14, leftIndent=10, rightIndent=10,
        textColor=colors.HexColor('#1f2937'),
        backColor=colors.HexColor('#f0fdfa'),
        borderColor=colors.HexColor('#0f766e'),
        borderWidth=0.5, borderPadding=8, borderRadius=4,
        spaceAfter=8
    ))
    s.add(ParagraphStyle(
        name='RoleLabel', parent=s['Normal'], fontSize=9,
        textColor=colors.HexColor('#64748b'),
        spaceAfter=2, fontName='Helvetica-Bold'
    ))
    s.add(ParagraphStyle(
        name='InsightTitle', parent=s['Normal'], fontSize=10,
        textColor=colors.HexColor('#0f766e'),
        fontName='Helvetica-Bold', spaceBefore=4, spaceAfter=2
    ))
    s.add(ParagraphStyle(
        name='InsightItem', parent=s['Normal'], fontSize=9,
        leading=12, leftIndent=20, textColor=colors.HexColor('#334155'),
        spaceAfter=2
    ))
    return s


_HTML_TAG = re.compile(r'<[^>]+>')


def _clean_html(text):
    """Strip HTML tags but keep basic structure."""
    if not text:
        return ''
    # Convert <br> to newline
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</p>', '\n\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</div>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</li>', '\n', text, flags=re.IGNORECASE)
    text = _HTML_TAG.sub('', text)
    # Decode common entities
    text = text.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<') \
               .replace('&gt;', '>').replace('&quot;', '"').replace('&#39;', "'")
    return text.strip()


def _escape_for_paragraph(text):
    """Escape text for ReportLab Paragraph."""
    if not text:
        return ''
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _format_timestamp(ts):
    if isinstance(ts, datetime):
        return ts.strftime('%Y-%m-%d %H:%M:%S')
    return str(ts) if ts else ''


def export_chat_to_pdf(output_path, session, messages, user=None):
    """Generate PDF from a chat session.

    session: ChatSession instance (has session_id, title, created_at)
    messages: list of ChatMessage instances (role, content, metadata, created_at)
    user: User instance for metadata
    """
    doc = SimpleDocTemplate(
        output_path, pagesize=letter,
        topMargin=0.5 * inch, bottomMargin=0.5 * inch,
        leftMargin=0.6 * inch, rightMargin=0.6 * inch,
        title=f'ServerSense Chat - {session.title}'
    )
    styles = _make_styles()
    story = []

    # Header
    story.append(Paragraph('ServerSense AI', styles['ChatTitle']))
    story.append(Paragraph('Chat Conversation Export', styles['ChatSubtitle']))

    # Metadata table
    meta_rows = [
        ['Session', session.title or session.session_id],
        ['Created', _format_timestamp(session.created_at)],
        ['Exported', datetime.now().strftime('%Y-%m-%d %H:%M:%S')],
        ['User', user.username if user else 'Unknown'],
        ['Messages', str(len(messages))],
    ]
    meta_table = Table(meta_rows, colWidths=[1.4 * inch, 5.0 * inch])
    meta_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#0f766e')),
        ('TEXTCOLOR', (1, 0), (1, -1), colors.HexColor('#334155')),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 0.3 * inch))

    # Conversation
    story.append(Paragraph('Conversation', styles['Heading2']))
    story.append(Spacer(1, 0.1 * inch))

    for msg in messages:
        role = msg.role
        content = _clean_html(msg.content)
        ts = _format_timestamp(msg.created_at)

        label = 'You' if role == 'user' else 'ServerSense AI'
        bubble_style = styles['UserBubble'] if role == 'user' else styles['AssistantBubble']

        block = [
            Paragraph(f'{label} · {ts}', styles['RoleLabel']),
            Paragraph(_escape_for_paragraph(content), bubble_style),
        ]

        # Add insights from metadata for assistant messages
        if role == 'assistant' and msg.metadata:
            md = msg.metadata if isinstance(msg.metadata, dict) else {}
            insights = _extract_insights(md, styles)
            if insights:
                block.extend(insights)

        story.append(KeepTogether(block))

    story.append(Spacer(1, 0.3 * inch))
    story.append(Paragraph(
        f'Generated by ServerSense AI · {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        styles['ChatSubtitle']
    ))

    doc.build(story)
    return output_path


def _extract_insights(metadata, styles):
    """Pull useful structured info from assistant metadata (graphs, follow-ups, anomalies)."""
    items = []

    # Graph summary
    graph = metadata.get('graph') or metadata.get('chart_data')
    if graph and isinstance(graph, dict):
        title = graph.get('title') or graph.get('chart_title') or 'Chart'
        items.append(Paragraph(f'📊 Chart: {_escape_for_paragraph(str(title))}', styles['InsightTitle']))
        if graph.get('description'):
            items.append(Paragraph(_escape_for_paragraph(str(graph['description'])), styles['InsightItem']))

    # Follow-up questions
    followups = metadata.get('follow_ups') or metadata.get('followup_questions')
    if followups and isinstance(followups, list):
        items.append(Paragraph('💡 Suggested follow-ups:', styles['InsightTitle']))
        for f in followups[:5]:
            items.append(Paragraph('• ' + _escape_for_paragraph(str(f)), styles['InsightItem']))

    # Anomaly explanations / matched incidents
    anomalies = metadata.get('anomalies') or metadata.get('anomaly_matches')
    if anomalies and isinstance(anomalies, list):
        items.append(Paragraph(f'⚠ Anomalies detected: {len(anomalies)}', styles['InsightTitle']))
        for a in anomalies[:5]:
            if isinstance(a, dict):
                desc = a.get('description') or a.get('summary') or str(a)
                items.append(Paragraph('• ' + _escape_for_paragraph(str(desc)[:200]), styles['InsightItem']))

    # Health widget
    health = metadata.get('health_widget') or metadata.get('health')
    if health and isinstance(health, dict):
        score = health.get('score') or health.get('overall')
        if score is not None:
            items.append(Paragraph(f'🩺 Health score: {score}', styles['InsightTitle']))

    # Generic AI insights field
    ai_insights = metadata.get('ai_insights') or metadata.get('insights')
    if ai_insights:
        items.append(Paragraph('🧠 AI insights:', styles['InsightTitle']))
        if isinstance(ai_insights, list):
            for i in ai_insights[:5]:
                items.append(Paragraph('• ' + _escape_for_paragraph(str(i)[:300]), styles['InsightItem']))
        else:
            items.append(Paragraph(_escape_for_paragraph(str(ai_insights)[:500]), styles['InsightItem']))

    if items:
        items.append(Spacer(1, 0.05 * inch))
    return items


def export_anomalies_to_pdf(output_path, server_name, anomalies, matched_incidents=None,
                            baseline=None, user=None):
    """Export an anomaly analysis report.

    anomalies: list of dicts with keys: timestamp, metric, value, severity, description
    matched_incidents: list of dicts with: id, type, similarity, description
    baseline: dict with normal-range values per metric
    """
    doc = SimpleDocTemplate(
        output_path, pagesize=letter,
        topMargin=0.5 * inch, bottomMargin=0.5 * inch,
        leftMargin=0.6 * inch, rightMargin=0.6 * inch,
        title=f'ServerSense Anomaly Report - {server_name}'
    )
    styles = _make_styles()
    story = []

    story.append(Paragraph('ServerSense AI', styles['ChatTitle']))
    story.append(Paragraph(f'Anomaly Detection Report — {server_name}', styles['ChatSubtitle']))

    # Metadata
    meta_rows = [
        ['Server', server_name],
        ['Generated', datetime.now().strftime('%Y-%m-%d %H:%M:%S')],
        ['User', user.username if user else 'System'],
        ['Anomalies', str(len(anomalies))],
        ['Matched incidents', str(len(matched_incidents) if matched_incidents else 0)],
    ]
    meta_table = Table(meta_rows, colWidths=[1.6 * inch, 4.8 * inch])
    meta_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#0f766e')),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 0.3 * inch))

    # Anomalies table
    if anomalies:
        story.append(Paragraph('Detected Anomalies', styles['Heading2']))
        story.append(Spacer(1, 0.1 * inch))

        a_rows = [['Time', 'Metric', 'Value', 'Severity', 'Baseline']]
        for a in anomalies[:50]:
            ts = a.get('timestamp', '')
            metric = a.get('metric', '-')
            value = a.get('value', '-')
            severity = a.get('severity', a.get('level', '-'))
            base = ''
            if baseline and metric in baseline:
                b = baseline[metric]
                base = f"{b.get('avg', '-')} (±{b.get('stddev', '-')})"
            a_rows.append([str(ts), str(metric), str(value), str(severity), base])

        a_table = Table(a_rows, colWidths=[1.4*inch, 1.0*inch, 0.9*inch, 1.0*inch, 2.1*inch])
        a_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0f766e')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#cbd5e1')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(a_table)
        story.append(Spacer(1, 0.3 * inch))

    # Matched incidents
    if matched_incidents:
        story.append(Paragraph('Matched Historical Incidents', styles['Heading2']))
        story.append(Spacer(1, 0.1 * inch))

        m_rows = [['Incident ID', 'Type', 'Similarity', 'Description']]
        for m in matched_incidents[:30]:
            m_rows.append([
                str(m.get('id', '-')),
                str(m.get('type', '-')),
                f"{m.get('similarity', 0):.1%}" if isinstance(m.get('similarity'), (int, float)) else str(m.get('similarity', '-')),
                str(m.get('description', '-'))[:120],
            ])

        m_table = Table(m_rows, colWidths=[1.0*inch, 1.2*inch, 1.0*inch, 3.2*inch])
        m_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f97316')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#cbd5e1')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#fff7ed')]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(m_table)

    story.append(Spacer(1, 0.3 * inch))
    story.append(Paragraph(
        f'Generated by ServerSense AI · {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        styles['ChatSubtitle']
    ))

    doc.build(story)
    return output_path
