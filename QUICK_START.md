# ServerSense AI Performance Insights - Quick Start Guide

## Local CPU Ticket Demo

With the project Python environment active, run these in separate terminals:

```bash
python manage.py migrate
python manage.py runserver 8080
```

```bash
python manage.py poll_cpu_tickets
```

Sign in and open `http://127.0.0.1:8080/tickets/`. Create a CPU ticket (or use
the demo-alert text). The server-side worker polls every **5 seconds**, claims
one ticket at a time and starts the existing live investigation on
`serversense_lab`. A browser does not need to remain open for dispatch.

- This is local demo ticket intake, not a ServiceNow integration. Telemetry is live.
- Ticket submission is idempotent; repeated polls and page reloads never retrigger a claimed ticket.
- OS remediation requires explicit operator approval in the linked incident workspace.
- Application processes receive recommendations and manual-review comments only.
- Findings, decisions and resolved reports remain linked to the ticket.
- A worker interruption stops that ticket for review, rather than automatically retrying it.
- Stop the worker with Ctrl+C; it finishes its current read-only investigation before exiting.
- `python manage.py poll_cpu_tickets --once` performs one poll and finishes any claimed investigation.

## What is This Project?

An AI-powered monitoring system that lets you ask questions about server performance in plain English and get instant answers with charts and insights.

---

## How It Works

1. **Ask Questions** → Natural language queries
2. **AI Understands** → Ollama processes your intent  
3. **Data Retrieved** → TimescaleDB fetches performance metrics
4. **Results Displayed** → Interactive charts + text answers

**Example:**
> "Show me CPU performance for Server1 yesterday"

Returns: Average CPU 45%, Peak 78%, with an interactive trend graph.

---

## Core Components

| Component | Purpose | Technology |
|-----------|---------|------------|
| **Frontend** | Chatbot UI | HTML + Tailwind CSS + JavaScript |
| **Backend** | API + Logic | Django 5 + Django REST Framework |
| **Database** | Performance Data | PostgreSQL 16 + TimescaleDB |
| **AI Model** | Intent Detection | Ollama (gemma3:1b) |
| **Vector DB** | Pattern Matching | ChromaDB |
| **Charts** | Visualizations | Apache ECharts |

---

## Supported Queries

### 1. Performance Metrics
- "What's the CPU usage for Server1 on Jan 5?"
- "Show memory stats for all servers yesterday"
- "Disk performance for Jan 4 to Jan 7"

### 2. Trend Analysis
- "CPU trend for Server2 from Jan 5 to Jan 8"
- "Network trend on Jan 6 from 10am to 4pm"

### 3. Data Export
- "Export CPU data for Server1 from Jan 5 to Jan 10 as CSV"
- "Give me memory data for Jan 6"

### 4. Comparative Analysis
- "Compare CPU between Server1 and Server2 on Jan 5"
- "Which server has highest memory usage?"

---

## Quick Setup (5 Minutes)

### Prerequisites
- Python 3.11+
- PostgreSQL 16 with TimescaleDB
- Ollama installed

### Steps

```bash
# 1. Activate virtual environment
nmonenv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure database in nmon_project/settings.py
# Update DATABASES section with your PostgreSQL credentials

# 4. Run migrations
python manage.py migrate

# 5. Setup Ollama model
ollama create performance-insights -f Modelfile

# 6. Start server
python manage.py runserver 8080

# 7. Open browser
http://localhost:8080/chatbot/
```

---

## Key Features

### ✅ Natural Language Processing
Ask questions like you're talking to a colleague:
- "How was Server1 doing yesterday?"
- "Show me the busiest day last week"

### ✅ Intelligent Date Parsing
Flexible date formats:
- `jan 5`, `january 5`, `jan5`
- `jan 5 to jan 8`
- `jan 5 10am to 4pm`
- `jan5 2pm to jan6 6am` (cross-day)

### ✅ Real-Time Analytics
- CPU: User%, System%, Wait%, Saturation events
- Memory: Usage%, Free MB, Swap%, Pressure events
- Disk: Busy%, Read/Write MB, Utilization events
- Network: RX/TX KB/s, Traffic spikes

### ✅ CSV Export
- Download up to 50,000 rows
- Automatic date range detection
- One-click download

### ✅ Anomaly Detection
- Compares current metrics to historical patterns
- Identifies unusual behavior
- Suggests similar past incidents

### ✅ Theme Toggle
- Dark mode for night viewing
- Light mode for presentations
- Persists your preference

