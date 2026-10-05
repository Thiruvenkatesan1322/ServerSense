"""
URL patterns for NMON Monitor app.
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views
from . import intelligence_views

# Create router for ViewSets
router = DefaultRouter()
router.register(r'cpu', views.NmonCpuViewSet, basename='cpu')
router.register(r'memory', views.NmonMemoryViewSet, basename='memory')
router.register(r'disk', views.NmonDiskViewSet, basename='disk')
router.register(r'network', views.NmonNetworkViewSet, basename='network')
router.register(r'cpu-analytics', views.NmonCpuAnalyticsViewSet, basename='cpu-analytics')
router.register(r'memory-analytics', views.NmonMemoryAnalyticsViewSet, basename='memory-analytics')
router.register(r'disk-analytics', views.NmonDiskAnalyticsViewSet, basename='disk-analytics')
router.register(r'network-analytics', views.NmonNetworkAnalyticsViewSet, basename='network-analytics')
router.register(r'daily-summary', views.NmonDailySummaryViewSet, basename='daily-summary')
router.register(r'capacity-insights', views.NmonCapacityInsightsViewSet, basename='capacity-insights')

urlpatterns = [
    # HTML Views
    path('', views.home_view, name='home'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('cpu/', views.cpu_view, name='cpu'),
    path('memory/', views.memory_view, name='memory'),
    path('disk/', views.disk_view, name='disk'),
    path('network/', views.network_view, name='network'),
    path('analytics/', views.analytics_view, name='analytics'),
    path('chatbot/', views.chatbot_view, name='chatbot'),
    path('architecture/', views.architecture_view, name='architecture'),
    path('how-it-works/', views.how_it_works_view, name='how-it-works'),
    path('incidents/', views.incidents_view, name='incidents'),
    path('tickets/', views.cpu_tickets_view, name='cpu-tickets'),
    path('agent-learning/', views.agent_learning_view, name='agent-learning'),
    path('capacity/', views.capacity_view, name='capacity'),
    path('comparison/', views.comparison_view, name='comparison'),
    
    # API Endpoints
    path('api/', include(router.urls)),
    path('api/dashboard-data/', views.dashboard_data, name='dashboard-data'),
    path('api/cpu-summary/', views.cpu_summary, name='cpu-summary'),
    path('api/memory-summary/', views.memory_summary, name='memory-summary'),
    path('api/disk-summary/', views.disk_summary, name='disk-summary'),
    path('api/network-summary/', views.network_summary, name='network-summary'),
    path('api/performance-trends/', views.performance_trends, name='performance-trends'),
    path('api/chatbot/ask/', views.chatbot_ask, name='chatbot-ask'),
    path('api/chatbot/cancel/', views.chatbot_cancel, name='chatbot-cancel'),
    path('api/chatbot/agent/decision/', views.chatbot_agent_decision, name='chatbot-agent-decision'),
    path('api/chatbot/agent/decision/stream/', views.chatbot_agent_decision_stream, name='chatbot-agent-decision-stream'),
    path('api/incidents/start/stream/', views.incident_start_stream, name='incident-start-stream'),
    path('api/incidents/start/', views.incident_start, name='incident-start'),
    path('api/cpu-tickets/', views.cpu_tickets, name='cpu-ticket-list'),
    path('api/cpu-tickets/<uuid:ticket_id>/', views.cpu_ticket_detail, name='cpu-ticket-detail'),
    path('api/incidents/<str:run_id>/handoff/', views.incident_handoff, name='incident-handoff'),
    path('api/incidents/<str:run_id>/report/', views.incident_report, name='incident-report'),
    path('api/incidents/<str:run_id>/report/pdf/', views.incident_report_pdf, name='incident-report-pdf'),
    path('api/agent-learning/weekly/', views.agent_learning_weekly, name='agent-learning-weekly'),
    path('api/agent-learning/demo/', views.agent_learning_demo, name='agent-learning-demo'),
    path('api/agent-learning/proposals/<uuid:proposal_id>/decision/', views.agent_policy_proposal_decision, name='agent-policy-proposal-decision'),
    path('api/agent-learning/policies/<str:version>/rollback/', views.agent_policy_rollback, name='agent-policy-rollback'),
    path('api/chatbot/nl-query/', views.chatbot_nl_query, name='chatbot-nl-query'),
    path('api/chatbot/ask/stream/', views.chatbot_ask_stream, name='chatbot-ask-stream'),
    path('api/chatbot/langchain/', views.chatbot_ask_langchain, name='chatbot-langchain'),
    path('api/chatbot/chart/', views.get_chart_data, name='chart-data'),
    path('api/chatbot/metadata/', views.chatbot_metadata, name='chatbot-metadata'),
    path('api/chatbot/memory/clear/', views.chatbot_clear_memory, name='chatbot-clear-memory'),
    path('api/chatbot/memory/summary/', views.chatbot_session_summary, name='chatbot-session-summary'),

    # Persistent chat history (PostgreSQL-backed, replaces in-memory cache)
    path('api/chatbot/history/', views.chatbot_history_list, name='chatbot-history-list'),
    path('api/chatbot/history/<str:session_id>/', views.chatbot_history_get, name='chatbot-history-get'),
    path('api/chatbot/history/<str:session_id>/delete/', views.chatbot_history_delete, name='chatbot-history-delete'),

    # Bookmarks
    path('api/chatbot/bookmarks/', views.bookmarks_list, name='chatbot-bookmarks-list'),
    path('api/chatbot/bookmarks/toggle/', views.bookmarks_toggle, name='chatbot-bookmarks-toggle'),
    path('api/chatbot/bookmarks/check/', views.bookmarks_check, name='chatbot-bookmarks-check'),

    # User preferences (theme, sidebar)
    path('api/preferences/', views.user_preferences_get, name='user-preferences-get'),
    path('api/preferences/update/', views.user_preferences_update, name='user-preferences-update'),

    # Capacity planning
    path('api/capacity/report/', views.capacity_report, name='capacity-report'),
    path('api/capacity/what-if/', views.capacity_what_if, name='capacity-what-if'),

    # Chat history & anomaly PDF export
    path('api/chat/history/<str:session_id>/export/', views.chatbot_history_export, name='chat-history-export'),
    path('api/anomaly/export/', views.anomaly_export_pdf, name='anomaly-export-pdf'),

    # Metric comparison
    path('api/comparison/', views.comparison_data, name='comparison-data'),
    
    # CSV Export Download Endpoint
    path('api/export/download/<str:file_id>/', views.download_csv_export, name='download-csv-export'),
    
    # Health Score Endpoint
    path('api/health-score/', views.get_health_score, name='health-score'),
    
    # Vector DB Enhanced Endpoints
    path('api/anomalies/detect/', views.detect_anomalies, name='detect-anomalies'),
    path('api/patterns/similar/', views.find_similar_patterns, name='find-similar-patterns'),
    path('api/semantic-search/', views.semantic_search_performance, name='semantic-search'),
    path('api/vector-db/stats/', views.get_vector_db_stats, name='vector-db-stats'),

    # Operational intelligence APIs
    path('api/intelligence/recurrence/', intelligence_views.recurring_patterns, name='intelligence-recurrence'),
    path('api/intelligence/baselines/', intelligence_views.time_aware_baselines, name='intelligence-baselines'),
    path('api/intelligence/episodes/', intelligence_views.incident_episodes, name='intelligence-episodes'),
    path('api/intelligence/timeline/', intelligence_views.root_cause_timeline, name='intelligence-timeline'),
    path('api/intelligence/forecast/', intelligence_views.capacity_forecast, name='intelligence-forecast'),
    path('api/intelligence/cross-server/', intelligence_views.cross_server_patterns, name='intelligence-cross-server'),
    path('api/intelligence/search/', intelligence_views.historical_search, name='intelligence-search'),
    path('api/intelligence/playbook/', intelligence_views.playbook, name='intelligence-playbook'),
    path('api/intelligence/health/', intelligence_views.platform_health, name='intelligence-health'),
    path('api/intelligence/feedback/', intelligence_views.operator_feedback, name='intelligence-feedback'),
    path('api/intelligence/feedback/summary/', intelligence_views.feedback_summary, name='intelligence-feedback-summary'),
]
