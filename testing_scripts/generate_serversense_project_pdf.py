"""Generate the ServerSense AI project documentation PDF."""

from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "files" / "ServerSense_AI_Project_Documentation.pdf"

INK = colors.HexColor("#17212B")
MUTED = colors.HexColor("#52606D")
TEAL = colors.HexColor("#087E8B")
TEAL_DARK = colors.HexColor("#075A63")
CYAN = colors.HexColor("#DDF5F5")
AMBER = colors.HexColor("#F2B134")
AMBER_LIGHT = colors.HexColor("#FFF4D6")
RED = colors.HexColor("#D94A4A")
GREEN = colors.HexColor("#2F855A")
PAPER = colors.HexColor("#F7FAFC")
LINE = colors.HexColor("#CBD5E0")
WHITE = colors.white


def register_fonts():
    """Use bundled fonts when available and fall back to Helvetica."""
    regular = ROOT / "static" / "fonts" / "Inter-Regular.ttf"
    semibold = ROOT / "static" / "fonts" / "Inter-SemiBold.ttf"
    if regular.exists() and semibold.exists():
        pdfmetrics.registerFont(TTFont("DocSans", str(regular)))
        pdfmetrics.registerFont(TTFont("DocSansBold", str(semibold)))
        return "DocSans", "DocSansBold"
    return "Helvetica", "Helvetica-Bold"


FONT, FONT_BOLD = register_fonts()


