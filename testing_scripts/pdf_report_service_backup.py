"""
PDF Report Generation Service for ServerSense AI Performance Monitoring
Generates executive summary reports with graphs and metrics.
"""
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak, Image
from reportlab.graphics.shapes import Drawing
from reportlab.graphics.charts.linecharts import HorizontalLineChart
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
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
        self.doc = SimpleDocTemplate(output_path, pagesize=letter)
        self.story = []
        self.styles = getSampleStyleSheet()
        self._setup_custom_styles()
        
    def _setup_custom_styles(self):
        """Setup custom paragraph styles."""
        self.styles.add(ParagraphStyle(
            name='CustomTitle',
            parent=self.styles['Heading1'],
            fontSize=24,
            textColor=colors.HexColor('#0f766e'),
            spaceAfter=30,
            alignment=TA_CENTER
        ))
        
        self.styles.add(ParagraphStyle(
            name='CustomHeading',
            parent=self.styles['Heading2'],
            fontSize=16,
            textColor=colors.HexColor('#0f766e'),
            spaceAfter=12,
            spaceBefore=12
        ))
        
        self.styles.add(ParagraphStyle(
            name='ExecutiveSummary',
            parent=self.styles['Normal'],
            fontSize=11,
            leading=14,
            spaceAfter=10
        ))
    
    def add_header(self, hostname: str, date_range: str):
        """Add report header with title and metadata."""
        # Title
        title = Paragraph(self.title, self.styles['CustomTitle'])
        self.story.append(title)
        
        # Metadata table
        metadata = [
            ['Server:', hostname],
            ['Period:', date_range],
            ['Generated:', datetime.now().strftime('%Y-%m-%d %H:%M:%S')]
        ]
        
        meta_table = Table(metadata, colWidths=[1.5*inch, 5*inch])
        meta_table.setStyle(TableStyle([
            ('FONT', (0, 0), (-1, -1), 'Helvetica', 10),
            ('FONT', (0, 0), (0, -1), 'Helvetica-Bold', 10),
            ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#0f766e')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        
        self.story.append(meta_table)
        self.story.append(Spacer(1, 0.3*inch))
    
    def add_executive_summary(self, summary_data: dict):
        """
        Add executive summary section.
        
        Args:
            summary_data: Dict with keys:
                - overall_health: str ('Healthy', 'Warning', 'Critical')
                - health_score: int (0-100)
                - key_findings: list of strings
                - recommendations: list of strings
        """
        heading = Paragraph("Executive Summary", self.styles['CustomHeading'])
        self.story.append(heading)
        
        # Health status
        health_color = {
            'Healthy': colors.green,
            'Warning': colors.orange,
            'Critical': colors.red
        }.get(summary_data.get('overall_health', 'Warning'), colors.orange)
        
        health_text = f"""
        <para><b>Overall Health Status:</b> <font color="{health_color.hexval()}">
        {summary_data.get('overall_health', 'N/A')} ({summary_data.get('health_score', 0)}/100)</font></para>
        """
        self.story.append(Paragraph(health_text, self.styles['ExecutiveSummary']))
        self.story.append(Spacer(1, 0.1*inch))
        
        # Key findings
        if summary_data.get('key_findings'):
            findings_heading = Paragraph("<b>Key Findings:</b>", self.styles['ExecutiveSummary'])
            self.story.append(findings_heading)
            
            for finding in summary_data['key_findings']:
                bullet = Paragraph(f"• {finding}", self.styles['ExecutiveSummary'])
                self.story.append(bullet)
            
            self.story.append(Spacer(1, 0.1*inch))
        
        # Recommendations
        if summary_data.get('recommendations'):
            rec_heading = Paragraph("<b>Recommendations:</b>", self.styles['ExecutiveSummary'])
            self.story.append(rec_heading)
            
            for rec in summary_data['recommendations']:
                bullet = Paragraph(f"• {rec}", self.styles['ExecutiveSummary'])
                self.story.append(bullet)
        
        self.story.append(Spacer(1, 0.3*inch))
    
    def add_metrics_table(self, metrics_data: dict, title: str = "Performance Metrics"):
        """
        Add metrics summary table.
        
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
            status = values.get('status', 'Normal')
            
            # Format numbers
            if isinstance(avg, (int, float)):
                avg = f"{avg:.1f}%"
            if isinstance(peak, (int, float)):
                peak = f"{peak:.1f}%"
            
            table_data.append([category.upper(), avg, peak, status])
        
        # Create table
        table = Table(table_data, colWidths=[2*inch, 1.5*inch, 1.5*inch, 1.5*inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0f766e')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 12),
            ('FONT', (0, 1), (-1, -1), 'Helvetica', 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.lightgrey]),
        ]))
        
        self.story.append(table)
        self.story.append(Spacer(1, 0.3*inch))
    
    def add_chart_from_data(self, data: dict, chart_title: str):
        """
        Add a line chart from time-series data.
        
        Args:
            data: Dict with 'labels' (x-axis) and 'values' (y-axis)
            chart_title: Chart title
        """
        heading = Paragraph(chart_title, self.styles['CustomHeading'])
        self.story.append(heading)
        
        # Create matplotlib chart
        fig, ax = plt.subplots(figsize=(7, 3))
        
        labels = data.get('labels', [])
        values = data.get('values', [])
        
        ax.plot(labels, values, color='#0f766e', linewidth=2, marker='o', markersize=4)
        ax.set_xlabel('Time', fontsize=10)
        ax.set_ylabel(data.get('y_label', 'Value'), fontsize=10)
        ax.set_title(chart_title, fontsize=12, color='#0f766e')
        ax.grid(True, alpha=0.3)
        
        # Rotate x-axis labels for better readability
        plt.xticks(rotation=45, ha='right', fontsize=8)
        plt.tight_layout()
        
        # Save to buffer
        img_buffer = io.BytesIO()
        plt.savefig(img_buffer, format='png', dpi=150, bbox_inches='tight')
        img_buffer.seek(0)
        plt.close(fig)
        
        # Add to PDF
        img = Image(img_buffer, width=6*inch, height=2.5*inch)
        self.story.append(img)
        self.story.append(Spacer(1, 0.3*inch))
    
    def add_comparison_chart(self, comparison_data: dict, title: str):
        """
        Add a comparison bar chart (e.g., current vs previous period).
        
        Args:
            comparison_data: Dict with 'categories', 'current', 'previous'
            title: Chart title
        """
        heading = Paragraph(title, self.styles['CustomHeading'])
        self.story.append(heading)
        
        # Create matplotlib chart
        fig, ax = plt.subplots(figsize=(7, 3.5))
        
        categories = comparison_data.get('categories', [])
        current = comparison_data.get('current', [])
        previous = comparison_data.get('previous', [])
        
        x = range(len(categories))
        width = 0.35
        
        bars1 = ax.bar([i - width/2 for i in x], previous, width, label='Previous', color='#94a3b8')
        bars2 = ax.bar([i + width/2 for i in x], current, width, label='Current', color='#0f766e')
        
        ax.set_xlabel('Metrics', fontsize=10)
        ax.set_ylabel('Percentage (%)', fontsize=10)
        ax.set_title(title, fontsize=12, color='#0f766e')
        ax.set_xticks(x)
        ax.set_xticklabels(categories, rotation=45, ha='right', fontsize=9)
        ax.legend()
        ax.grid(True, alpha=0.3, axis='y')
        
        plt.tight_layout()
        
        # Save to buffer
        img_buffer = io.BytesIO()
        plt.savefig(img_buffer, format='png', dpi=150, bbox_inches='tight')
        img_buffer.seek(0)
        plt.close(fig)
        
        # Add to PDF
        img = Image(img_buffer, width=6*inch, height=3*inch)
        self.story.append(img)
        self.story.append(Spacer(1, 0.3*inch))
    
    def add_footer_note(self, note: str):
        """Add a footer note at the end of the report."""
        footer_style = ParagraphStyle(
            name='Footer',
            parent=self.styles['Normal'],
            fontSize=9,
            textColor=colors.grey,
            alignment=TA_CENTER
        )
        
        footer = Paragraph(note, footer_style)
        self.story.append(Spacer(1, 0.5*inch))
        self.story.append(footer)
    
    def build(self):
        """Build and save the PDF document."""
        self.doc.build(self.story)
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
        'network': {'average': 23.4, 'peak': 89.1, 'status': 'Normal'}
    })
    
    report.add_chart_from_data({
        'labels': ['Jan 1', 'Jan 2', 'Jan 3', 'Jan 4', 'Jan 5'],
        'values': [35, 42, 38, 45, 40],
        'y_label': 'CPU %'
    }, "CPU Usage Trend")
    
    report.add_footer_note("Generated by ServerSense AI Performance Monitoring System")
    
    output = report.build()
    print(f"Test report generated: {output}")
