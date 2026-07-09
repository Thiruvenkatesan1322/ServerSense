# Django ServerSense AI Performance Monitoring - Setup Guide

## 🚀 Quick Start

### 1. Install Django Dependencies

```bash
pip install -r django_requirements.txt
```

### 2. Run Django Migrations (optional - tables already exist)

Since we're using existing PostgreSQL tables, Django won't modify them:

```bash
python manage.py migrate
```

### 3. Create Django Superuser (for admin panel)

```bash
python manage.py createsuperuser
```

### 4. Collect Static Files

```bash
python manage.py collectstatic --noinput
```

### 5. Run Development Server

```bash
python manage.py runserver
```

The server will start at: **http://127.0.0.1:8000/**

---

## 📂 Project Structure

```
Nmon_Project/
├── manage.py                    # Django management script
├── django_requirements.txt      # Django dependencies
│
├── nmon_project/               # Main Django project
│   ├── __init__.py
│   ├── settings.py             # Project settings
│   ├── urls.py                 # Main URL configuration
│   ├── wsgi.py                 # WSGI configuration
│   └── asgi.py                 # ASGI configuration
│
├── nmon_monitor/               # Django app for ServerSense AI monitoring
│   ├── __init__.py
│   ├── models.py               # Database models (map to existing tables)
│   ├── views.py                # Views and API endpoints
│   ├── urls.py                 # App URL patterns
│   ├── serializers.py          # REST API serializers
│   ├── admin.py                # Django admin configuration
│   └── apps.py                 # App configuration
│
├── templates/                  # HTML templates (you'll add these)
│   ├── dashboard.html
│   ├── cpu_metrics.html
│   ├── memory_metrics.html
│   ├── disk_metrics.html
│   ├── network_metrics.html
│   └── analytics.html
│
└── static/                     # Static files (CSS, JS, images)
    ├── css/
    ├── js/
    └── images/
```

---

## 🌐 Available URLs

### HTML Pages
- `/` - Main dashboard
- `/cpu/` - CPU metrics page
- `/memory/` - Memory metrics page
- `/disk/` - Disk metrics page
- `/network/` - Network metrics page
- `/analytics/` - Analytics page

### API Endpoints

#### Dashboard Data
- `GET /api/dashboard-data/` - Comprehensive dashboard data

#### Summary Endpoints
- `GET /api/cpu-summary/` - CPU performance summary
- `GET /api/memory-summary/` - Memory performance summary
- `GET /api/disk-summary/` - Disk performance summary
- `GET /api/network-summary/` - Network performance summary
- `GET /api/performance-trends/?days=7` - Performance trends

#### Raw Data Endpoints (with pagination)
- `GET /api/cpu/` - CPU metrics
- `GET /api/memory/` - Memory metrics
- `GET /api/disk/` - Disk metrics
- `GET /api/network/` - Network metrics

#### Analytics Endpoints
- `GET /api/cpu-analytics/` - CPU analytics
- `GET /api/memory-analytics/` - Memory analytics
- `GET /api/disk-analytics/` - Disk analytics
- `GET /api/network-analytics/` - Network analytics
- `GET /api/daily-summary/` - Daily summaries
- `GET /api/capacity-insights/` - Capacity planning insights

### Query Parameters (for filtering)
- `?hostname=Sampleserver1`
- `?start_date=2025-12-01`
- `?end_date=2025-12-02`
- `?disk_name=sda1`
- `?interface=eth1`

---

## 🎨 Template Variables Available

When you create HTML templates, these API endpoints will provide data:

### Dashboard Template (`dashboard.html`)
```javascript
// Fetch dashboard data
fetch('/api/dashboard-data/')
    .then(response => response.json())
    .then(data => {
        // data.daily_summary
        // data.cpu_analytics
        // data.memory_analytics
        // data.disk_analytics
        // data.network_analytics
        // data.capacity_insights
    });
```

### CPU Template (`cpu_metrics.html`)
```javascript
fetch('/api/cpu-summary/')
    .then(response => response.json())
    .then(data => {
        // data.summary.avg_user
        // data.summary.avg_sys
        // data.summary.total_saturation
        // data.hourly_data (array of 24 hours)
    });
```

### Memory Template (`memory_metrics.html`)
```javascript
fetch('/api/memory-summary/')
    .then(response => response.json())
    .then(data => {
        // data.summary.avg_used
        // data.summary.peak_used
        // data.summary.total_pressure
        // data.hourly_data
    });
```

---

## 🔧 Configuration

### Database Settings (already configured)
```python
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'nmon_db',
        'USER': 'MnsUser',
        'PASSWORD': 'NMON2026',
        'HOST': 'localhost',
        'PORT': '5432',
    }
}
```

### Models
All models are set with `managed = False` - Django won't modify existing tables.

---

## 📊 Admin Panel

Access at: **http://127.0.0.1:8000/admin/**

View and search all ServerSense AI data through Django admin interface.

---

## 🧪 Testing API Endpoints

```bash
# Test dashboard data
curl http://127.0.0.1:8000/api/dashboard-data/

# Test CPU summary
curl http://127.0.0.1:8000/api/cpu-summary/

# Test with filters
curl "http://127.0.0.1:8000/api/cpu/?hostname=Sampleserver1&start_date=2025-12-01"
```

---

## 📝 Next Steps

1. **Create HTML templates** in the `templates/` folder
2. **Add CSS/JavaScript** in the `static/` folder
3. **Use the API endpoints** to fetch data dynamically
4. **Customize the dashboard** with charts (Chart.js, D3.js, etc.)

---

## 🎯 Example AJAX Call for Charts

```javascript
// Fetch CPU analytics for chart
fetch('/api/cpu-analytics/')
    .then(response => response.json())
    .then(data => {
        const times = data.results.map(item => item.time);
        const cpuUsage = data.results.map(item => 
            parseFloat(item.avg_user_pct) + parseFloat(item.avg_sys_pct)
        );
        
        // Use times and cpuUsage arrays to create chart
        createChart(times, cpuUsage);
    });
```

---

## 🚨 Important Notes

- All models use `managed = False` - existing database tables won't be modified
- CORS is enabled for API access from frontend
- REST Framework pagination is set to 100 records per page
- Static files will be collected to `staticfiles/` directory
- Templates should be placed in `templates/` directory

---

## 💡 Ready for HTML Templates!

The Django backend is fully set up and ready. You can now:
1. Create beautiful HTML templates
2. Use the API endpoints to fetch real-time data
3. Build interactive dashboards with JavaScript/jQuery
4. Add charts and visualizations

All API endpoints are working and connected to your PostgreSQL+TimescaleDB database!
