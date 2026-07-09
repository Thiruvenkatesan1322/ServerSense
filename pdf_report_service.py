"""
PDF Report Generation Service for ServerSense AI Performance Monitoring
Generates executive summary reports with graphs, metrics, anomalies, and daily breakdowns.
"""
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak, Image
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from datetime import datetime
import matplotlib.pyplot as plt
import matplotlib
matplotlib.use('Agg')  # Non-interactive backend
import io
import os


class NmonPDFReport:
    """Generate PDF performance reports with executive summary and graphs."""
    
    def __init__(self, output_path: str, title: str = "Server Performance Report"):
        """
        Initialize PDF report generator.
        
        Args:
            output_path: Path where PDF will be saved
            title: Report title
        """
        self.output_path = output_path
        self.title = title
        self.doc = SimpleDocTemplate(
            output_path,
            pagesize=letter,
            topMargin=0.5*inch,
            bottomMargin=0.5*inch,
            leftMargin=0.6*inch,
            rightMargin=0.6*inch
        )
        self.story = []
        self.styles = getSampleStyleSheet()
        self._setup_custom_styles()
        
    def _setup_custom_styles(self):
        """Setup custom paragraph styles."""
        self.styles.add(ParagraphStyle(
            name='CustomTitle',
            parent=self.styles['Heading1'],
            fontSize=22,
            textColor=colors.HexColor('#0f766e'),
            spaceAfter=6,
            alignment=TA_CENTER,
            leading=28
        ))
        
        self.styles.add(ParagraphStyle(
            name='Subtitle',
            parent=self.styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#64748b'),
            spaceAfter=20,
            alignment=TA_CENTER
        ))
        
        self.styles.add(ParagraphStyle(
            name='CustomHeading',
            parent=self.styles['Heading2'],
            fontSize=14,
            textColor=colors.HexColor('#0f766e'),
            spaceAfter=10,
            spaceBefore=16,
            borderWidth=1,
            borderColor=colors.HexColor('#0f766e'),
            borderPadding=4
        ))
        
        self.styles.add(ParagraphStyle(
            name='SectionHeading',
            parent=self.styles['Heading3'],
            fontSize=12,
            textColor=colors.HexColor('#334155'),
            spaceAfter=8,
            spaceBefore=12
        ))
        
        self.styles.add(ParagraphStyle(
            name='ExecutiveSummary',
            parent=self.styles['Normal'],
            fontSize=10,
            leading=14,
            spaceAfter=6
        ))
        
        self.styles.add(ParagraphStyle(
            name='FindingItem',
            parent=self.styles['Normal'],
            fontSize=10,
            leading=13,
            leftIndent=15,
            spaceAfter=3
        ))
    
    def _add_page_number(self, canvas, doc):
        """Add page numbers and footer line to each page."""
        canvas.saveState()
        # Footer line
        canvas.setStrokeColor(colors.HexColor('#e2e8f0'))
        canvas.setLineWidth(0.5)
        canvas.line(0.6*inch, 0.45*inch, letter[0] - 0.6*inch, 0.45*inch)
        # Page number
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(colors.HexColor('#94a3b8'))
        canvas.drawRightString(letter[0] - 0.6*inch, 0.3*inch, f"Page {doc.page}")
        canvas.drawString(0.6*inch, 0.3*inch, "ServerSense AI Performance Monitoring System")
        canvas.restoreState()
    
    def add_header(self, hostname: str, date_range: str):
        """Add report header with title and metadata."""
        # Title
        title = Paragraph(self.title, self.styles['CustomTitle'])
        self.story.append(title)
        
        # Subtitle
        subtitle = Paragraph(
            f"Generated on {datetime.now().strftime('%B %d, %Y at %H:%M:%S')}",
            self.styles['Subtitle']
        )
        self.story.append(subtitle)
        
        # Divider line
        divider_data = [['', '']]
        divider = Table(divider_data, colWidths=[6.8*inch, 0])
        divider.setStyle(TableStyle([
            ('LINEBELOW', (0, 0), (0, 0), 1.5, colors.HexColor('#0f766e')),
        ]))
        self.story.append(divider)
        self.story.append(Spacer(1, 0.15*inch))
        
        # Metadata table
        metadata = [
            ['Server:', hostname],
            ['Period:', date_range],
            ['Report Type:', 'Executive Performance Summary']
        ]
        
        meta_table = Table(metadata, colWidths=[1.5*inch, 5*inch])
        meta_table.setStyle(TableStyle([
            ('FONT', (0, 0), (-1, -1), 'Helvetica', 10),
            ('FONT', (0, 0), (0, -1), 'Helvetica-Bold', 10),
            ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#0f766e')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
        ]))
        
        self.story.append(meta_table)
        self.story.append(Spacer(1, 0.2*inch))
    
    def add_executive_summary(self, summary_data: dict):
        """
        Add executive summary section with health score box.
        
        Args:
            summary_data: Dict with keys:
                - overall_health: str ('Healthy', 'Warning', 'Critical')
                - health_score: int (0-100)
                - key_findings: list of strings
                - recommendations: list of strings
        """
        heading = Paragraph("Executive Summary", self.styles['CustomHeading'])
        self.story.append(heading)
        
        # Health score box
        health_score = summary_data.get('health_score', 0)
        overall_health = summary_data.get('overall_health', 'N/A')
        
        if health_score >= 75:
            score_color = '#16a34a'
            score_bg = '#f0fdf4'
        elif health_score >= 50:
            score_color = '#d97706'
            score_bg = '#fffbeb'
        else:
            score_color = '#dc2626'
            score_bg = '#fef2f2'
        
        health_data = [[
            Paragraph(
                f'<font size="20" color="{score_color}"><b>{health_score}</b></font>'
                f'<font size="10" color="{score_color}">/100</font>',
                self.styles['ExecutiveSummary']
            ),
            Paragraph(
                f'<font size="12" color="{score_color}"><b>{overall_health}</b></font><br/>'
                f'<font size="9" color="#64748b">Overall Server Health Status</font>',
                self.styles['ExecutiveSummary']
            )
        ]]
        
        health_table = Table(health_data, colWidths=[1.5*inch, 5*inch])
        health_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(score_bg)),
            ('BOX', (0, 0), (-1, -1), 1, colors.HexColor(score_color)),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (0, 0), 'CENTER'),
            ('LEFTPADDING', (0, 0), (-1, -1), 12),
            ('RIGHTPADDING', (0, 0), (-1, -1), 12),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        
        self.story.append(health_table)
        self.story.append(Spacer(1, 0.15*inch))
        
        # Key findings
        if summary_data.get('key_findings'):
            findings_heading = Paragraph(
                '<b>Key Findings</b>', self.styles['SectionHeading']
            )
            self.story.append(findings_heading)
            
            for finding in summary_data['key_findings']:
                bullet = Paragraph(
                    f'<bullet>&bull;</bullet> {finding}',
                    self.styles['FindingItem']
                )
                self.story.append(bullet)
            
            self.story.append(Spacer(1, 0.1*inch))
        
        # Recommendations
        if summary_data.get('recommendations'):
            rec_heading = Paragraph(
                '<b>Recommendations</b>', self.styles['SectionHeading']
            )
            self.story.append(rec_heading)
            
            for i, rec in enumerate(summary_data['recommendations'], 1):
                bullet = Paragraph(
                    f'<bullet>{i}.</bullet> {rec}',
                    self.styles['FindingItem']
                )
                self.story.append(bullet)
        
        self.story.append(Spacer(1, 0.2*inch))
    
    def add_metrics_table(self, metrics_data: dict, title: str = "Performance Metrics Summary"):
        """
        Add metrics summary table with color-coded status.
        
        Args:
            metrics_data: Dict with metric categories and values
            title: Section title
        """
        heading = Paragraph(title, self.styles['CustomHeading'])
        self.story.append(heading)
        
        # Build table data
        table_data = [['Metric', 'Average', 'Peak', 'Status']]
        
        for category, values in metrics_data.items():
            avg = values.get('average', 'N/A')
            peak = values.get('peak', 'N/A')
            status_val = values.get('status', 'Normal')
            
            # Format numbers
            if isinstance(avg, (int, float)):
                avg = f"{avg:.1f}%"
            if isinstance(peak, (int, float)):
                peak = f"{peak:.1f}%"
            
            table_data.append([category.upper(), avg, peak, status_val])
        
        # Create table
        table = Table(table_data, colWidths=[1.8*inch, 1.5*inch, 1.5*inch, 1.8*inch])
        
        style_commands = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0f766e')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 11),
            ('FONT', (0, 1), (-1, -1), 'Helvetica', 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 10),
            ('TOPPADDING', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 7),
            ('TOPPADDING', (0, 1), (-1, -1), 7),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e1')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
        ]
        
        # Color status cells based on value
        for i, row in enumerate(table_data[1:], 1):
            status_text = row[3]
            if status_text == 'Critical':
                style_commands.append(('TEXTCOLOR', (3, i), (3, i), colors.HexColor('#dc2626')))
                style_commands.append(('FONT', (3, i), (3, i), 'Helvetica-Bold', 10))
            elif status_text == 'Warning':
                style_commands.append(('TEXTCOLOR', (3, i), (3, i), colors.HexColor('#d97706')))
                style_commands.append(('FONT', (3, i), (3, i), 'Helvetica-Bold', 10))
            else:
                style_commands.append(('TEXTCOLOR', (3, i), (3, i), colors.HexColor('#16a34a')))
        
        table.setStyle(TableStyle(style_commands))
        
        self.story.append(table)
        self.story.append(Spacer(1, 0.2*inch))
    
    def add_chart_from_data(self, data: dict, chart_title: str):
        """
        Add a line chart from time-series data with average line and area fill.
        
        Args:
            data: Dict with 'labels' (x-axis) and 'values' (y-axis)
            chart_title: Chart title
        """
        # Create matplotlib chart
        fig, ax = plt.subplots(figsize=(7, 2.8))
        
        labels = data.get('labels', [])
        values = data.get('values', [])
        
        # Plot line with area fill
        ax.plot(labels, values, color='#0f766e', linewidth=2, marker='o', markersize=4, zorder=5)
        ax.fill_between(range(len(values)), values, alpha=0.1, color='#0f766e')
        
        # Add average line
        if values:
            avg_val = sum(values) / len(values)
            ax.axhline(y=avg_val, color='#94a3b8', linestyle='--', linewidth=1, alpha=0.7, label=f'Avg: {avg_val:.1f}')
            ax.legend(fontsize=8, loc='upper right')
        
        ax.set_xlabel('Date', fontsize=9, color='#475569')
        ax.set_ylabel(data.get('y_label', 'Value'), fontsize=9, color='#475569')
        ax.set_title(chart_title, fontsize=11, color='#0f766e', fontweight='bold', pad=10)
        ax.grid(True, alpha=0.2, linestyle='--')
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        
        plt.xticks(rotation=45, ha='right', fontsize=7)
        plt.yticks(fontsize=8)
        plt.tight_layout()
        
        # Save to buffer
        img_buffer = io.BytesIO()
        plt.savefig(img_buffer, format='png', dpi=150, bbox_inches='tight', facecolor='white')
        img_buffer.seek(0)
        plt.close(fig)
        
        # Add to PDF
        img = Image(img_buffer, width=6.5*inch, height=2.5*inch)
        self.story.append(img)
        self.story.append(Spacer(1, 0.15*inch))
    
    def add_multi_metric_chart(self, metrics: dict, chart_title: str = "All Metrics Overview"):
        """
        Add a combined chart showing multiple metrics on one plot.
        
        Args:
            metrics: Dict where keys are metric names and values are dicts with 'labels' and 'values'
            chart_title: Chart title
        """
        heading = Paragraph(chart_title, self.styles['CustomHeading'])
        self.story.append(heading)
        
        fig, ax = plt.subplots(figsize=(7, 3.2))
        
        metric_colors = {
            'CPU': '#0f766e',
            'Memory': '#2563eb',
            'Disk': '#d97706',
            'Network': '#7c3aed'
        }
        
        for metric_name, data in metrics.items():
            labels = data.get('labels', [])
            values = data.get('values', [])
            color = metric_colors.get(metric_name, '#64748b')
            ax.plot(labels, values, color=color, linewidth=1.8, marker='o',
                    markersize=3, label=metric_name, alpha=0.85)
        
        ax.set_xlabel('Date', fontsize=9, color='#475569')
        ax.set_ylabel('Usage (%)', fontsize=9, color='#475569')
        ax.set_title(chart_title, fontsize=11, color='#0f766e', fontweight='bold', pad=10)
        ax.grid(True, alpha=0.2, linestyle='--')
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        ax.legend(fontsize=8, loc='upper right', framealpha=0.9)
        
        plt.xticks(rotation=45, ha='right', fontsize=7)
        plt.yticks(fontsize=8)
        plt.tight_layout()
        
        img_buffer = io.BytesIO()
        plt.savefig(img_buffer, format='png', dpi=150, bbox_inches='tight', facecolor='white')
        img_buffer.seek(0)
        plt.close(fig)
        
        img = Image(img_buffer, width=6.5*inch, height=2.8*inch)
        self.story.append(img)
        self.story.append(Spacer(1, 0.15*inch))
    
    def add_comparison_chart(self, comparison_data: dict, title: str):
        """
        Add a comparison bar chart (multi-server or two-period).
        
        Args:
            comparison_data: Dict with 'categories' and either:
                - 'current'/'previous' for two-period comparison
                - 'servers' dict for multi-server comparison
            title: Chart title
        """
        heading = Paragraph(title, self.styles['CustomHeading'])
        self.story.append(heading)
        
        fig, ax = plt.subplots(figsize=(7, 3.2))
        
        categories = comparison_data.get('categories', [])
        
        if 'servers' in comparison_data:
            server_colors = ['#0f766e', '#2563eb', '#d97706', '#7c3aed', '#dc2626']
            servers = comparison_data['servers']
            num_servers = len(servers)
            width = 0.7 / max(num_servers, 1)
            
            for i, (server_name, values) in enumerate(servers.items()):
                x_positions = [x + (i - num_servers/2 + 0.5) * width for x in range(len(categories))]
                color = server_colors[i % len(server_colors)]
                ax.bar(x_positions, values, width, label=server_name, color=color, alpha=0.85)
        else:
            current = comparison_data.get('current', [])
            previous = comparison_data.get('previous', [])
            x = range(len(categories))
            width = 0.35
            ax.bar([i - width/2 for i in x], previous, width, label='Previous', color='#94a3b8', alpha=0.8)
            ax.bar([i + width/2 for i in x], current, width, label='Current', color='#0f766e', alpha=0.85)
        
        ax.set_xlabel('Metrics', fontsize=9, color='#475569')
        ax.set_ylabel('Usage (%)', fontsize=9, color='#475569')
        ax.set_title(title, fontsize=11, color='#0f766e', fontweight='bold', pad=10)
        ax.set_xticks(range(len(categories)))
        ax.set_xticklabels(categories, rotation=30, ha='right', fontsize=9)
        ax.legend(fontsize=8, loc='upper right')
        ax.grid(True, alpha=0.2, axis='y', linestyle='--')
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        
        plt.tight_layout()
        
        img_buffer = io.BytesIO()
        plt.savefig(img_buffer, format='png', dpi=150, bbox_inches='tight', facecolor='white')
        img_buffer.seek(0)
        plt.close(fig)
        
        img = Image(img_buffer, width=6.5*inch, height=2.8*inch)
        self.story.append(img)
        self.story.append(Spacer(1, 0.15*inch))
    
    def add_anomaly_section(self, anomalies: list):
        """
        Add anomaly/alert section to the report.
        
        Args:
            anomalies: List of dicts with keys:
                - metric: str (e.g., 'CPU')
                - time: str (timestamp)
                - value: float
                - threshold: float
                - severity: str ('Warning' or 'Critical')
        """
        heading = Paragraph("Anomalies &amp; Alerts", self.styles['CustomHeading'])
        self.story.append(heading)
        
        if not anomalies:
            no_anomalies = Paragraph(
                "No significant anomalies detected during the reporting period.",
                self.styles['ExecutiveSummary']
            )
            self.story.append(no_anomalies)
            self.story.append(Spacer(1, 0.2*inch))
            return
        
        critical_count = sum(1 for a in anomalies if a.get('severity') == 'Critical')
        warning_count = sum(1 for a in anomalies if a.get('severity') == 'Warning')
        
        summary_text = f"Detected <b>{len(anomalies)}</b> anomalies"
        parts = []
        if critical_count > 0:
            parts.append(f"<font color='#dc2626'><b>{critical_count} Critical</b></font>")
        if warning_count > 0:
            parts.append(f"<font color='#d97706'><b>{warning_count} Warning</b></font>")
        if parts:
            summary_text += f" ({', '.join(parts)})"
        
        self.story.append(Paragraph(summary_text, self.styles['ExecutiveSummary']))
        self.story.append(Spacer(1, 0.1*inch))
        
        # Anomaly table (show up to 15)
        table_data = [['Time', 'Metric', 'Value', 'Threshold', 'Severity']]
        
        for anomaly in anomalies[:15]:
            severity = anomaly.get('severity', 'Warning')
            table_data.append([
                str(anomaly.get('time', 'N/A')),
                anomaly.get('metric', 'N/A'),
                f"{anomaly.get('value', 0):.1f}%",
                f"{anomaly.get('threshold', 0):.0f}%",
                severity
            ])
        
        if len(anomalies) > 15:
            table_data.append(['...', f'+{len(anomalies) - 15} more', '', '', ''])
        
        table = Table(table_data, colWidths=[1.8*inch, 1.2*inch, 1*inch, 1*inch, 1.2*inch])
        
        style_commands = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#7f1d1d')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 9),
            ('FONT', (0, 1), (-1, -1), 'Helvetica', 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e2e8f0')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#fef2f2')]),
        ]
        
        for i, row in enumerate(table_data[1:], 1):
            if row[4] == 'Critical':
                style_commands.append(('TEXTCOLOR', (4, i), (4, i), colors.HexColor('#dc2626')))
                style_commands.append(('FONT', (4, i), (4, i), 'Helvetica-Bold', 8))
            elif row[4] == 'Warning':
                style_commands.append(('TEXTCOLOR', (4, i), (4, i), colors.HexColor('#d97706')))
        
        table.setStyle(TableStyle(style_commands))
        self.story.append(table)
        self.story.append(Spacer(1, 0.2*inch))
    
    def add_daily_breakdown_table(self, daily_data: list):
        """
        Add daily breakdown table showing day-by-day performance.
        
        Args:
            daily_data: List of dicts with keys:
                - date, cpu_avg, mem_avg, disk_read_gb, disk_write_gb, category
        """
        heading = Paragraph("Daily Performance Breakdown", self.styles['CustomHeading'])
        self.story.append(heading)
        
        if not daily_data:
            self.story.append(Paragraph(
                "No daily breakdown data available.",
                self.styles['ExecutiveSummary']
            ))
            return
        
        table_data = [['Date', 'CPU Avg', 'Memory Avg', 'Disk Read', 'Disk Write', 'Category']]
        
        for day in daily_data:
            table_data.append([
                str(day.get('date', 'N/A')),
                f"{day.get('cpu_avg', 0):.1f}%",
                f"{day.get('mem_avg', 0):.1f}%",
                f"{day.get('disk_read_gb', 0):.2f} GB",
                f"{day.get('disk_write_gb', 0):.2f} GB",
                day.get('category', 'N/A')
            ])
        
        col_widths = [1.2*inch, 0.9*inch, 1*inch, 1*inch, 1*inch, 1*inch]
        table = Table(table_data, colWidths=col_widths)
        
        style_commands = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e293b')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 9),
            ('FONT', (0, 1), (-1, -1), 'Helvetica', 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e1')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
        ]
        
        for i, row in enumerate(table_data[1:], 1):
            category = row[5]
            if category == 'High':
                style_commands.append(('TEXTCOLOR', (5, i), (5, i), colors.HexColor('#dc2626')))
                style_commands.append(('FONT', (5, i), (5, i), 'Helvetica-Bold', 8))
            elif category == 'Moderate':
                style_commands.append(('TEXTCOLOR', (5, i), (5, i), colors.HexColor('#d97706')))
            else:
                style_commands.append(('TEXTCOLOR', (5, i), (5, i), colors.HexColor('#16a34a')))
        
        table.setStyle(TableStyle(style_commands))
        self.story.append(table)
        self.story.append(Spacer(1, 0.2*inch))
    
    def add_page_break(self):
        """Add a page break."""
        self.story.append(PageBreak())
    
    def add_footer_note(self, note: str):
        """Add a footer note at the end of the report."""
        self.story.append(Spacer(1, 0.3*inch))
        
        divider_data = [['', '']]
        divider = Table(divider_data, colWidths=[6.8*inch, 0])
        divider.setStyle(TableStyle([
            ('LINEBELOW', (0, 0), (0, 0), 0.5, colors.HexColor('#e2e8f0')),
        ]))
        self.story.append(divider)
        self.story.append(Spacer(1, 0.1*inch))
        
        footer_style = ParagraphStyle(
            name='FooterNote',
            parent=self.styles['Normal'],
            fontSize=8,
            textColor=colors.HexColor('#94a3b8'),
            alignment=TA_CENTER
        )
        
        footer = Paragraph(note, footer_style)
        self.story.append(footer)
    
    def build(self):
        """Build and save the PDF document with page numbers."""
        self.doc.build(
            self.story,
            onFirstPage=self._add_page_number,
            onLaterPages=self._add_page_number
        )
        return self.output_path


