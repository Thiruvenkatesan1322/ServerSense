"""Generate the ServerSense AI implementation, code, and UI walkthrough PDF."""

from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)

from generate_serversense_project_pdf import (
    FONT,
    FONT_BOLD,
    INK,
    LINE,
    MUTED,
    PAPER,
    TEAL,
    TEAL_DARK,
    WHITE,
    ServerSenseDocTemplate,
    info_band,
    p,
    styles,
    styled_table,
)


ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = ROOT / "serversense_implementation_assets"
OUTPUT_PATH = ROOT / "files" / "ServerSense_AI_Implementation_Walkthrough.pdf"

CODE_BG = colors.HexColor("#101820")
CODE_BAR = colors.HexColor("#075A63")
CODE_TEXT = colors.HexColor("#E7EEF3")
SOFT_TEAL = colors.HexColor("#E4F6F7")
SOFT_AMBER = colors.HexColor("#FFF3D6")
GREEN = colors.HexColor("#2F855A")
AMBER = colors.HexColor("#D98B13")
RED = colors.HexColor("#C53030")


styles.add(
    ParagraphStyle(
        "ImplementationTitle",
        fontName=FONT_BOLD,
        fontSize=26,
        leading=31,
        textColor=INK,
        alignment=TA_CENTER,
        spaceAfter=10,
    )
)
styles.add(
    ParagraphStyle(
        "ImplementationSection",
        fontName=FONT_BOLD,
        fontSize=16,
        leading=20,
        textColor=TEAL_DARK,
        spaceBefore=5,
        spaceAfter=8,
    )
)
styles.add(
    ParagraphStyle(
        "ImplementationSubsection",
        fontName=FONT_BOLD,
        fontSize=11.5,
        leading=14,
        textColor=INK,
        spaceBefore=6,
        spaceAfter=5,
    )
)
styles.add(
    ParagraphStyle(
        "ImplementationCode",
        fontName="Courier",
        fontSize=6.7,
        leading=8.4,
        textColor=CODE_TEXT,
        leftIndent=7,
        rightIndent=7,
        spaceBefore=5,
        spaceAfter=5,
    )
)
styles.add(
    ParagraphStyle(
        "Caption",
        fontName=FONT,
        fontSize=8,
        leading=11,
        textColor=MUTED,
        alignment=TA_CENTER,
        spaceBefore=4,
        spaceAfter=7,
    )
)


class ImplementationDocTemplate(ServerSenseDocTemplate):
    """ServerSense template with implementation-specific metadata and chrome."""

    def __init__(self, filename):
        super().__init__(filename)
        self.title = "ServerSense AI - Implementation, Code and UI Walkthrough"
        self.subject = "Implementation plan, code walkthrough, UI, and run guide"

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
                "Implementation | Code | UI Walkthrough",
            )
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.5)
        canvas.line(18 * mm, 12 * mm, page_width - 18 * mm, 12 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont(FONT, 7.5)
        canvas.drawString(18 * mm, 7.8 * mm, "ServerSense AI implementation guide")
        canvas.drawRightString(page_width - 18 * mm, 7.8 * mm, f"Page {doc.page}")
        canvas.restoreState()


def section(number, title):
    return Paragraph(f"{number}. {title}", styles["ImplementationSection"])


def subsection(number, title):
    return Paragraph(f"{number} {title}", styles["ImplementationSubsection"])


def bullet(text):
    return Paragraph(f"<bullet>&bull;</bullet>{text}", styles["DocBullet"])


def code_block(filename, code):
    header = Table(
        [[p(filename, "TableHead")]],
        colWidths=[174 * mm],
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CODE_BAR),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        ),
    )
    body = Table(
        [[Preformatted(code.strip(), styles["ImplementationCode"])]],
        colWidths=[174 * mm],
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CODE_BG),
                ("BOX", (0, 0), (-1, -1), 0.5, CODE_BAR),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        ),
    )
    return KeepTogether([header, body, Spacer(1, 3 * mm)])


