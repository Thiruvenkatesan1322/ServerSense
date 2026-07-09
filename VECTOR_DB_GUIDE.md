# ServerSense AI Vector DB Integration - Complete Guide

## 🎯 What Has Been Implemented

This implementation adds **intelligent anomaly detection and pattern matching** to your ServerSense AI monitoring system using ChromaDB (Vector Database).

---

## 📦 Components Created

### 1. **vector_db_service.py**
Core service for managing ChromaDB collections:
- `NmonVectorDB` class with methods for:
  - Storing performance snapshots as vector embeddings
  - Storing "normal" performance patterns
  - Storing incident knowledge (past problems + solutions)
  - Finding similar patterns using vector similarity
  - Detecting anomalies
  - Semantic search using natural language

### 2. **populate_vector_db.py**
Data ingestion script that:
- Reads 1 week of performance data from TimescaleDB
- Creates vector embeddings for each time period
- Identifies and stores normal patterns (baseline, peak hours, quiet hours)
- Populates incident knowledge base with 5 sample incidents

### 3. **anomaly_detector.py**
Real-time anomaly detection service:
- Fetches current metrics from database
- Compares to normal patterns using vector similarity
- Finds similar historical patterns
- Matches current symptoms to past incidents
- Generates actionable recommendations

### 4. **Enhanced views.py**
Updated Django views with:
- Vector DB imports and initialization
- New API endpoints for anomaly detection
- Enhanced chatbot with pattern matching intelligence
- Automatic incident suggestions in chatbot responses

### 5. **Updated urls.py**
New API endpoints:
- `/api/anomalies/detect/` - Detect anomalies across all servers
- `/api/patterns/similar/` - Find similar patterns
- `/api/semantic-search/` - Natural language search
- `/api/vector-db/stats/` - Vector DB statistics

---

## 🚀 Setup Instructions

### Step 1: Install ChromaDB
```bash
pip install chromadb
```

### Step 2: Populate the Vector Database
```bash
python populate_vector_db.py
```

This will:
- Read performance data from your TimescaleDB
- Create embeddings for Sampleserver1, Sampleserver2, Sampleserver3
- Store normal patterns
- Create incident knowledge base

Expected output:
```
================================================================================
ServerSense AI Vector Database Population Script
================================================================================

1. Initializing Vector Database...

2. Connecting to TimescaleDB...

3. Processing Sampleserver1...
  Fetching performance snapshots...
  ✓ Found 168 snapshots
  Storing snapshots in Vector DB...
  ✓ Stored 28 snapshots
  Creating normal patterns for Sampleserver1...
  ✓ Created 3 normal patterns for Sampleserver1

... (repeats for each server)

4. Creating Incident Knowledge Base...
✓ Created 5 sample incidents in knowledge base

================================================================================
VECTOR DATABASE POPULATION COMPLETE
================================================================================

Statistics:
  Performance Snapshots: 84
  Normal Patterns: 9
  Incidents: 5
  Last Updated: 2026-01-18T10:30:00

✅ Vector DB is ready for anomaly detection and pattern matching!
```

### Step 3: Test Anomaly Detection
```bash
python anomaly_detector.py
```

This will analyze all servers and show:
- Current metrics
- Anomaly detection results
- Similar historical patterns
- Matching past incidents
- Actionable recommendations

### Step 4: Start Django Server
```bash
python manage.py runserver
```

---

## 💡 How to Use

### 1. **Enhanced Chatbot**

The chatbot now has intelligent pattern matching. Try these questions:

**Normal questions (enhanced with vector DB):**
```
"How is Sampleserver2 doing?"
```

**If there's an anomaly, you'll get:**
```
Current Status
--------------
Sampleserver2 is currently RANK #1 (HIGHEST) for CPU usage at 65.2%...

🔍 ANOMALY DETECTED:
Current behavior is 45.3% different from normal patterns
Closest normal pattern: baseline_normal

🎯 SIMILAR PAST INCIDENTS FOUND:

Incident: cpu_spike_infinite_loop (Match: 87.5%)
Solution: Identified process with high CPU using 'top' command. 
Killed runaway process. Fixed bug in application code causing infinite loop.
```

### 2. **API Endpoints**

**Detect Anomalies:**
```bash
curl http://localhost:8000/api/anomalies/detect/
```

Returns:
```json
{
  "anomalies": [
    {
      "hostname": "Sampleserver1",
      "is_anomaly": false,
      "anomaly_score": 0.85,
      "normal_pattern": "baseline_normal",
      "similar_incidents": [],
      "recommendations": ["System metrics within normal ranges"]
    },
    {
      "hostname": "Sampleserver2",
      "is_anomaly": true,
      "anomaly_score": 0.55,
      "similar_incidents": [
        {
          "incident_type": "memory_leak",
          "similarity": 0.78,
          "solution": "Restarted application service..."
        }
      ]
    }
  ]
}
```