class ServerSenseDocTemplate(BaseDocTemplate):
    """Document template with branded header and footer."""

    def __init__(self, filename):
        super().__init__(
            filename,
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=20 * mm,
            bottomMargin=17 * mm,
            title="ServerSense AI Performance Insights - Project Documentation",
            author="ServerSense AI",
            subject="Business and technical project documentation",
        )
        frame = Frame(
            self.leftMargin,
            self.bottomMargin,
            self.width,
            self.height,
            id="body",
        )
        self.addPageTemplates(PageTemplate(id="content", frames=[frame], onPage=self._decorate_page))

    def _decorate_page(self, canvas, doc):
        canvas.saveState()
        page_width, page_height = A4
        if doc.page > 1:
            canvas.setFillColor(TEAL_DARK)
            canvas.rect(0, page_height - 11 * mm, page_width, 11 * mm, fill=1, stroke=0)
            canvas.setFillColor(WHITE)
            canvas.setFont(FONT_BOLD, 8.5)
            canvas.drawString(18 * mm, page_height - 7.2 * mm, "SERVERSENSE AI")
            canvas.setFont(FONT, 7.5)
            canvas.drawRightString(
                page_width - 18 * mm,
                page_height - 7.2 * mm,
                "Performance Insights | Project Documentation",
            )

        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.5)
        canvas.line(18 * mm, 12 * mm, page_width - 18 * mm, 12 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont(FONT, 7.5)
        canvas.drawString(18 * mm, 7.8 * mm, "Agentic AI for server performance operations")
        canvas.drawRightString(page_width - 18 * mm, 7.8 * mm, f"Page {doc.page}")
        canvas.restoreState()


styles = getSampleStyleSheet()
styles.add(
    ParagraphStyle(
        "CoverEyebrow",
        fontName=FONT_BOLD,
        fontSize=10,
        leading=13,
        textColor=TEAL,
        alignment=TA_CENTER,
        spaceAfter=10,
    )
)
styles.add(
    ParagraphStyle(
        "CoverTitle",
        fontName=FONT_BOLD,
        fontSize=29,
        leading=34,
        textColor=INK,
        alignment=TA_CENTER,
        spaceAfter=10,
    )
)
styles.add(
    ParagraphStyle(
        "CoverSub",
        fontName=FONT,
        fontSize=13,
        leading=19,
        textColor=MUTED,
        alignment=TA_CENTER,
        spaceAfter=12,
    )
)
styles.add(
    ParagraphStyle(
        "Section",
        fontName=FONT_BOLD,
        fontSize=17,
        leading=21,
        textColor=TEAL_DARK,
        spaceBefore=6,
        spaceAfter=9,
    )
)
styles.add(
    ParagraphStyle(
        "Subsection",
        fontName=FONT_BOLD,
        fontSize=11,
        leading=14,
        textColor=INK,
        spaceBefore=7,
        spaceAfter=4,
    )
)
styles.add(
    ParagraphStyle(
        "Body",
        fontName=FONT,
        fontSize=9.4,
        leading=14,
        textColor=INK,
        spaceAfter=6,
    )
)
styles.add(
    ParagraphStyle(
        "DocBullet",
        parent=styles["Body"],
        leftIndent=12,
        firstLineIndent=-7,
        bulletIndent=2,
        spaceAfter=3,
    )
)
styles.add(
    ParagraphStyle(
        "Small",
        fontName=FONT,
        fontSize=7.8,
        leading=11,
        textColor=MUTED,
    )
)
styles.add(
    ParagraphStyle(
        "TableHead",
        fontName=FONT_BOLD,
        fontSize=8.2,
        leading=10,
        textColor=WHITE,
    )
)
styles.add(
    ParagraphStyle(
        "TableCell",
        fontName=FONT,
        fontSize=7.8,
        leading=10.5,
        textColor=INK,
    )
)
styles.add(
    ParagraphStyle(
        "TableCellBold",
        fontName=FONT_BOLD,
        fontSize=7.8,
        leading=10.5,
        textColor=INK,
    )
)
styles.add(
    ParagraphStyle(
        "Callout",
        fontName=FONT,
        fontSize=10,
        leading=15,
        textColor=INK,
        leftIndent=10,
        rightIndent=10,
        spaceBefore=5,
        spaceAfter=5,
    )
)
styles.add(
    ParagraphStyle(
        "StepNumber",
        fontName=FONT_BOLD,
        fontSize=16,
        leading=18,
        textColor=WHITE,
        alignment=TA_CENTER,
    )
)
styles.add(
    ParagraphStyle(
        "StepText",
        fontName=FONT,
        fontSize=8.2,
        leading=11,
        textColor=INK,
    )
)


def p(text, style="Body"):
    return Paragraph(text, styles[style])


def bullet(text):
    return Paragraph(f"<bullet>&bull;</bullet>{text}", styles["DocBullet"])


def section(number, title):
    return Paragraph(f"{number}. {title}", styles["Section"])


def styled_table(data, widths, header=True, row_backgrounds=True, font_size=None):
    converted = []
    for row_index, row in enumerate(data):
        converted_row = []
        for cell in row:
            if isinstance(cell, (Paragraph, Table)):
                converted_row.append(cell)
            else:
                style = "TableHead" if header and row_index == 0 else "TableCell"
                converted_row.append(p(str(cell), style))
        converted.append(converted_row)
    table = Table(converted, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.45, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]
    if header:
        commands.append(("BACKGROUND", (0, 0), (-1, 0), TEAL_DARK))
    if row_backgrounds:
        for row_index in range(1 if header else 0, len(data)):
            if row_index % 2 == 0:
                commands.append(("BACKGROUND", (0, row_index), (-1, row_index), PAPER))
    if font_size:
        commands.append(("FONTSIZE", (0, 0), (-1, -1), font_size))
    table.setStyle(TableStyle(commands))
    return table


def info_band(items):
    cells = []
    for value, label in items:
        cells.append(
            p(
                f'<font color="#087E8B" size="18"><b>{value}</b></font><br/>'
                f'<font color="#52606D" size="7.5">{label}</font>',
                "Body",
            )
        )
    table = Table([cells], colWidths=[174 * mm / len(cells)] * len(cells))
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), PAPER),
                ("BOX", (0, 0), (-1, -1), 0.8, LINE),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    return table