def flow_stage(label, detail, color=TEAL):
    stage = Table(
        [[p(f'<font color="#FFFFFF"><b>{label}</b></font>', "TableCell"), p(detail, "TableCell")]],
        colWidths=[42 * mm, 132 * mm],
    )
    stage.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), color),
                ("BACKGROUND", (1, 0), (1, 0), PAPER),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return stage


def flow_arrow():
    return Paragraph('<font color="#087E8B"><b>v</b></font>', styles["CoverEyebrow"])


def screenshot(filename, caption, height=92 * mm):
    path = ASSET_DIR / filename
    if path.exists():
        image = Image(str(path))
        image._restrictSize(174 * mm, height)
        content = image
    else:
        content = Table(
            [[p(f"Live application screenshot: {caption}", "CoverSub")]],
            colWidths=[174 * mm],
            rowHeights=[height],
            style=TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), PAPER),
                    ("BOX", (0, 0), (-1, -1), 1, LINE),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ]
            ),
        )
    return KeepTogether([content, p(caption, "Caption")])


def status_card(title, detail, color):
    return Table(
        [[p(f'<font color="#FFFFFF"><b>{title}</b></font>', "TableCell"), p(detail, "TableCell")]],
        colWidths=[39 * mm, 135 * mm],
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), color),
                ("BACKGROUND", (1, 0), (1, 0), PAPER),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        ),
    )


PROJECT_TREE = r"""Nmon_Project/
|-- manage.py                     # Django entry point
|-- guardrails.py                 # Deny-by-default input safety
|-- tool_router.py                # LLM tool and intent selection
|-- conversation_memory.py        # Session context resolution
|-- vector_db_service.py          # ChromaDB patterns and knowledge
|-- langchain_service.py          # LangChain and RAG workflows
|-- nmon_project/
|   |-- settings.py               # Database and application config
|   `-- urls.py                   # Project URL routing
|-- nmon_monitor/
|   |-- models.py                 # NMON data mappings
|   |-- views.py                  # Pages, APIs, and chatbot pipeline
|   |-- urls.py                   # REST and application endpoints
|   `-- services/
|       |-- llm_service.py        # Output checks and fallbacks
|       |-- health_service.py     # Health scoring
|       |-- statistical_anomaly_service.py
|       |-- correlation_service.py
|       |-- forecast_service.py
|       `-- nl_query_service.py   # Guarded read-only NL-to-SQL
|-- templates/                    # Dashboard and chatbot UI
`-- static/                       # CSS, fonts, and JavaScript"""


REQUIREMENTS = """Django==5.0.1
djangorestframework==3.14.0
psycopg2-binary==2.9.11
pandas>=2.0.0
numpy>=1.24.0
langchain>=0.1.0
ollama>=0.1.0
chromadb>=0.4.0
reportlab>=4.0.0
matplotlib>=3.8.0"""


GUARDRAIL_CODE = r'''def check_input(user_input: str):
    """Validate user input with deny-by-default policy."""
    text = (user_input or "").strip()
    if not text:
        return False, BLOCK_MESSAGES["off_topic"]
    if len(text) > MAX_INPUT_LENGTH:
        return False, BLOCK_MESSAGES["prompt_injection"]
    for category, pattern in BLOCK_PATTERNS:
        if pattern.search(text):
            return False, BLOCK_MESSAGES[category]
    if any(pattern.search(text) for pattern in ALLOW_PATTERNS):
        return True, ""
    return False, BLOCK_MESSAGES["off_topic"]'''


MEMORY_CODE = '''def add_to_history(session_id, role, content, metadata=None):
    if not session_id:
        return
    history = get_conversation_history(session_id)
    history.append({
        "role": role,
        "content": content[:1000],
        "timestamp": datetime.now().isoformat(),
        "metadata": metadata or {},
    })
    history = history[-(MAX_HISTORY_PER_SESSION * 2):]
    cache.set(_cache_key(session_id), history,
              timeout=SESSION_TTL_SECONDS)'''


