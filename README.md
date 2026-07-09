# ServerSense AI Performance Insights

AI-Powered Server Performance Monitoring with Intelligent Chatbot Interface

---

## 🎯 Overview

ServerSense AI Performance Insights is an intelligent monitoring system that transforms raw server performance data into actionable insights. Ask questions in plain English and get instant answers with interactive visualizations, trend analysis, and AI-powered recommendations.

**Key Features:**
- 🤖 **AI-Powered Chatbot** - Natural language queries with instant responses
- 📊 **Real-Time Analytics** - CPU, Memory, Disk, Network monitoring
- 📈 **Interactive Visualizations** - Dynamic charts powered by ECharts
- 🔍 **Anomaly Detection** - AI-based pattern matching using vector embeddings
- 💾 **CSV Export** - Download performance data for offline analysis
- 🌙 **Dark/Light Theme** - User-friendly interface with theme toggle

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    User Interface                            │
│              (Chatbot - Natural Language)                    │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       v
┌─────────────────────────────────────────────────────────────┐
│                  Django REST API                             │
│           (Intent Detection + Query Routing)                 │
└───────┬──────────────────────────────────┬─────────────────┘
        │                                   │
        v                                   v
┌───────────────────┐            ┌──────────────────────┐
│   Ollama AI       │            │   TimescaleDB        │
│ (Intent Detection)│            │ (Time-Series Data)   │
└───────────────────┘            └──────────────────────┘
                                           │
                                           v
                                 ┌──────────────────────┐
                                 │     ChromaDB         │
                                 │  (Vector Patterns)   │
                                 └──────────────────────┘
```

---

## 📋 Prerequisites

- **Python**: 3.11 or higher
- **PostgreSQL**: 16.x with TimescaleDB extension
- **Ollama**: Local AI model runtime
- **Node.js**: (Optional) For frontend build tools

---

## 🚀 Quick Start

### 1. Clone the Repository
```bash
cd Nmon_Project
```

### 2. Create Virtual Environment
```bash
python -m venv nmonenv
# Windows
nmonenv\Scripts\activate
# Linux/Mac
source nmonenv/bin/activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Database
Update `nmon_project/settings.py` with your PostgreSQL credentials:
```python
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'nmon_performance_db',
        'USER': 'your_username',
        'PASSWORD': 'your_password',
        'HOST': 'localhost',
        'PORT': '5432',
    }
}
```

### 5. Run Migrations
```bash
python manage.py migrate
```

### 6. Start Ollama Model
```bash
ollama create performance-insights -f Modelfile
ollama run performance-insights
```

### 7. Start Django Server
```bash
python manage.py runserver 8080
```

### 8. Access the Application
Open your browser and navigate to:
- **Dashboard**: http://localhost:8080/
- **Chatbot**: http://localhost:8080/chatbot/

---

## 💬 Using the Chatbot

### Example Queries

**Performance Metrics:**
```
"Show me CPU performance for Sampleserver1 on Jan 5"
"What's the memory usage for all servers yesterday?"
"Display disk performance for Jan 4 to Jan 7"
```

**Trend Analysis:**
```
"Show CPU trend for Sampleserver2 from Jan 5 to Jan 8"
"Network trend for server1 on Jan 6 from 10am to 4pm"
```

**CSV Export:**
```
"Export CPU data for Sampleserver1 from Jan 5 to Jan 10"
"Give me memory data CSV for all servers on Jan 6"
```

**Date Format Support:**
- Full day: `jan 5`, `jan5`, `january 5`
- Date range: `jan 5 to jan 8`, `jan5-jan8`
- With time: `jan 5 10am to 4pm`, `jan5 2pm to jan6 6am`

---

## 📊 Key Metrics Tracked

### CPU Metrics
- Average CPU Usage (User + System + Wait)
- Peak CPU Utilization
- CPU Saturation Events
- High Wait Time Events

### Memory Metrics
- Average Memory Usage Percentage
- Peak Memory Usage
- Memory Free (MB)
- Swap Usage Percentage
- Memory Pressure Events
- Swap Activity Events

### Disk Metrics
- Average Disk Busy Percentage
- Peak Disk Utilization
- Total Read/Write (MB)
- High Utilization Events

### Network Metrics
- Total RX/TX (MB)
- Average RX/TX (KB/s)
- Traffic Spike Events

---

## 🔧 Configuration

### Ollama Model Configuration
The `Modelfile` defines 9 intent types for query classification:
- **Priority 0**: CSV Export
- **Priority 1**: Metric Queries
- **Priority 2**: Trend Analysis, Full Analysis
- **Priority 3**: Root Cause, Comparison
- **Priority 4**: Recommendations, Troubleshooting
- **Priority 5**: Alerts

### Vector Database Setup
```bash
# Populate vector database with historical patterns
python testing_scripts/populate_vectordb_5servers.py
```

This creates:
- Performance pattern embeddings (11-dimensional vectors)
- Normal baseline patterns
- Incident knowledge base

---

## 📁 Project Structure