def architecture_flow():
    rows = [
        ("USER EXPERIENCE", "Dashboards | Metric views | AI chatbot | Reports and exports", TEAL_DARK),
        ("APPLICATION & API", "Django 5 + Django REST Framework | Session and preferences", TEAL),
        ("AI ORCHESTRATION", "Guardrails -> Memory -> Autocorrect -> Tool routing -> Response", GREEN),
        ("INTELLIGENCE", "Anomaly detection | Correlation | Forecasting | Health | Capacity", AMBER),
        ("DATA PLATFORM", "TimescaleDB / PostgreSQL | ChromaDB | NMON metric ingestion", RED),
    ]
    table_rows = []
    for index, (label, detail, color) in enumerate(rows):
        table_rows.append(
            [
                p(f'<font color="#FFFFFF"><b>{label}</b></font>', "TableCell"),
                p(detail, "TableCell"),
            ]
        )
        if index < len(rows) - 1:
            table_rows.append([p("", "Small"), p('<font color="#087E8B"><b>v</b></font>', "Body")])
    table = Table(table_rows, colWidths=[42 * mm, 132 * mm])
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 1), (1, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]
    for index, (_, _, color) in enumerate(rows):
        row = index * 2
        commands.extend(
            [
                ("BACKGROUND", (0, row), (0, row), color),
                ("BACKGROUND", (1, row), (1, row), PAPER),
                ("BOX", (0, row), (-1, row), 0.7, LINE),
            ]
        )
    table.setStyle(TableStyle(commands))
    return table


def implementation_step(number, title, description):
    number_cell = Table(
        [[p(str(number), "StepNumber")]],
        colWidths=[12 * mm],
        rowHeights=[12 * mm],
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), TEAL),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ]
        ),
    )
    text = p(f"<b>{title}</b><br/>{description}", "StepText")
    table = Table([[number_cell, text]], colWidths=[16 * mm, 158 * mm])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (1, 0), (1, 0), PAPER),
                ("BOX", (1, 0), (1, 0), 0.5, LINE),
                ("LEFTPADDING", (1, 0), (1, 0), 8),
                ("RIGHTPADDING", (1, 0), (1, 0), 8),
                ("TOPPADDING", (1, 0), (1, 0), 6),
                ("BOTTOMPADDING", (1, 0), (1, 0), 6),
            ]
        )
    )
    return KeepTogether([table, Spacer(1, 3 * mm)])