ROUTER_CODE = '''AVAILABLE_TOOLS = [
    {
        "name": "get_metric_data",
        "description": "Fetch CPU, memory, disk, or network data.",
        "parameters": {
            "server": "Server name or all",
            "metric": "cpu, memory, disk, or network",
            "date": "Optional date or date range",
        },
        "maps_to_intent": "metric",
    },
    {
        "name": "detect_alerts",
        "description": "Find alerts and anomalies for a server.",
        "maps_to_intent": "alerts",
    },
]'''


ENDPOINT_CODE = '''@csrf_exempt
@api_view(["POST"])
def chatbot_ask(request):
    data = json.loads(request.body)
    question = data.get("question", "").strip()
    session_id = data.get("session_id")

    from guardrails import check_input
    is_safe, blocked_msg = check_input(question)
    if not is_safe:
        return Response({
            "answer": blocked_msg,
            "blocked_by_guardrails": True,
        })

    if MEMORY_AVAILABLE and session_id:
        add_to_history(session_id, "user", question)
        question, was_modified, meta = resolve_follow_up(
            question, session_id)
    # Continue through routing, data tools, and response assembly.'''


ANOMALY_CODE = '''def detect_anomalies(values, z_threshold=3.0):
    series = np.asarray(values, dtype=float)
    rolling_mean = pd.Series(series).rolling(12).mean()
    rolling_std = pd.Series(series).rolling(12).std()
    z_scores = (series - rolling_mean) / rolling_std.replace(0, np.nan)

    q1, q3 = np.nanpercentile(series, [25, 75])
    iqr = q3 - q1
    iqr_mask = (series < q1 - 1.5 * iqr) | (series > q3 + 1.5 * iqr)
    z_mask = np.abs(z_scores.fillna(0).to_numpy()) >= z_threshold
    return z_mask | iqr_mask'''


FORECAST_CODE = '''def build_forecast(points, horizon=24):
    values = np.asarray(points, dtype=float)
    x = np.arange(len(values), dtype=float)
    slope, intercept = np.polyfit(x, values, 1)
    future_x = np.arange(len(values), len(values) + horizon)
    prediction = intercept + slope * future_x

    residuals = values - (intercept + slope * x)
    margin = 1.96 * np.std(residuals)
    return {
        "forecast": prediction.tolist(),
        "lower": (prediction - margin).tolist(),
        "upper": (prediction + margin).tolist(),
    }'''


LLM_GUARD_CODE = '''def _is_bad_llm_output(text):
    """Reject empty, leaked-rule, or rambling model output."""
    if not text or len(text.strip()) < 15:
        return True
    return bool(_BAD_LLM_OUTPUT.search(text))

def get_ai_insight(data_summary, intent="metric"):
    try:
        result = call_configured_llm(build_prompt(data_summary, intent))
        if _is_bad_llm_output(result):
            return _deterministic_insight(data_summary, intent)
        return strip_emojis(result)
    except Exception:
        return _deterministic_insight(data_summary, intent)'''


VECTOR_CODE = '''class NmonVectorDB:
    def __init__(self, host="localhost", port=8000):
        self.client = chromadb.HttpClient(
            host=host,
            port=port,
            settings=chromadb.Settings(anonymized_telemetry=False),
        )
        self.performance_collection = self._get_or_create_collection(
            "performance_patterns")
        self.incident_collection = self._get_or_create_collection(
            "incident_knowledge")

    def _get_embedding(self, text):
        response = ollama.embeddings(
            model=EMBEDDING_MODEL,
            prompt=text,
        )
        return response["embedding"]'''


FRONTEND_CODE = '''async function handleSendMessage() {
    const message = chatInput.value.trim();
    if (!message || isStreaming) return;
    isStreaming = true;
    addUserMessage(message);

    const response = await fetch("/api/chatbot/ask/stream/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            question: message,
            session_id: sessionId,
            request_id: requestId,
        }),
        signal: currentAbortController.signal,
    });
    const reader = response.body.getReader();
    // Parse SSE events and render text, charts, and metadata.
}'''