---

## Data Flow

```
User Query
    ↓
Django API (views.py)
    ↓
Ollama AI → Intent Detection (9 types)
    ↓
Query Builder (Django ORM)
    ↓
TimescaleDB → Fetch Data
    ↓
Response Formatter
    ↓
JSON Response (text + graph data)
    ↓
Frontend Renderer (ECharts)
    ↓
User sees: Text answer + Interactive chart
```

**Total Time:** <500ms from question to visualization

---

## Metrics Explained

### CPU Performance
**Formula:** `AVG(user%) + AVG(sys%) + AVG(wait%)`
- **User%** - Application CPU usage
- **System%** - OS kernel CPU usage
- **Wait%** - Waiting for I/O operations

### Memory Usage
**Formula:** `(Total - Free) / Total * 100`
- Tracks actual used memory
- Monitors swap usage (should be low)
- Detects memory pressure events (>90%)

### Disk Activity
**Formula:** `AVG(busy%)`
- **Busy%** - Time disk was actively servicing requests
- **Read/Write MB** - Total data transferred
- **High Utilization** - Events where busy% > 80%

### Network Traffic
**Formula:** `RX KB/s + TX KB/s`
- **RX** - Received (download)
- **TX** - Transmitted (upload)
- **Spikes** - Unusual traffic bursts

---

## File Structure (Essential Files)

```
Nmon_Project/
├── manage.py              # Django startup
├── config.py              # DB connection
├── requirements.txt       # Python packages
├── Modelfile              # Ollama AI config
│
├── nmon_monitor/
│   ├── views.py          # Main logic (chatbot, API)
│   ├── models.py         # Database tables
│   └── urls.py           # URL routes
│
├── templates/
│   └── chatbot.html      # Chat interface
│
└── nmon_project/
    └── settings.py        # Django config
```

---

## Common Use Cases

### 1. Daily Health Check
> "Show me all server performance yesterday"

See overview of all servers, identify issues quickly.

### 2. Incident Investigation
> "CPU trend for Server2 from Jan 5 to Jan 8"

Visualize when problem started and how it progressed.

### 3. Capacity Planning
> "What's the peak memory usage for Server1 last week?"

Plan upgrades based on actual peak usage.

### 4. Reporting
> "Export disk data for all servers from Jan 1 to Jan 10"

Download CSV for executive reports or deeper analysis.

---

## Tips for Best Results

### Query Writing Tips
✅ **Good:** "Show CPU for Server1 on Jan 5"  
❌ **Avoid:** "cpu server1 jan5" (too terse)

✅ **Good:** "Memory trend from Jan 4 to Jan 7"  
❌ **Avoid:** "memory 4-7" (ambiguous)

### Date Format Tips
- Use full month names or abbreviations: `jan`, `january`
- Separate ranges with "to": `jan 5 to jan 8`
- Times: `10am`, `2pm`, `6:30pm`

### Export Tips
- Exports are limited to 50,000 rows
- Files auto-delete after download
- Use specific date ranges for faster exports

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "No data found" | Check server name spelling (case-sensitive) |
| "Invalid date" | Use format: `jan 5` or `january 5` |
| "Model not found" | Run: `ollama create performance-insights -f Modelfile` |
| Empty graphs | Verify data exists for that date range |
| Slow responses | Check database connection and Ollama status |

---

## Performance Expectations

| Servers | Date Range | Response Time |
|---------|-----------|---------------|
| 1 server | 1 day | <200ms |
| 1 server | 7 days | <500ms |
| 3 servers | 1 day | <400ms |
| 3 servers | 7 days | <800ms |

*Times include: Query parsing + AI intent + DB query + rendering*

---

## Next Steps

1. **Try sample queries** in the chatbot
2. **Explore different date ranges** and metrics
3. **Export CSV data** for offline analysis
4. **Check anomaly detection** via `/api/anomalies/detect/`
5. **Customize themes** with the theme toggle

---

## Getting Help

- **Setup Issues**: See [DJANGO_SETUP.md](DJANGO_SETUP.md)
- **Vector DB**: See [VECTOR_DB_GUIDE.md](VECTOR_DB_GUIDE.md)
- **AI Integration**: See [LANGCHAIN_README.md](LANGCHAIN_README.md)
- **Full Documentation**: See [README.md](README.md)

---

**Ready to start? Open http://localhost:8080/chatbot/ and ask your first question!** 🚀