def build_story():
    story = []

    story.extend(
        [
            Spacer(1, 24 * mm),
            p("AI-POWERED INFRASTRUCTURE INTELLIGENCE", "CoverEyebrow"),
            p("ServerSense AI<br/>Performance Insights", "CoverTitle"),
            p(
                "An agentic monitoring and decision-support platform that turns NMON telemetry "
                "into explainable operational insight.",
                "CoverSub",
            ),
            Spacer(1, 7 * mm),
            info_band(
                [
                    ("4", "CORE METRIC DOMAINS"),
                    ("13", "AI QUERY INTENTS"),
                    ("24x7", "SELF-SERVICE INSIGHT"),
                ]
            ),
            Spacer(1, 14 * mm),
            styled_table(
                [
                    ["Project", "ServerSense AI Performance Insights"],
                    ["Document", "Business and Technical Project Documentation"],
                    ["Architecture", "Hybrid Agentic AI + time-series analytics"],
                    ["Generated", datetime.now().strftime("%d %B %Y")],
                ],
                [42 * mm, 132 * mm],
                header=False,
                row_backgrounds=True,
            ),
            Spacer(1, 23 * mm),
            p(
                "Django | TimescaleDB | ChromaDB | Ollama | LangChain | ECharts",
                "CoverEyebrow",
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(1, "Name of Project"),
            p(
                "<b>ServerSense AI Performance Insights</b> is an AI-powered server monitoring and "
                "decision-support system that converts high-volume NMON performance data into "
                "interactive dashboards, natural-language answers, anomaly explanations, forecasts, "
                "capacity guidance, and downloadable reports.",
            ),
            section(2, "Introduction"),
            p(
                "Infrastructure teams often spend significant time moving between raw monitoring data, "
                "SQL queries, spreadsheets, and troubleshooting tools before they can explain a server "
                "issue. ServerSense AI provides one operational workspace for CPU, memory, disk, and "
                "network analysis. Users can inspect charts or ask questions in plain English and receive "
                "answers grounded in measured server telemetry.",
            ),
            p(
                "The solution combines deterministic analytics with local language-model intelligence. "
                "This hybrid approach preserves numerical accuracy while improving accessibility, context, "
                "and response clarity for technical and non-technical stakeholders.",
            ),
            section(3, "Business Details about the Project"),
            p("Primary Use Cases", "Subsection"),
            bullet("Investigate CPU saturation, memory pressure, disk bottlenecks, and network spikes."),
            bullet("Compare servers and time periods to identify outliers and emerging degradation."),
            bullet("Detect statistical anomalies and match current behavior with similar past incidents."),
            bullet("Forecast metric direction, threshold risk, and capacity exhaustion timelines."),
            bullet("Generate health summaries, recommendations, CSV extracts, and PDF reports."),
            p("Target Stakeholders", "Subsection"),
            bullet("Infrastructure, site reliability, platform, and operations engineering teams."),
            bullet("Application owners, service managers, capacity planners, and technical leadership."),
            p("Business Impact", "Subsection"),
            styled_table(
                [
                    ["Operational Need", "ServerSense Response"],
                    ["Slow investigation", "Natural-language access to correlated telemetry and trends"],
                    ["Alert noise", "Severity ranking, anomaly scoring, and priority assessment"],
                    ["Reactive capacity work", "Forecasting, what-if analysis, and exhaustion estimates"],
                    ["Inconsistent reporting", "Repeatable health scores, exports, and executive reports"],
                ],
                [48 * mm, 126 * mm],
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(4, "Application Objectives"),
            styled_table(
                [
                    ["Objective", "How ServerSense Delivers It"],
                    ["Unified observability", "One interface across CPU, memory, disk, network, analytics, and capacity"],
                    ["AI-assisted investigation", "Conversational intent routing, context memory, and grounded explanations"],
                    ["Early risk detection", "Rolling z-score, IQR, Isolation Forest, correlation, and forecasting"],
                    ["Explainable output", "Measured values, severity logic, charts, and deterministic fallbacks"],
                    ["Secure interaction", "Deny-by-default input guardrails and guarded read-only NL-to-SQL"],
                    ["Actionable delivery", "Recommendations, troubleshooting steps, CSV, PDF, and daily digests"],
                ],
                [45 * mm, 129 * mm],
            ),
            section(5, "Business Objectives"),
            bullet("Reduce mean time to insight by replacing manual query and chart-building steps."),
            bullet("Standardize health interpretation and recommendations across infrastructure teams."),
            bullet("Increase analyst productivity through self-service comparisons, exports, and reports."),
            bullet("Support proactive planning by identifying degradation before service impact."),
            bullet("Keep sensitive operational analysis local through Ollama-based model inference."),
            section(6, "Technical Details about the Project"),
            p(
                "ServerSense uses a <b>hybrid agentic architecture</b>. Deterministic Python services own "
                "metric calculation, thresholds, statistical analysis, query validation, and structured "
                "recommendations. A local Ollama model supports intent classification, tool selection, and "
                "natural-language enrichment. If model output is unavailable or fails quality checks, "
                "data-grounded deterministic fallbacks preserve a useful response.",
            ),
            p("Core Algorithms and Techniques", "Subsection"),
            styled_table(
                [
                    ["Capability", "Technique"],
                    ["Anomaly detection", "Rolling z-score + interquartile range + Isolation Forest"],
                    ["Root-cause support", "Pearson cross-metric correlation with lead/lag analysis"],
                    ["Forecasting", "Hour-of-day seasonality + linear trend + 95% confidence interval"],
                    ["Semantic retrieval", "ChromaDB embeddings for patterns and incident knowledge"],
                    ["Natural-language query", "LLM-produced JSON spec, allowlisted schema, parameterized SELECT only"],
                    ["Conversation", "Session context, follow-up resolution, autocorrect, and intent-aware response depth"],
                ],
                [45 * mm, 129 * mm],
            ),
            p("Technical Considerations", "Subsection"),
            bullet("Input is checked before model invocation using deny-by-default regex guardrails."),
            bullet("The local model reduces external data exposure and removes a mandatory cloud API dependency."),
            bullet("TimescaleDB supports time-oriented filtering and aggregation over high-volume telemetry."),
            bullet("The API and service layers remain modular so models and analytics can evolve independently."),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(7, "Technical Architecture"),
            p(
                "The platform is organized into five cooperating layers. Requests move from the web "
                "experience through API and AI orchestration, then into specialized intelligence services "
                "and the underlying telemetry stores.",
            ),
            Spacer(1, 3 * mm),
            architecture_flow(),
            Spacer(1, 6 * mm),
            styled_table(
                [
                    ["Layer", "Responsibility"],
                    ["Experience", "Responsive dashboards, metric pages, chatbot, comparisons, capacity views, and themes"],
                    ["Application/API", "Django views, REST endpoints, authentication, preferences, history, bookmarks, and exports"],
                    ["AI orchestration", "Guardrails, autocorrect, memory, intent classification, tool routing, and answer composition"],
                    ["Intelligence services", "Health, trend, anomaly, correlation, forecast, capacity, report, and NL query services"],
                    ["Data", "Raw and analytic NMON tables in TimescaleDB plus vector patterns and knowledge in ChromaDB"],
                ],
                [42 * mm, 132 * mm],
            ),
            p("Representative API Surface", "Subsection"),
            styled_table(
                [
                    ["Area", "Representative Endpoints"],
                    ["Chat and AI", "/api/chatbot/ask/ | /ask/stream/ | /nl-query/ | /chart/"],
                    ["Telemetry", "/api/cpu/ | /memory/ | /disk/ | /network/ | analytics endpoints"],
                    ["Intelligence", "/api/health-score/ | /anomalies/detect/ | /patterns/similar/"],
                    ["Planning", "/api/capacity/report/ | /capacity/what-if/ | /comparison/"],
                    ["Delivery", "CSV download | anomaly PDF | chat export | daily digest"],
                ],
                [42 * mm, 132 * mm],
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(8, "Technology Stack"),
            styled_table(
                [
                    ["Layer", "Technology", "Role"],
                    ["Frontend", "Django templates, Tailwind CSS, JavaScript", "Operational UI, navigation, responsive layouts, theme support"],
                    ["Visualization", "Apache ECharts", "Interactive metric, trend, comparison, and capacity charts"],
                    ["Web/API", "Django 5, Django REST Framework", "Application routing, API delivery, sessions, and persistence"],
                    ["Time-series data", "PostgreSQL + TimescaleDB", "Raw telemetry, analytics, summaries, and capacity insights"],
                    ["Local AI", "Ollama + Gemma 3 1B", "Intent classification, tool selection, and response enrichment"],
                    ["AI orchestration", "LangChain", "Prompt pipelines, model integration, and retrieval workflows"],
                    ["Vector search", "ChromaDB + nomic-embed-text", "Pattern similarity, incident retrieval, and knowledge RAG"],
                    ["Data science", "pandas, NumPy, scikit-learn", "Aggregation, anomaly detection, correlation, and forecasting"],
                    ["Reporting", "ReportLab, Matplotlib, python-pptx", "PDF reports, plots, and presentation assets"],
                    ["Runtime", "Python 3.x", "Core application and service implementation"],
                ],
                [31 * mm, 49 * mm, 94 * mm],
            ),
            Spacer(1, 7 * mm),
            p("Why This Stack", "Subsection"),
            styled_table(
                [
                    ["Design Priority", "Stack Benefit"],
                    ["Data fidelity", "Structured services and SQL calculations remain authoritative for numeric output."],
                    ["Time-series scale", "TimescaleDB extends PostgreSQL with time-oriented storage and query capabilities."],
                    ["Privacy and control", "Ollama runs the language model locally within the operating environment."],
                    ["Explainability", "Statistical methods, visible source metrics, and deterministic fallbacks support auditability."],
                    ["Extensibility", "Service boundaries allow new models, metrics, detectors, and delivery channels to be added."],
                ],
                [47 * mm, 127 * mm],
            ),
            Spacer(1, 8 * mm),
            info_band(
                [
                    ("10", "ANALYTIC DATA MODELS"),
                    ("5", "SPECIALIZED AI SERVICES"),
                    ("1", "UNIFIED OPERATIONS EXPERIENCE"),
                ]
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(9, "Implementation (in 7 Steps)"),
            implementation_step(
                1,
                "Environment and platform initialization",
                "Install Python dependencies; configure Django, PostgreSQL/TimescaleDB, ChromaDB, and the local Ollama runtime.",
            ),
            implementation_step(
                2,
                "NMON ingestion and validation",
                "Load source telemetry, normalize server identities and timestamps, and validate metric completeness before persistence.",
            ),
            implementation_step(
                3,
                "Time-series modeling and analytics",
                "Store CPU, memory, disk, and network observations; build analytic tables, daily summaries, and capacity insight records.",
            ),
            implementation_step(
                4,
                "AI safety and request understanding",
                "Apply input guardrails and autocorrect, resolve conversation context, classify intent, and select the appropriate tool path.",
            ),
            implementation_step(
                5,
                "Intelligence execution",
                "Run metric retrieval, statistical anomaly detection, correlation, forecasting, semantic retrieval, health, or capacity services.",
            ),
            implementation_step(
                6,
                "Grounded response composition",
                "Build structured numeric results first, add local-model explanation where valuable, and use deterministic fallback checks.",
            ),
            implementation_step(
                7,
                "Visualization, export, and operational delivery",
                "Present interactive charts and recommendations; preserve chat history; deliver CSV, PDF, presentation, and digest outputs.",
            ),
            Spacer(1, 3 * mm),
            p(
                "<b>Quality principle:</b> model language enhances the experience, while measured telemetry "
                "and deterministic services remain the source of truth.",
                "Callout",
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(10, "Sample Input and Output"),
            styled_table(
                [
                    [p("OPERATOR", "TableHead"), p("SERVERSENSE AI", "TableHead")],
                    [
                        p('<b>Sample input</b><br/>"Why is server 4 memory increasing, and when could it become critical?"', "TableCell"),
                        p(
                            "<b>Sample output</b><br/>Server 4 shows sustained memory growth across the selected period. "
                            "The forecast service estimates the direction and confidence range, while correlation analysis checks "
                            "whether CPU, disk, or network behavior moves with the increase.<br/><br/>"
                            "<b>Priority:</b> Review top resident processes and application allocation patterns first. "
                            "Use the forecast ETA as a planning signal, then confirm against current telemetry before changing capacity.<br/><br/>"
                            "<b>Evidence delivered:</b> measured memory series, anomaly points, trend direction, confidence interval, "
                            "cross-metric correlations, and recommended diagnostic commands.",
                            "TableCell",
                        ),
                    ],
                ],
                [55 * mm, 119 * mm],
            ),
            Spacer(1, 5 * mm),
            p(
                "The exact values are calculated from the selected server and time window at request time. "
                "ServerSense does not substitute invented metrics when data is unavailable.",
                "Small",
            ),
            section(11, "Monitoring and Intelligence Coverage"),
            styled_table(
                [
                    ["Domain", "Measured / Derived Signals", "AI and Operational Output"],
                    ["CPU", "User, system, wait, utilization, saturation, peaks", "Burst vs sustained-load interpretation, anomaly and trend insight"],
                    ["Memory", "Usage, free memory, swap, pressure, growth", "Leak/degradation detection, forecast, process-focused diagnostics"],
                    ["Disk", "Busy percentage, reads, writes, I/O pressure", "Bottleneck qualification, trend, capacity and I/O guidance"],
                    ["Network", "RX/TX throughput, totals, spikes", "Saturation and traffic-spike analysis, cross-metric correlation"],
                    ["Cross-server", "Rankings, comparisons, time windows", "Outlier identification and fleet-level prioritization"],
                    ["Knowledge", "Similar vectors and prior incidents", "Contextual anomaly explanations and relevant incident retrieval"],
                ],
                [29 * mm, 69 * mm, 76 * mm],
            ),
            p("Demonstration Dataset", "Subsection"),
            p(
                "The current demo environment represents <b>10 production-style servers</b> sampled every "
                "20 minutes across May 2026. It includes controlled CPU spikes, memory growth, disk fill, "
                "network saturation, noisy-neighbor behavior, and slow degradation scenarios so the "
                "analysis paths can be demonstrated consistently.",
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(12, "Project Outcomes"),
            styled_table(
                [
                    ["Outcome", "Delivered Value"],
                    ["End-to-end visibility", "Unified monitoring from raw metric exploration through executive reporting"],
                    ["Faster diagnosis", "Natural-language access, anomaly ranking, correlation, and actionable troubleshooting"],
                    ["Proactive operations", "Trend forecasts, confidence intervals, capacity estimates, and what-if analysis"],
                    ["Trustworthy AI", "Guarded inputs, read-only query controls, metric grounding, and deterministic fallbacks"],
                    ["Operational continuity", "Local inference avoids a mandatory external model API and supports offline operation"],
                    ["Extensible foundation", "Modular services, REST APIs, vector knowledge, and reusable reporting workflows"],
                ],
                [43 * mm, 131 * mm],
            ),
            Spacer(1, 8 * mm),
            info_band(
                [
                    ("Observe", "MEASURE THE SYSTEM"),
                    ("Explain", "UNDERSTAND THE SIGNAL"),
                    ("Act", "PRIORITIZE THE RESPONSE"),
                ]
            ),
            Spacer(1, 10 * mm),
            section(13, "Conclusion"),
            p(
                "ServerSense AI Performance Insights demonstrates how agentic AI can improve infrastructure "
                "operations without surrendering numerical control to a language model. Its hybrid design "
                "keeps telemetry, statistical services, and validated queries authoritative while using local "
                "AI to make complex analysis easier to request, understand, and act upon.",
            ),
            p(
                "The result is a practical observability platform that supports daily monitoring, incident "
                "investigation, capacity planning, executive communication, and continuous operational learning. "
                "The same architecture can expand to additional metrics, infrastructure sources, predictive "
                "models, and enterprise integrations as adoption grows.",
            ),
            Spacer(1, 13 * mm),
            Table(
                [[p("ServerSense AI", "CoverTitle")], [p("From server telemetry to operational clarity.", "CoverSub")]],
                colWidths=[174 * mm],
                style=TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), CYAN),
                        ("BOX", (0, 0), (-1, -1), 1, TEAL),
                        ("TOPPADDING", (0, 0), (-1, 0), 16),
                        ("BOTTOMPADDING", (0, -1), (-1, -1), 14),
                    ]
                ),
            ),
        ]
    )
    return story


def main():
    document = ServerSenseDocTemplate(str(OUTPUT_PATH))
    document.build(build_story())
    print(f"Created: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()