**Find Similar Patterns:**
```bash
curl -X POST http://localhost:8000/api/patterns/similar/ \
  -H "Content-Type: application/json" \
  -d '{
    "metrics": {"cpu": 65, "memory": 80, "disk_busy": 40},
    "hostname": "Sampleserver1",
    "n_results": 3
  }'
```

**Semantic Search:**
```bash
curl -X POST http://localhost:8000/api/semantic-search/ \
  -H "Content-Type: application/json" \
  -d '{
    "query": "when was the server slow but had high memory",
    "collection": "performance_patterns",
    "n_results": 5
  }'
```

**Vector DB Stats:**
```bash
curl http://localhost:8000/api/vector-db/stats/
```

---

## 🔍 What Insights You Get

### 1. **Anomaly Detection**
- Compares current state to historical "normal" patterns
- Alerts when behavior is unusual (< 70% similarity)
- Not just threshold-based, but pattern-based

### 2. **Root Cause Analysis**
- Matches current symptoms to past incidents
- Provides solutions that worked before
- Example: "This looks like the memory leak from Jan 5"

### 3. **Pattern Discovery**
- Find when similar situations occurred
- Example: "This pattern appeared 3 times last week during peak hours"

### 4. **Intelligent Recommendations**
- Based on historical resolutions
- Example: "Last time this happened, restarting the service fixed it"

### 5. **Semantic Search**
- Natural language queries
- Example: "find times when network was high but CPU was low"

---

## 📊 Sample Incident Knowledge Base

The system comes pre-populated with 5 incident types:

1. **Memory Leak** - Gradual memory increase, 95% usage
2. **CPU Spike (Infinite Loop)** - 98% CPU, low I/O
3. **Disk I/O Bottleneck** - 95% disk busy, high wait time
4. **Network Saturation** - DDoS-like traffic
5. **Connection Pool Exhausted** - Database connections maxed out

Each incident includes:
- Symptom metrics
- Root cause description
- Proven solution

---

## 🎨 Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Django Application                        │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌───────────────┐         ┌──────────────────┐             │
│  │   Chatbot     │────────>│  Vector DB       │             │
│  │  (Enhanced)   │         │  Intelligence    │             │
│  └───────────────┘         └──────────────────┘             │
│         │                           │                        │
│         │                           │                        │
│         v                           v                        │
│  ┌──────────────────────────────────────────┐               │
│  │        API Endpoints                      │               │
│  ├──────────────────────────────────────────┤               │
│  │ • /api/anomalies/detect/                 │               │
│  │ • /api/patterns/similar/                 │               │
│  │ • /api/semantic-search/                  │               │
│  └──────────────────────────────────────────┘               │
│                                                               │
└───────────────┬──────────────────────┬──────────────────────┘
                │                      │
                v                      v
       ┌────────────────┐    ┌──────────────────┐
       │  TimescaleDB   │    │    ChromaDB      │
       │ (Time-Series)  │    │  (Vector Store)  │
       ├────────────────┤    ├──────────────────┤
       │ • Raw metrics  │    │ • Patterns       │
       │ • Aggregations │    │ • Incidents      │
       │ • Analytics    │    │ • Embeddings     │
       └────────────────┘    └──────────────────┘
```

---

## 🔄 Continuous Learning

To keep the vector DB updated with new patterns:

```bash
# Run daily to capture new patterns
python populate_vector_db.py
```

To add new incidents:
```python
from vector_db_service import NmonVectorDB
from datetime import datetime

vector_db = NmonVectorDB()

vector_db.store_incident(
    incident_id="INC-2026-006",
    hostname="Sampleserver1",
    incident_type="your_incident_type",
    description="What happened",
    symptoms_metrics={
        "cpu": 75,
        "memory": 85,
        # ... other metrics
    },
    solution="How you fixed it",
    occurred_at=datetime.now()
)
```

---

## ✅ Success Indicators

After setup, you should see:

1. ✅ ChromaDB directory created (`./chroma_db/`)
2. ✅ `populate_vector_db.py` completes without errors
3. ✅ `anomaly_detector.py` shows analysis for all 3 servers
4. ✅ Chatbot provides incident suggestions when anomalies detected
5. ✅ API endpoints return valid JSON

---

## 🐛 Troubleshooting

**Issue: "Vector DB not available"**
```bash
pip install chromadb
python populate_vector_db.py
```

**Issue: Database connection errors**
- Check TimescaleDB is running
- Verify credentials in `populate_vector_db.py` and `anomaly_detector.py`

**Issue: No anomalies detected**
- This is good! It means servers are operating normally
- To test: manually create unusual metrics in database

---

## 📚 Next Steps

1. **Run populate_vector_db.py** to initialize the system
2. **Test with anomaly_detector.py** to see it in action
3. **Ask the chatbot** about server performance
4. **Monitor the API endpoints** in your applications
5. **Add your own incidents** as they occur

Enjoy your intelligent ServerSense AI monitoring system! 🚀