if __name__ == "__main__":
    # Test PDF generation
    print("Testing PDF Report Generation...")
    
    report = NmonPDFReport("test_report.pdf", "Server Performance Report")
    
    report.add_header("Sampleserver1", "2026-01-01 to 2026-01-10")
    
    report.add_executive_summary({
        'overall_health': 'Healthy',
        'health_score': 85,
        'key_findings': [
            'CPU usage averaging 35%, well within normal range',
            'Memory utilization stable at 45%',
            'No critical alerts detected during the period'
        ],
        'recommendations': [
            'Continue monitoring disk I/O patterns',
            'Consider upgrading memory if usage exceeds 80%'
        ]
    })
    
    report.add_metrics_table({
        'cpu': {'average': 35.2, 'peak': 78.5, 'status': 'Normal'},
        'memory': {'average': 45.1, 'peak': 62.3, 'status': 'Normal'},
        'disk': {'average': 12.5, 'peak': 45.2, 'status': 'Normal'},
        'network': {'average': 23.4, 'peak': 89.1, 'status': 'Warning'}
    })
    
    report.add_anomaly_section([
        {'time': '2026-01-03 14:00', 'metric': 'CPU', 'value': 92.5, 'threshold': 80, 'severity': 'Critical'},
        {'time': '2026-01-05 09:00', 'metric': 'Memory', 'value': 78.3, 'threshold': 75, 'severity': 'Warning'},
    ])
    
    report.add_chart_from_data({
        'labels': ['Jan 1', 'Jan 2', 'Jan 3', 'Jan 4', 'Jan 5'],
        'values': [35, 42, 38, 45, 40],
        'y_label': 'CPU %'
    }, "CPU Usage Trend")
    
    report.add_footer_note("Generated by ServerSense AI Performance Monitoring System")
    
    output = report.build()
    print(f"Test report generated: {output}")