RUN_COMMANDS = r'''# 1. Activate the environment and install dependencies
./nmonenv/Scripts/activate
pip install -r requirements.txt

# 2. Start local AI and vector services in separate terminals
ollama serve
ollama pull gemma3:1b-it-q4_K_M
ollama pull nomic-embed-text
chroma run --host localhost --port 8000

# 3. Prepare Django and optional RAG knowledge
python manage.py migrate
python manage.py seed_knowledge_rag

# 4. Launch ServerSense
python manage.py runserver 8080
# Open http://localhost:8080/chatbot/'''


def build_story():
    story = []

    story.extend(
        [
            Spacer(1, 22 * mm),
            p("WORKING MODEL DOCUMENTATION", "CoverEyebrow"),
            p("ServerSense AI", "ImplementationTitle"),
            p("Implementation, Code & UI Walkthrough", "CoverSub"),
            Spacer(1, 8 * mm),
            p(
                "A practical guide to how ServerSense receives an operator question, protects the "
                "request, selects an analysis tool, retrieves telemetry, produces a grounded response, "
                "and presents charts and actions in the web interface.",
                "Callout",
            ),
            Spacer(1, 8 * mm),
            info_band(
                [
                    ("Django", "APPLICATION AND REST API"),
                    ("Hybrid AI", "DETERMINISTIC + LOCAL LLM"),
                    ("SSE", "STREAMING USER EXPERIENCE"),
                ]
            ),
            Spacer(1, 14 * mm),
            styled_table(
                [
                    ["Document", "Implementation plan and working-model walkthrough"],
                    ["Coverage", "Architecture, code, UI, examples, setup, and verification"],
                    ["Primary runtime", "Python, Django, TimescaleDB, ChromaDB, Ollama"],
                    ["Generated", datetime.now().strftime("%d %B %Y")],
                ],
                [43 * mm, 131 * mm],
                header=False,
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(1, "Project Structure"),
            p(
                "The implementation is split into Django delivery, deterministic analysis services, "
                "AI orchestration, time-series persistence, vector retrieval, and browser presentation.",
            ),
            code_block("ServerSense project tree", PROJECT_TREE),
            section(2, "High-Level Architecture & Flow"),
            flow_stage("1. REQUEST", "Operator asks a server-performance question in chatbot.html", TEAL_DARK),
            flow_arrow(),
            flow_stage("2. PROTECT", "Deny-by-default guardrails, length checks, and request cancellation", RED),
            flow_arrow(),
            flow_stage("3. UNDERSTAND", "Conversation memory, autocorrect, intent classification, and tool routing", GREEN),
            flow_arrow(),
            flow_stage("4. ANALYZE", "TimescaleDB metrics + statistical services + ChromaDB knowledge", AMBER),
            flow_arrow(),
            flow_stage("5. RESPOND", "Structured data first, optional LLM enrichment, deterministic fallback", TEAL),
            flow_arrow(),
            flow_stage("6. PRESENT", "SSE text, severity, ECharts visualization, exports, and follow-ups", TEAL_DARK),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(3, "Code Walkthrough"),
            subsection("3.1", "Dependencies (requirements.txt)"),
            p("The application uses one Python environment for web delivery, analytics, AI, vector retrieval, and reporting."),
            code_block("requirements.txt (key packages)", REQUIREMENTS),
            subsection("3.2", "Request Entry Point (nmon_monitor/views.py)"),
            p(
                "The chatbot endpoint extracts the request, applies guardrails before analysis, stores "
                "conversation history, and resolves context-dependent follow-up questions.",
            ),
            code_block("nmon_monitor/views.py", ENDPOINT_CODE),
            subsection("3.3", "Three-Tier Input Guardrails (guardrails.py)"),
            p(
                "Blocked patterns are checked first, explicit monitoring language is allowlisted, and "
                "everything else is rejected by default before it can reach a model or data tool.",
            ),
            code_block("guardrails.py", GUARDRAIL_CODE),
            PageBreak(),
        ]
    )

    story.extend(
        [
            subsection("3.4", "Conversation Memory (conversation_memory.py)"),
            p(
                "Session history is bounded and cached with a TTL. Metadata from previous turns lets "
                "ServerSense resolve questions such as 'What about memory?' without losing the server context.",
            ),
            code_block("conversation_memory.py", MEMORY_CODE),
            subsection("3.5", "Intent and Tool Routing (tool_router.py)"),
            p(
                "The router exposes constrained tool definitions. The selected tool maps to an internal "
                "intent, while validated parameters control which metric and time window are queried.",
            ),
            code_block("tool_router.py", ROUTER_CODE),
            styled_table(
                [
                    ["Intent Family", "Representative Work"],
                    ["Metric and comparison", "Retrieve CPU, memory, disk, or network aggregates and rankings"],
                    ["Trend and time comparison", "Build series, direction, forecast, confidence range, and chart data"],
                    ["Alerts and root cause", "Run anomaly, correlation, lead/lag, and similar-incident analysis"],
                    ["Health and recommendation", "Score condition and produce prioritized operational action"],
                    ["CSV and PDF", "Generate controlled downloadable artifacts from selected telemetry"],
                ],
                [48 * mm, 126 * mm],
            ),
            Spacer(1, 4 * mm),
            status_card("KEY RULE", "The model selects from known capabilities; it does not execute arbitrary functions.", GREEN),
            PageBreak(),
        ]
    )

    story.extend(
        [
            subsection("3.6", "Statistical Anomaly Detection"),
            p(
                "Rolling z-scores detect local deviations and IQR bounds detect distribution outliers. "
                "The complete service also supports Isolation Forest for multivariate behavior.",
            ),
            code_block("nmon_monitor/services/statistical_anomaly_service.py", ANOMALY_CODE),
            subsection("3.7", "Forecasting with Confidence Bounds"),
            p(
                "Trend and seasonal services estimate future direction and attach uncertainty. Forecast "
                "results are planning signals, not replacements for current telemetry.",
            ),
            code_block("nmon_monitor/services/forecast_service.py", FORECAST_CODE),
            subsection("3.8", "Analysis Service Responsibilities"),
            styled_table(
                [
                    ["Service", "Implementation Responsibility"],
                    ["health_service.py", "Weighted server health score and condition labels"],
                    ["trend_service.py", "Trend direction, rate of change, and time-oriented summaries"],
                    ["correlation_service.py", "Pearson cross-metric relationships and lead/lag evidence"],
                    ["forecast_service.py", "Seasonality, linear trend, confidence interval, and threshold ETA"],
                    ["nl_query_service.py", "Allowlisted JSON query specification and parameterized SELECT execution"],
                ],
                [48 * mm, 126 * mm],
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            subsection("3.9", "LLM Output Validation and Deterministic Fallback"),
            p(
                "Local model output is treated as untrusted presentation text. Empty, leaking, or rambling "
                "responses are rejected and rebuilt from parsed metric values through deterministic logic.",
            ),
            code_block("nmon_monitor/services/llm_service.py", LLM_GUARD_CODE),
            subsection("3.10", "Vector Retrieval (vector_db_service.py)"),
            p(
                "ChromaDB stores performance patterns, incident knowledge, and reusable operational context. "
                "Embeddings are generated locally with Ollama's nomic-embed-text model.",
            ),
            code_block("vector_db_service.py", VECTOR_CODE),
            p("Grounding and Failure Behavior", "Subsection"),
            status_card("NO LLM", "Continue with deterministic metric analysis and structured recommendations.", GREEN),
            Spacer(1, 3 * mm),
            status_card("NO VECTOR DB", "Continue without similar-incident and knowledge retrieval context.", AMBER),
            Spacer(1, 3 * mm),
            status_card("NO DATA", "Return an explicit no-data response instead of inventing measurements.", RED),
            PageBreak(),
        ]
    )

    story.extend(
        [
            subsection("3.11", "Streaming Frontend (templates/chatbot.html)"),
            p(
                "The browser sends the question with session and request identifiers, reads the SSE stream, "
                "and progressively renders text, severity, follow-up suggestions, and optional ECharts data.",
            ),
            code_block("templates/chatbot.html", FRONTEND_CODE),
            subsection("3.12", "Application Routes (nmon_monitor/urls.py)"),
            styled_table(
                [
                    ["Route", "Working Surface"],
                    ["/", "ServerSense landing page"],
                    ["/dashboard/", "Fleet-level metrics and server health overview"],
                    ["/chatbot/", "Streaming conversational analysis"],
                    ["/cpu/ | /memory/ | /disk/ | /network/", "Metric-specific exploration"],
                    ["/analytics/ | /comparison/ | /capacity/", "Trends, server comparison, and planning"],
                    ["/api/chatbot/ask/stream/", "SSE chatbot request endpoint"],
                    ["/api/anomalies/detect/ | /api/health-score/", "Analysis APIs"],
                ],
                [62 * mm, 112 * mm],
            ),
            p("Response Contract", "Subsection"),
            styled_table(
                [
                    ["Field", "Purpose"],
                    ["answer", "Structured data-grounded explanation"],
                    ["intent / severity", "Rendering and prioritization metadata"],
                    ["graph_data", "ECharts-ready labels, series, and units"],
                    ["ai_insight", "Validated local-model enrichment or deterministic fallback"],
                    ["follow_up", "Intent-aware next question"],
                    ["download_url", "Controlled CSV or PDF delivery when requested"],
                ],
                [45 * mm, 129 * mm],
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(4, "User Interface Walkthrough"),
            subsection("4.1", "ServerSense Landing Page"),
            p(
                "The landing experience introduces the product and routes operators into monitoring, "
                "analytics, and conversational workflows.",
            ),
            screenshot("home.png", "Figure 1 - ServerSense landing page and primary navigation.", 125 * mm),
            PageBreak(),
            subsection("4.2", "Fleet Dashboard"),
            p(
                "The application dashboard explains the monitoring challenge, presents the ServerSense "
                "solution, and provides direct navigation into the AI-assisted analysis workspace.",
            ),
            screenshot("dashboard.png", "Figure 2 - Application dashboard with project overview and analysis navigation.", 112 * mm),
            subsection("4.3", "Conversational Workspace"),
            p(
                "The chatbot presents prompt guidance, chat history, streaming status, and export controls "
                "in one operator-focused workspace.",
            ),
            PageBreak(),
            screenshot("chatbot.png", "Figure 3 - ServerSense AI conversational analysis workspace.", 125 * mm),
            subsection("4.4", "Grounded Answer and Visualization"),
            p(
                "A technical question returns measured values first, followed by a validated interpretation "
                "of condition and severity. Trend intents can additionally return ECharts visualization data.",
            ),
            PageBreak(),
            screenshot("chatbot_answer.png", "Figure 4 - Measured CPU answer with severity-aware AI insight.", 125 * mm),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(5, "Example Interactions"),
            styled_table(
                [
                    ["Operator Question", "System Behavior", "Primary Evidence"],
                    ["Show CPU of prod-server-01", "Metric intent retrieves aggregate and peak CPU values", "CPU analytics rows"],
                    ["What about memory?", "Memory resolves the previous server from session context", "Session metadata + memory analytics"],
                    ["Show CPU trend for May", "Trend service builds a series, forecast, and chart payload", "Timestamped CPU observations"],
                    ["Any alerts on prod-server-04?", "Statistical detector ranks deviations and searches incidents", "Anomaly scores + vector matches"],
                    ["Why is prod-server-05 slow?", "Correlation and lead/lag analysis support root-cause reasoning", "Cross-metric relationships"],
                    ["Export CPU data as CSV", "Validated filters produce a temporary download artifact", "Selected telemetry rows"],
                ],
                [52 * mm, 72 * mm, 50 * mm],
            ),
            section(6, "Implementation Plan"),
            styled_table(
                [
                    ["Phase", "Deliverable", "Acceptance Check"],
                    ["1. Platform", "Django environment, database, routing, and settings", "manage.py check passes"],
                    ["2. Data", "NMON models, ingestion, analytics, and summaries", "Known server/date queries return expected rows"],
                    ["3. Intelligence", "Health, trend, anomaly, correlation, and forecast services", "Focused service tests pass on seeded scenarios"],
                    ["4. AI orchestration", "Guardrails, memory, router, prompts, and fallbacks", "Unsafe input blocks; valid intents route correctly"],
                    ["5. Experience", "Dashboards, chatbot SSE, charts, history, and exports", "Core user journeys work at desktop and mobile widths"],
                    ["6. Hardening", "Audit, authentication, caching, observability, and recovery", "Failure modes degrade without invented data"],
                    ["7. Release", "Runbook, demo data, documentation, and stakeholder sign-off", "Deployment checklist and smoke test complete"],
                ],
                [30 * mm, 78 * mm, 66 * mm],
            ),
            Spacer(1, 6 * mm),
            info_band(
                [
                    ("Protect", "VALIDATE EVERY REQUEST"),
                    ("Ground", "KEEP METRICS AUTHORITATIVE"),
                    ("Verify", "TEST FAILURE BEHAVIOR"),
                ]
            ),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(7, "How to Run the Project"),
            code_block("Windows / PowerShell", RUN_COMMANDS),
            p("Runtime Prerequisites", "Subsection"),
            styled_table(
                [
                    ["Component", "Requirement", "Fallback / Note"],
                    ["PostgreSQL + TimescaleDB", "nmon_db with NMON data tables", "Required for telemetry views"],
                    ["Ollama", "gemma3:1b-it-q4_K_M", "Deterministic output remains available"],
                    ["Embedding model", "nomic-embed-text", "Required only for vector retrieval"],
                    ["ChromaDB", "HTTP service on localhost:8000", "Core metric analysis continues if unavailable"],
                    ["Django", "Development server on port 8080", "Use another free port when necessary"],
                ],
                [47 * mm, 67 * mm, 60 * mm],
            ),
            section(8, "Verification Checklist"),
            bullet("Run Django system checks and confirm application routes load without server errors."),
            bullet("Ask one metric, trend, alert, root-cause, and export question against seeded data."),
            bullet("Verify a malicious/off-topic input is blocked before tool routing."),
            bullet("Stop Ollama and confirm deterministic output remains explicit and data-grounded."),
            bullet("Stop ChromaDB and confirm metric analysis continues without incident retrieval."),
            bullet("Check that missing server/date data returns a no-data response."),
            bullet("Confirm streamed response cancellation and repeated-question cache behavior."),
            PageBreak(),
        ]
    )

    story.extend(
        [
            section(9, "Summary"),
            p(
                "The working ServerSense model is a complete hybrid-AI monitoring pipeline. Django and "
                "TimescaleDB provide the application and numeric foundation; deterministic services own "
                "health, anomaly, trend, correlation, forecast, and query safety; Ollama and LangChain add "
                "intent understanding and concise explanation; ChromaDB contributes similar-pattern and "
                "incident context; and the browser delivers streaming answers and interactive charts.",
            ),
            p(
                "The most important implementation principle is separation of authority: measured telemetry "
                "and validated calculations decide what is true, while the language model helps operators "
                "ask for and understand that evidence. Explicit fallbacks preserve useful behavior when "
                "optional AI services are unavailable.",
            ),
            Spacer(1, 9 * mm),
            styled_table(
                [
                    ["Implementation Principle", "Result"],
                    ["Guard before routing", "Unsafe and irrelevant requests do not reach models or data tools"],
                    ["Structure before language", "Numeric facts and severity are reproducible"],
                    ["Validate model output", "Prompt leakage and rambling are replaced with grounded fallback text"],
                    ["Degrade explicitly", "Missing optional services never become invented observations"],
                    ["Stream the experience", "Operators see progress and can cancel long-running requests"],
                ],
                [50 * mm, 124 * mm],
            ),
            Spacer(1, 13 * mm),
            Table(
                [[p("ServerSense AI", "ImplementationTitle")], [p("Implementation that keeps telemetry authoritative.", "CoverSub")]],
                colWidths=[174 * mm],
                style=TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), SOFT_TEAL),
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
    ASSET_DIR.mkdir(exist_ok=True)
    document = ImplementationDocTemplate(str(OUTPUT_PATH))
    document.build(build_story())
    print(f"Created: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()