```
Nmon_Project/
├── manage.py                    # Django management script
├── config.py                    # Database configuration
├── vector_db_service.py         # ChromaDB vector operations
├── langchain_service.py         # LangChain integration
├── requirements.txt             # Python dependencies
├── Modelfile                    # Ollama model configuration
├── Sampleserver1.nmon           # Sample NMON data
│
├── nmon_project/                # Django project settings
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
│
├── nmon_monitor/                # Main Django app
│   ├── models.py               # Database models
│   ├── views.py                # API endpoints & chatbot logic
│   ├── serializers.py          # DRF serializers
│   └── urls.py                 # URL routing
│
├── templates/                   # HTML templates
│   ├── home.html
│   ├── chatbot.html
│   ├── dashboard.html
│   └── analytics.html
│
├── static/                      # Static assets (CSS, JS)
│   ├── css/
│   └── js/
│
├── testing_scripts/             # Test & utility scripts
│   ├── populate_vectordb_5servers.py
│   ├── generate_5_servers_10_days.py
│   └── test_chatbot_comprehensive.py
│
└── csvdata/                     # CSV data & exports
    └── temp_exports/            # Temporary CSV downloads
```

---

## 🔍 API Endpoints

### Chatbot
- `POST /api/chatbot/ask/` - Main chatbot endpoint

### Analytics
- `GET /api/servers/` - List all servers
- `GET /api/metrics/cpu/?hostname=server1&date=2026-01-05` - CPU metrics
- `GET /api/metrics/memory/?hostname=server1&date=2026-01-05` - Memory metrics
- `GET /api/metrics/disk/?hostname=server1&date=2026-01-05` - Disk metrics
- `GET /api/metrics/network/?hostname=server1&date=2026-01-05` - Network metrics

### Export
- `POST /api/export/csv/` - Generate CSV export
- `GET /api/export/download/<file_id>/` - Download CSV file

### Vector DB (Anomaly Detection)
- `GET /api/anomalies/detect/` - Detect anomalies across servers
- `POST /api/patterns/similar/` - Find similar performance patterns
- `POST /api/semantic-search/` - Natural language pattern search

---

## 🎨 Features in Detail

### 1. AI Intent Detection
Uses Ollama's fine-tuned model to understand user queries:
- Parses natural language questions
- Extracts server names, metrics, dates, and time ranges
- Routes to appropriate handler based on intent

### 2. Time-Series Analytics
Powered by TimescaleDB for efficient time-series queries:
- Hourly aggregated data
- Fast range queries
- Automatic data retention policies

### 3. Vector-Based Anomaly Detection
Uses ChromaDB for intelligent pattern matching:
- 11-dimensional performance vectors
- Cosine similarity comparisons
- Historical incident matching

### 4. Interactive Visualizations
ECharts-powered dynamic graphs:
- Zoomable time-series charts
- Multi-metric overlays
- Real-time data updates

---

## 📊 Performance Characteristics

| Operation | Average Time |
|-----------|--------------|
| Query Parsing | <10ms |
| Intent Detection (Ollama) | 50-100ms |
| Database Query | 50-200ms |
| Vector Search | 50-100ms |
| Chart Rendering | <200ms |
| **Total Response Time** | **<500ms** |

---

## 🔐 Security Considerations

- Database credentials stored in environment variables
- CORS configured for specific origins
- SQL injection protection via Django ORM
- CSV export file cleanup (auto-delete after download)

---

## 🐛 Troubleshooting

### Issue: "Ollama model not found"
```bash
ollama create performance-insights -f Modelfile
```

### Issue: "Database connection error"
- Verify PostgreSQL is running
- Check credentials in `settings.py`
- Ensure TimescaleDB extension is enabled

### Issue: "Vector DB not available"
```bash
pip install chromadb
python testing_scripts/populate_vectordb_5servers.py
```

### Issue: "No data in graphs"
- Run data generation script:
```bash
python testing_scripts/generate_5_servers_10_days.py
```

---

## 📈 Future Enhancements

- [ ] Multi-tenancy support (multiple organizations)
- [ ] User authentication & role-based access
- [ ] Email/Slack alerts for anomalies
- [ ] Predictive capacity planning
- [ ] Mobile app for monitoring
- [ ] Azure/AWS deployment support

---

## 📝 License

This project is proprietary software for internal use.

---

## 👥 Support

For issues or questions:
- Check the [VECTOR_DB_GUIDE.md](VECTOR_DB_GUIDE.md) for vector database setup
- Review [DJANGO_SETUP.md](DJANGO_SETUP.md) for Django configuration
- See [LANGCHAIN_README.md](LANGCHAIN_README.md) for AI integration details

---

## 🙏 Acknowledgments

- **Django** - Web framework
- **TimescaleDB** - Time-series database
- **Ollama** - Local AI inference
- **ChromaDB** - Vector database
- **ECharts** - Charting library
- **Tailwind CSS** - UI styling

---

**Built with ❤️ for intelligent server performance monitoring**
