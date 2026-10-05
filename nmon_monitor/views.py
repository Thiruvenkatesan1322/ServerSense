"""
Views for ServerSense AI Performance Monitoring.
"""
from django.shortcuts import render
from django.http import JsonResponse, HttpResponse
from django.db.models import Avg, Max, Min, Sum, Count, F
from django.db.models.functions import TruncHour
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from rest_framework import viewsets, status
from rest_framework.decorators import api_view, action
from rest_framework.response import Response
from datetime import datetime, timedelta
from decimal import Decimal
from django.utils import timezone
import json
import psycopg2
from psycopg2.extras import RealDictCursor
import llm_client
from prompts import (
    build_insight_messages, build_priority_messages, build_anomaly_messages,
    build_followup_messages, build_intent_classifier_messages,
    build_intent_parser_messages, build_main_response_messages,
)
import sys
import os
import re
import csv
import io
import uuid
import time
import pandas as pd
from django.core.cache import cache

CHATBOT_CACHE_VERSION = "v12-metric-interpretation"
TICKET_AGENT_MODE_TIMEOUT = 3600
TICKET_AGENT_METRICS = {"cpu", "memory", "disk", "network"}


def _ticket_agent_mode_key(session_id, user):
    user_id = user.pk if getattr(user, "is_authenticated", False) else "anonymous"
    return f"ticket_agent_mode:{user_id}:{session_id}"


def _ticket_agent_mode_active(session_id, user):
    if not session_id:
        return False
    return bool(cache.get(_ticket_agent_mode_key(session_id, user)))


def _set_ticket_agent_mode(session_id, user, active):
    key = _ticket_agent_mode_key(session_id, user)
    if active:
        cache.set(key, True, timeout=TICKET_AGENT_MODE_TIMEOUT)
    else:
        cache.delete(key)


def _parse_ticket_agent_message(question, session_id, user):
    normalized = (question or "").strip()
    lowered = normalized.lower()
    explicitly_invoked = lowered == "@agent" or lowered.startswith("@agent ")
    active = _ticket_agent_mode_active(session_id, user)
    if not explicitly_invoked and not active:
        return None
    if lowered == "@agent":
        return {"command": "activate", "request": ""}
    if lowered in {"@agent off", "@agent exit", "exit agent"}:
        return {"command": "deactivate", "request": ""}
    request_text = normalized[6:].strip() if explicitly_invoked else normalized
    return {"command": "run", "request": request_text}


def _handle_ticket_agent_message(request, command, session_id, conversation_context):
    from .services.ticket_agent_service import (
        format_ticket_agent_answer,
        start_ticket_agent,
        ticket_agent_controls,
    )

    if not request.user.is_authenticated:
        return Response({
            "answer": "Sign in before using `@agent` so investigations and decisions can be audited.",
            "agent_mode": False,
            "intent": "ticket_agent",
        }, status=status.HTTP_401_UNAUTHORIZED)
    if not session_id:
        return Response({
            "error": "session_id is required for @agent mode",
            "agent_mode": False,
        }, status=status.HTTP_400_BAD_REQUEST)
    if command["command"] == "activate":
        from .services.ticket_agent_service import AGENT_SERVER_NAME, AGENT_SSH_TARGET

        _set_ticket_agent_mode(session_id, request.user, True)
        return Response({
            "answer": (
                "**Agent mode active**\n"
                f"This agent can operate only on **{AGENT_SERVER_NAME}** "
                f"(`{AGENT_SSH_TARGET}`). What do you need to reduce: "
                "**CPU, memory, disk, or network**?"
            ),
            "agent_mode": True,
            "agent_server": AGENT_SERVER_NAME,
            "intent": "ticket_agent",
        })
    if command["command"] == "deactivate":
        _set_ticket_agent_mode(session_id, request.user, False)
        return Response({
            "answer": "Agent mode closed. Normal ServerSense chat is active.",
            "agent_mode": False,
            "intent": "ticket_agent",
        })

    ticket = command["request"]
    metric = intent_rules_service.extract_metric(ticket)
    if metric not in TICKET_AGENT_METRICS:
        _set_ticket_agent_mode(session_id, request.user, True)
        return Response({
            "answer": "Choose one remediation target: **CPU, memory, disk, or network**.",
            "agent_mode": True,
            "intent": "ticket_agent",
        })
    try:
        run = start_ticket_agent(
            ticket=ticket,
            user=request.user,
            session_id=session_id,
            conversation_context=conversation_context,
        )
    except ValueError as error:
        return Response({
            "answer": str(error),
            "agent_mode": True,
            "intent": "ticket_agent",
        }, status=status.HTTP_400_BAD_REQUEST)
    _set_ticket_agent_mode(session_id, request.user, True)
    return Response({
        "answer": format_ticket_agent_answer(run.state),
        "intent": "ticket_agent",
        "metric": metric,
        "agent_mode": True,
        "agent_run_id": run.run_id,
        "agent_status": run.status,
        **ticket_agent_controls(run),
        "proposed_action": run.proposed_action,
    })


def _is_cacheable_chatbot_response(response_data):
    return bool(
        response_data.get('answer')
        and not response_data.get('error')
        and response_data.get('intent') not in {
            'ticket_agent', 'unsupported', 'temporarily_unavailable'
        }
    )

# Service imports (extracted from views.py)
from .services.health_service import _calculate_health_score
from .services.trend_service import calculate_trend_forecast, format_trend_forecast
from .services.llm_service import (
    is_request_cancelled, extract_top_findings, detect_severity,
    get_ai_insight, get_priority_assessment, get_follow_up_suggestion,
    get_anomaly_explanation, get_follow_up_suggestions,
)
from .services import statistical_anomaly_service
from .services import correlation_service
from .services import forecast_service
from .services import nl_query_service
from .services import operational_intelligence_service
from .services import intent_rules_service
from .services.knowledge_graph_service import (
    KnowledgeGraphQuestionService,
    KnowledgeGraphUnavailableError,
)

# Chat persistence + audit logging
from .chat_persistence import (
    save_user_message as persist_user_msg,
    save_assistant_message as persist_assistant_msg,
    list_sessions as persist_list_sessions,
    get_session_messages as persist_get_messages,
    delete_session as persist_delete_session,
)
from .auth_pkg.audit import log_action
from .managed_models import AuditLog as _AuditLog, TicketAgentRun

# Add parent directory to path for vector_db imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from vector_db_service import NmonVectorDB
    from langchain_service import NmonLangChainService
    VECTOR_DB_AVAILABLE = True
    LANGCHAIN_AVAILABLE = True
except ImportError as e:
    VECTOR_DB_AVAILABLE = False
    LANGCHAIN_AVAILABLE = False
    print(f"Warning: Advanced AI not available: {e}")

try:
    from conversation_memory import (
        get_conversation_history, add_to_history, clear_history,
        get_last_context, resolve_follow_up, build_conversation_context,
        get_session_summary
    )
    from tool_router import select_tool, get_tool_intent, should_use_tool_routing
    MEMORY_AVAILABLE = True
    TOOL_ROUTER_AVAILABLE = True
    print("Conversation memory and tool router loaded successfully")
except ImportError as e:
    MEMORY_AVAILABLE = False
    TOOL_ROUTER_AVAILABLE = False
    print(f"Warning: Memory/Tool Router not available: {e}")

from .models import (
    NmonCpu, NmonMemory, NmonDisk, NmonNetwork,
    NmonCpuAnalytics, NmonMemoryAnalytics, NmonDiskAnalytics, NmonNetworkAnalytics,
    NmonDailySummary, NmonCapacityInsights
)
from .serializers import (
    NmonCpuSerializer, NmonMemorySerializer, NmonDiskSerializer, NmonNetworkSerializer,
    NmonCpuAnalyticsSerializer, NmonMemoryAnalyticsSerializer,
    NmonDiskAnalyticsSerializer, NmonNetworkAnalyticsSerializer,
    NmonDailySummarySerializer, NmonCapacityInsightsSerializer
)


def _format_metric_scope_header(
    metric: str,
    hostname: str,
    *,
    date_str: str = None,
    date_range_str: str = None,
    time_range_str: str = None,
    absolute_start_datetime=None,
    absolute_end_datetime=None,
) -> str:
    """Format one authoritative date/time scope for every metric summary."""
    header = f"{metric} Performance - {hostname}"
    if absolute_start_datetime and absolute_end_datetime:
        scope = time_range_str or (
            f"{absolute_start_datetime.strftime('%B %d, %Y %I:%M %p')} to "
            f"{absolute_end_datetime.strftime('%B %d, %Y %I:%M %p')}"
        )
        return f"{header} ({scope})"
    if date_range_str:
        header += f" from {date_range_str}"
    elif date_str:
        header += f" on {date_str}"
    if time_range_str:
        header += f" ({time_range_str})"
    return header


# ==================== HTML Views ====================

from .auth_pkg.decorators import (
    admin_required,
    login_required as auth_login_required,
)


def home_view(request):
    """Home page view (public)."""
    return render(request, 'home_product.html')


def architecture_view(request):
    """Full technical architecture diagram page (public)."""
    return render(request, 'architecture_full.html')


def how_it_works_view(request):
    """Public 'how it works' walkthrough page."""
    return render(request, 'how_it_works.html')


@admin_required
def agent_learning_view(request):
    """Admin workspace for weekly agent performance and policy governance."""
    return render(request, 'agent_learning.html')


def dashboard_view(request):
    """Fleet dashboard (coming-soon placeholder)."""
    return render(request, 'dashboard.html')


@auth_login_required
def cpu_view(request):
    """CPU metrics view."""
    return render(request, 'cpu_metrics.html')


@auth_login_required
def memory_view(request):
    """Memory metrics view."""
    return render(request, 'memory_metrics.html')


@auth_login_required
def disk_view(request):
    """Disk metrics view."""
    return render(request, 'disk_metrics.html')


@auth_login_required
def network_view(request):
    """Network metrics view."""
    return render(request, 'network_metrics.html')


@auth_login_required
def analytics_view(request):
    """Analytics view."""
    return render(request, 'analytics.html')


@auth_login_required
def chatbot_view(request):
    """Chatbot view."""
    return render(request, 'chatbot.html')


@auth_login_required
def capacity_view(request):
    """Capacity planning dashboard."""
    return render(request, 'capacity.html')


@auth_login_required
def comparison_view(request):
    """Metric comparison slider page."""
    return render(request, 'comparison.html')


# ==================== API ViewSets ====================

class NmonCpuViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for CPU metrics."""
    queryset = NmonCpu.objects.all()
    serializer_class = NmonCpuSerializer
    
    def get_queryset(self):
        queryset = NmonCpu.objects.all()
        
        # Filter by hostname
        hostname = self.request.query_params.get('hostname', None)
        if hostname:
            queryset = queryset.filter(hostname=hostname)
        
        # Filter by date range
        start_date = self.request.query_params.get('start_date', None)
        end_date = self.request.query_params.get('end_date', None)
        
        if start_date:
            queryset = queryset.filter(time__gte=start_date)
        if end_date:
            queryset = queryset.filter(time__lte=end_date)
        
        return queryset[:1000]  # Limit to 1000 records


class NmonMemoryViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for Memory metrics."""
    queryset = NmonMemory.objects.all()
    serializer_class = NmonMemorySerializer
    
    def get_queryset(self):
        queryset = NmonMemory.objects.all()
        
        hostname = self.request.query_params.get('hostname', None)
        if hostname:
            queryset = queryset.filter(hostname=hostname)
        
        start_date = self.request.query_params.get('start_date', None)
        end_date = self.request.query_params.get('end_date', None)
        
        if start_date:
            queryset = queryset.filter(time__gte=start_date)
        if end_date:
            queryset = queryset.filter(time__lte=end_date)
        
        return queryset[:1000]


class NmonDiskViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for Disk metrics."""
    queryset = NmonDisk.objects.all()
    serializer_class = NmonDiskSerializer
    
    def get_queryset(self):
        queryset = NmonDisk.objects.all()
        
        hostname = self.request.query_params.get('hostname', None)
        disk_name = self.request.query_params.get('disk_name', None)
        
        if hostname:
            queryset = queryset.filter(hostname=hostname)
        if disk_name:
            queryset = queryset.filter(disk_name=disk_name)
        
        start_date = self.request.query_params.get('start_date', None)
        end_date = self.request.query_params.get('end_date', None)
        
        if start_date:
            queryset = queryset.filter(time__gte=start_date)
        if end_date:
            queryset = queryset.filter(time__lte=end_date)
        
        return queryset[:1000]


class NmonNetworkViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for Network metrics."""
    queryset = NmonNetwork.objects.all()
    serializer_class = NmonNetworkSerializer
    
    def get_queryset(self):
        queryset = NmonNetwork.objects.all()
        
        hostname = self.request.query_params.get('hostname', None)
        interface = self.request.query_params.get('interface', None)
        
        if hostname:
            queryset = queryset.filter(hostname=hostname)
        if interface:
            queryset = queryset.filter(interface=interface)
        
        start_date = self.request.query_params.get('start_date', None)
        end_date = self.request.query_params.get('end_date', None)
        
        if start_date:
            queryset = queryset.filter(time__gte=start_date)
        if end_date:
            queryset = queryset.filter(time__lte=end_date)
        
        return queryset[:1000]


class NmonCpuAnalyticsViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for CPU analytics."""
    queryset = NmonCpuAnalytics.objects.all()
    serializer_class = NmonCpuAnalyticsSerializer


class NmonMemoryAnalyticsViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for Memory analytics."""
    queryset = NmonMemoryAnalytics.objects.all()
    serializer_class = NmonMemoryAnalyticsSerializer


class NmonDiskAnalyticsViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for Disk analytics."""
    queryset = NmonDiskAnalytics.objects.all()
    serializer_class = NmonDiskAnalyticsSerializer


class NmonNetworkAnalyticsViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for Network analytics."""
    queryset = NmonNetworkAnalytics.objects.all()
    serializer_class = NmonNetworkAnalyticsSerializer


class NmonDailySummaryViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for Daily summary."""
    queryset = NmonDailySummary.objects.all()
    serializer_class = NmonDailySummarySerializer


class NmonCapacityInsightsViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for Capacity insights."""
    queryset = NmonCapacityInsights.objects.all()
    serializer_class = NmonCapacityInsightsSerializer


# ==================== Custom API Endpoints ====================

@api_view(['GET'])
def dashboard_data(request):
    """Get comprehensive dashboard data."""
    try:
        # Get latest daily summary
        daily_summary = NmonDailySummary.objects.first()
        
        # Get CPU analytics
        cpu_analytics = NmonCpuAnalytics.objects.aggregate(
            avg_cpu=Avg(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct')),
            peak_cpu=Max(100 - F('avg_idle_pct')),
            saturation_events=Sum('cpu_saturation_events')
        )
        
        # Get Memory analytics
        memory_analytics = NmonMemoryAnalytics.objects.aggregate(
            avg_memory=Avg('avg_mem_used_pct'),
            peak_memory=Max('max_mem_used_pct'),
            pressure_events=Sum('memory_pressure_events')
        )
        
        # Get Disk analytics
        disk_analytics = NmonDiskAnalytics.objects.values('disk_name').annotate(
            avg_busy=Avg('avg_busy_pct'),
            total_read=Sum('total_read_mb'),
            total_write=Sum('total_write_mb')
        ).order_by('-avg_busy')[:5]
        
        # Get Network analytics
        network_analytics = NmonNetworkAnalytics.objects.values('interface').annotate(
            total_rx=Sum('total_rx_mb'),
            total_tx=Sum('total_tx_mb')
        ).order_by('-total_rx')
        
        # Get Capacity insights
        capacity_insights = NmonCapacityInsights.objects.all()
        
        data = {
            'daily_summary': NmonDailySummarySerializer(daily_summary).data if daily_summary else None,
            'cpu_analytics': cpu_analytics,
            'memory_analytics': memory_analytics,
            'disk_analytics': list(disk_analytics),
            'network_analytics': list(network_analytics),
            'capacity_insights': NmonCapacityInsightsSerializer(capacity_insights, many=True).data,
            'timestamp': datetime.now().isoformat()
        }
        
        return Response(data)
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def cpu_summary(request):
    """Get CPU performance summary."""
    try:
        analytics = NmonCpuAnalytics.objects.aggregate(
            avg_user=Avg('avg_user_pct'),
            avg_sys=Avg('avg_sys_pct'),
            avg_wait=Avg('avg_wait_pct'),
            avg_idle=Avg('avg_idle_pct'),
            total_saturation=Sum('cpu_saturation_events'),
            total_high_wait=Sum('high_wait_events')
        )
        
        # Get hourly CPU data for chart
        hourly_data = NmonCpuAnalytics.objects.order_by('-time')[:24]
        
        return Response({
            'summary': analytics,
            'hourly_data': NmonCpuAnalyticsSerializer(hourly_data, many=True).data
        })
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def memory_summary(request):
    """Get Memory performance summary."""
    try:
        analytics = NmonMemoryAnalytics.objects.aggregate(
            avg_used=Avg('avg_mem_used_pct'),
            peak_used=Max('max_mem_used_pct'),
            avg_free_mb=Avg('avg_mem_free_mb'),
            avg_swap=Avg('avg_swap_used_pct'),
            total_pressure=Sum('memory_pressure_events'),
            total_swap_activity=Sum('swap_activity_events')
        )
        
        # Get hourly memory data for chart
        hourly_data = NmonMemoryAnalytics.objects.order_by('-time')[:24]
        
        return Response({
            'summary': analytics,
            'hourly_data': NmonMemoryAnalyticsSerializer(hourly_data, many=True).data
        })
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def disk_summary(request):
    """Get Disk performance summary."""
    try:
        # Get per-disk statistics
        disk_stats = NmonDiskAnalytics.objects.values('disk_name').annotate(
            avg_busy=Avg('avg_busy_pct'),
            peak_busy=Max('max_busy_pct'),
            total_read_mb=Sum('total_read_mb'),
            total_write_mb=Sum('total_write_mb'),
            high_util_events=Sum('high_utilization_events')
        ).exclude(disk_name__in=['fd0', 'sr0']).order_by('-avg_busy')
        
        return Response({
            'disk_stats': list(disk_stats)
        })
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def network_summary(request):
    """Get Network performance summary."""
    try:
        # Get per-interface statistics
        network_stats = NmonNetworkAnalytics.objects.values('interface').annotate(
            total_rx_mb=Sum('total_rx_mb'),
            total_tx_mb=Sum('total_tx_mb'),
            avg_rx_kbs=Avg('avg_rx_kbs'),
            avg_tx_kbs=Avg('avg_tx_kbs'),
            spike_events=Sum('traffic_spike_events')
        ).order_by('-total_rx_mb')
        
        return Response({
            'network_stats': list(network_stats)
        })
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def performance_trends(request):
    """Get performance trends over time."""
    try:
        days = int(request.query_params.get('days', 7))
        
        # Get daily summaries for the specified period
        summaries = NmonDailySummary.objects.order_by('-date')[:days]
        
        return Response({
            'trends': NmonDailySummarySerializer(summaries, many=True).data
        })
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ==================== Vector DB Enhanced Endpoints ====================

@api_view(['GET'])
def detect_anomalies(request):
    """Detect anomalies across all servers using Vector DB."""
    if not VECTOR_DB_AVAILABLE:
        return Response({
            'error': 'Vector DB not available. Install chromadb and run populate_vector_db.py'
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    
    try:
        vector_db = NmonVectorDB()
        
        # Simplified anomaly detection without external AnomalyDetector class
        servers = list(NmonCpuAnalytics.objects.values_list('hostname', flat=True).distinct())
        results = []
        
        for server in servers:
            # Get latest metrics for the server
            latest_cpu = NmonCpuAnalytics.objects.filter(hostname=server).order_by('-time').first()
            latest_mem = NmonMemoryAnalytics.objects.filter(hostname=server).order_by('-time').first()
            
            if latest_cpu and latest_mem:
                current_metrics = {
                    'cpu': float(latest_cpu.avg_user_pct + latest_cpu.avg_sys_pct),
                    'memory': float(latest_mem.avg_mem_used_pct),
                    'disk_busy': 0,
                    'network_rx': 0,
                    'network_tx': 0
                }
                
                # Detect anomaly using vector DB
                is_anomaly, similarity, pattern = vector_db.detect_anomaly(server, current_metrics)
                
                results.append({
                    'server': server,
                    'is_anomaly': is_anomaly,
                    'similarity_score': similarity,
                    'current_metrics': current_metrics
                })
        
        return Response({
            'anomalies': results,
            'timestamp': datetime.now().isoformat()
        })
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def find_similar_patterns(request):
    """Find similar historical performance patterns."""
    if not VECTOR_DB_AVAILABLE:
        return Response({
            'error': 'Vector DB not available'
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    
    try:
        data = request.data
        metrics = data.get('metrics', {})
        hostname = data.get('hostname')
        n_results = data.get('n_results', 5)
        
        vector_db = NmonVectorDB()
        similar_patterns = vector_db.find_similar_patterns(
            current_metrics=metrics,
            hostname=hostname,
            n_results=n_results
        )
        
        return Response({
            'similar_patterns': similar_patterns,
            'timestamp': datetime.now().isoformat()
        })
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def semantic_search_performance(request):
    """Semantic search for performance data using natural language."""
    if not VECTOR_DB_AVAILABLE:
        return Response({
            'error': 'Vector DB not available'
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    
    try:
        data = request.data
        query = data.get('query', '')
        collection = data.get('collection', 'performance_patterns')
        n_results = data.get('n_results', 5)
        
        vector_db = NmonVectorDB()
        results = vector_db.semantic_search(
            query=query,
            collection_name=collection,
            n_results=n_results
        )
        
        return Response({
            'results': results,
            'query': query,
            'timestamp': datetime.now().isoformat()
        })
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def get_vector_db_stats(request):
    """Get Vector DB statistics."""
    if not VECTOR_DB_AVAILABLE:
        return Response({
            'error': 'Vector DB not available'
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    
    try:
        vector_db = NmonVectorDB()
        stats = vector_db.get_collection_stats()
        
        return Response({
            'stats': stats,
            'available': True
        })
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def download_csv_export(request, file_id):
    """Download CSV or PDF export file."""
    try:
        # Build file path - check for both CSV and PDF
        export_dir = os.path.join(os.path.dirname(__file__), '..', 'temp_exports')
        
        # Try CSV first
        csv_filename = f"{file_id}.csv"
        csv_filepath = os.path.normpath(os.path.join(export_dir, csv_filename))
        
        # Try PDF if CSV doesn't exist
        pdf_pattern = f"report_*_{file_id}.pdf"
        pdf_files = []
        if os.path.exists(export_dir):
            import glob
            pdf_files = glob.glob(os.path.join(export_dir, pdf_pattern))
        
        filepath = None
        content_type = None
        file_extension = None
        
        if os.path.exists(csv_filepath):
            filepath = csv_filepath
            content_type = 'text/csv'
            file_extension = 'csv'
        elif pdf_files:
            filepath = pdf_files[0]
            content_type = 'application/pdf'
            file_extension = 'pdf'
        else:
            return HttpResponse("File not found or has expired.", status=404)
        
        # Check file age (delete if older than 1 hour)
        file_age = datetime.now().timestamp() - os.path.getmtime(filepath)
        if file_age > 3600:  # 1 hour in seconds
            try:
                os.remove(filepath)
            except:
                pass
            return HttpResponse("File has expired.", status=404)
        
        # Read file content first, then close the file handle
        with open(filepath, 'rb') as export_file:
            file_content = export_file.read()
        
        # Create response with the file content
        response = HttpResponse(file_content, content_type=content_type)
        
        if file_extension == 'csv':
            response['Content-Disposition'] = f'attachment; filename="nmon_export_{file_id[:8]}.csv"'
        else:
            # Extract server name from filename if possible
            filename = os.path.basename(filepath)
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        # Try to delete file after reading (don't fail if it doesn't work)
        try:
            os.remove(filepath)
            print(f"[EXPORT DOWNLOAD] File deleted successfully: {filepath}")
        except Exception as del_error:
            print(f"[EXPORT DOWNLOAD] Could not delete file (will be cleaned up later): {del_error}")
        
        return response
    
    except Exception as e:
        print(f"[EXPORT DOWNLOAD] Error: {e}")
        return HttpResponse(f"Error downloading file: {str(e)}", status=500)


@api_view(['GET'])
def get_health_score(request):
    """Calculate overall health score (0-100) for a server."""
    try:
        server = request.GET.get('hostname', '').strip()
        
        if not server:
            return JsonResponse({'error': 'hostname parameter required'}, status=400)
        
        result = _calculate_health_score(server)
        if result is None:
            return JsonResponse({'error': f'No data found for server {server}'}, status=404)
        
        return JsonResponse(result)
    
    except Exception as e:
        print(f"[HEALTH SCORE] Error: {e}")
        import traceback
        traceback.print_exc()
        return JsonResponse({'error': str(e)}, status=500)


@api_view(['POST'])
def get_chart_data(request):
    """Get time-series chart data for visualization."""
    try:
        server = request.data.get('server', '').strip()
        metric = request.data.get('metric', 'cpu').lower()
        date_from = request.data.get('date_from')
        date_to = request.data.get('date_to')
        
        if not all([server, date_from, date_to]):
            return JsonResponse({'error': 'server, date_from, date_to required'}, status=400)
        
        from datetime import datetime
        date_from_obj = datetime.fromisoformat(date_from.replace('Z', '+00:00'))
        date_to_obj = datetime.fromisoformat(date_to.replace('Z', '+00:00'))
        
        conn = psycopg2.connect(
            dbname="nmon_db",
            user="MnsUser",
            password="NMON2026",
            host="localhost",
            port="5432"
        )
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        
        # Query map for different metrics
        query_map = {
            'cpu': "SELECT time, (100 - avg_idle_pct) as value FROM nmon_cpu_analytics WHERE hostname = %s AND time >= %s AND time <= %s ORDER BY time",
            'memory': "SELECT time, avg_mem_used_pct as value FROM nmon_memory_analytics WHERE hostname = %s AND time >= %s AND time <= %s ORDER BY time",
            'disk': "SELECT time, avg_busy_pct as value FROM nmon_disk_analytics WHERE hostname = %s AND time >= %s AND time <= %s ORDER BY time",
            'network': "SELECT time, (avg_rx_kbs + avg_tx_kbs) as value FROM nmon_network_analytics WHERE hostname = %s AND time >= %s AND time <= %s ORDER BY time"
        }
        
        query = query_map.get(metric, query_map['cpu'])
        print(f"[TimescaleDB] Executing chart query: {metric.upper()} for {server} from {date_from_obj} to {date_to_obj}")
        cursor.execute(query, (server, date_from_obj, date_to_obj))
        rows = cursor.fetchall()
        print(f"[TimescaleDB] Fetched {len(rows)} records for chart")
        
        cursor.close()
        conn.close()
        
        if rows:
            return JsonResponse({
                'labels': [row['time'].strftime('%Y-%m-%d %H:%M') for row in rows],
                'values': [float(row['value']) for row in rows],
                'metric': metric.upper(),
                'server': server,
                'unit': '%' if metric != 'network' else 'KB/s'
            })
        else:
            return JsonResponse({'error': 'No data found for this range'}, status=404)
            
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


@api_view(['GET'])
def chatbot_metadata(request):
    """
    API endpoint to get available servers and date ranges for chatbot.
    Frontend can call this to display available data.
    """
    try:
        metadata = get_available_data()
        
        return Response({
            'servers': metadata['servers'],
            'server_count': metadata['server_count'],
            'start_date': metadata['start_date'].strftime('%Y-%m-%d') if metadata['start_date'] else None,
            'end_date': metadata['end_date'].strftime('%Y-%m-%d') if metadata['end_date'] else None,
            'date_range_display': f"{metadata['start_date'].strftime('%B %d, %Y')} to {metadata['end_date'].strftime('%B %d, %Y')}" if metadata['start_date'] and metadata['end_date'] else 'No data',
            'total_records': metadata['total_records'],
            'status': metadata['status']
        })
    except Exception as e:
        return Response({
            'error': str(e),
            'status': 'error'
        }, status=500)


def get_available_data():
    """
    Dynamically query database to discover available servers and date ranges.
    Returns metadata about what data is available in the system.
    """
    from django.core.cache import cache
    
    # Try to get from cache first (1 hour TTL)
    cached_data = cache.get('chatbot_available_data')
    if cached_data:
        return cached_data
    
    try:
        # Get distinct server names from CPU analytics (fastest table)
        servers = list(NmonCpuAnalytics.objects.values_list('hostname', flat=True).distinct().order_by('hostname'))
        
        # Get date range
        date_range = NmonCpuAnalytics.objects.aggregate(
            min_date=Min('time'),
            max_date=Max('time')
        )
        
        # Get data counts for validation
        total_records = NmonCpuAnalytics.objects.count()
        
        available_data = {
            'servers': servers,
            'server_count': len(servers),
            'start_date': date_range['min_date'],
            'end_date': date_range['max_date'],
            'total_records': total_records,
            'status': 'available' if servers and date_range['min_date'] else 'no_data'
        }
        
        # Cache for 1 hour
        cache.set('chatbot_available_data', available_data, timeout=3600)
        
        return available_data
        
    except Exception as e:
        print(f"[METADATA ERROR] Failed to query available data: {e}")
        # Fallback to hardcoded values
        return {
            'servers': [f'prod-server-{i:02d}' for i in range(1, 11)],
            'server_count': 10,
            'start_date': datetime(2026, 5, 1),
            'end_date': datetime(2026, 5, 31),
            'total_records': 0,
            'status': 'fallback'
        }


@csrf_exempt
@api_view(['POST'])
def chatbot_cancel(request):
    """Cancel an ongoing chatbot request."""
    try:
        data = json.loads(request.body)
        request_id = data.get('request_id', '').strip()
        
        if not request_id:
            return Response({'error': 'request_id is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        # Mark request as cancelled in cache (10 minute TTL)
        cache.set(f'cancel_req_{request_id}', True, 600)
        print(f"[CANCEL] Request {request_id} marked as cancelled")
        
        return Response({'status': 'cancelled', 'request_id': request_id})
    
    except Exception as e:
        print(f"[CANCEL ERROR] {str(e)}")
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@csrf_exempt
@api_view(['POST'])
def chatbot_agent_decision(request):
    """Record an operator decision and execute an approved lab action once."""
    from .managed_models import TicketAgentRun
    from .services.ticket_agent_service import (
        decide_ticket_agent,
        execute_approved_ticket_agent,
        format_ticket_agent_outcome,
        ticket_agent_controls,
    )

    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=status.HTTP_401_UNAUTHORIZED)
    try:
        data = request.data
        run_id = (data.get('run_id') or '').strip()
        decision = (data.get('decision') or '').strip().lower()
        comment = (data.get('comment') or '').strip()
        if not run_id:
            return Response({'error': 'run_id is required'}, status=status.HTTP_400_BAD_REQUEST)
        run = decide_ticket_agent(
            run_id, request.user, decision, comment
        )
        if decision == 'approve':
            run = execute_approved_ticket_agent(run)
        run_state = run.state or {}
        execution = run_state.get('execution') or {}
        execution_performed = bool(execution.get('executed'))
        report_available = run.status == TicketAgentRun.STATUS_RESOLVED
        return Response({
            'answer': format_ticket_agent_outcome(run_state),
            'agent_run_id': run.run_id,
            'agent_status': run.status,
            'attempt': int(run_state.get('attempt') or 1),
            **ticket_agent_controls(run),
            'execution_performed': execution_performed,
            'execution': execution,
            'validation': run_state.get('validation') or {},
            'proposed_action': run.proposed_action,
            'escalation': run_state.get('escalation') or {},
            'report_available': report_available,
            'report_url': (
                f'/api/incidents/{run.run_id}/report/' if report_available else None
            ),
            'report_pdf_url': (
                f'/api/incidents/{run.run_id}/report/pdf/' if report_available else None
            ),
        })
    except TicketAgentRun.DoesNotExist:
        return Response({'error': 'Agent run not found'}, status=status.HTTP_404_NOT_FOUND)
    except ValueError as error:
        return Response({'error': str(error)}, status=status.HTTP_400_BAD_REQUEST)


@csrf_exempt
def chatbot_agent_decision_stream(request):
    """Record a decision and stream live LangGraph execution progress via SSE."""
    from django.http import JsonResponse, StreamingHttpResponse
    from .managed_models import TicketAgentRun
    from .services.ticket_agent_service import (
        decide_ticket_agent,
        format_ticket_agent_outcome,
        stream_execute_approved_ticket_agent,
    )

    if request.method != 'POST':
        return JsonResponse({'error': 'POST method required'}, status=405)
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentication required'}, status=401)
    try:
        body = json.loads(request.body.decode('utf-8') if isinstance(request.body, bytes) else request.body)
    except (ValueError, TypeError):
        body = {}
    run_id = (body.get('run_id') or '').strip()
    decision = (body.get('decision') or '').strip().lower()
    comment = (body.get('comment') or '').strip()
    user = request.user

    def sse(payload):
        return f"data: {json.dumps(payload)}\n\n"

    def event_stream():
        try:
            if not run_id:
                yield sse({'phase': 'error', 'error': 'run_id is required'})
                return
            run = decide_ticket_agent(run_id, user, decision, comment)
            if decision != 'approve':
                yield sse({
                    'phase': 'final',
                    'status': run.status,
                    'approval_required': False,
                    'answer': format_ticket_agent_outcome(run.state or {}),
                    'report_available': False,
                    'report_url': None,
                    'report_pdf_url': None,
                })
                return
            yield sse({'phase': 'approve', 'status': 'done'})
            for event in stream_execute_approved_ticket_agent(run):
                yield sse(event)
        except TicketAgentRun.DoesNotExist:
            yield sse({'phase': 'error', 'error': 'Agent run not found'})
        except ValueError as error:
            yield sse({'phase': 'error', 'error': str(error)})
        except Exception as error:  # pragma: no cover - surfaced to the operator
            yield sse({'phase': 'error', 'error': str(error)})

    response = StreamingHttpResponse(event_stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'
    return response


def incidents_view(request):
    """Incident resolution console for the governed remediation agent."""
    return render(request, 'incidents.html')


@auth_login_required
@ensure_csrf_cookie
def cpu_tickets_view(request):
    return render(request, 'cpu_tickets.html')


@auth_login_required
@api_view(['GET', 'POST'])
def cpu_tickets(request):
    from .managed_models import DemoCpuTicket
    from .services.cpu_ticket_queue_service import create_cpu_ticket, poller_status, ticket_payload

    if request.method == 'POST':
        data = request.data
        if not isinstance(data, dict):
            return Response({'error': 'A ticket object is required'}, status=400)
        if data.get('hostname', 'serversense_lab') != 'serversense_lab' or data.get('metric', 'cpu') != 'cpu':
            return Response({'error': 'Demo tickets are restricted to CPU on serversense_lab'}, status=400)
        try:
            ticket, created = create_cpu_ticket(
                request.user, data.get('summary'), data.get('description', ''),
                data.get('priority', 2), data.get('ticket_id'),
            )
        except ValueError as error:
            return Response({'error': str(error)}, status=400)
        response = Response({'ticket': ticket_payload(ticket), 'created': created}, status=201 if created else 200)
    else:
        tickets = DemoCpuTicket.objects.filter(user=request.user).select_related('agent_run')
        response = Response({
            'tickets': [ticket_payload(ticket) for ticket in tickets[:100]],
            'total': tickets.count(),
            'poller': poller_status(),
        })
    response['Cache-Control'] = 'private, no-store'
    return response


@auth_login_required
@api_view(['GET'])
def cpu_ticket_detail(request, ticket_id):
    from .managed_models import DemoCpuTicket
    from .services.cpu_ticket_queue_service import poller_status, ticket_payload

    try:
        ticket = DemoCpuTicket.objects.select_related('agent_run').get(ticket_id=ticket_id, user=request.user)
    except DemoCpuTicket.DoesNotExist:
        return Response({'error': 'Ticket not found'}, status=404)
    response = Response({'ticket': ticket_payload(ticket, detail=True), 'poller': poller_status()})
    response['Cache-Control'] = 'private, no-store'
    return response


@csrf_exempt
def incident_start_stream(request):
    """Classify an incident and stream authentic investigation progress."""
    from django.http import JsonResponse, StreamingHttpResponse
    from .services import intent_rules_service
    from .services.skill_registry_service import get_skill_registry
    from .services.ticket_agent_service import stream_start_ticket_agent

    if request.method != 'POST':
        return JsonResponse({'error': 'POST method required'}, status=405)
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentication required'}, status=401)
    try:
        body = json.loads(
            request.body.decode('utf-8')
            if isinstance(request.body, bytes) else request.body
        )
    except (TypeError, ValueError):
        body = {}
    incident_number = (body.get('incident_number') or '').strip()
    summary = (body.get('summary') or '').strip()
    user = request.user

    def sse(payload):
        return f"data: {json.dumps(payload)}\n\n"

    def event_stream():
        if not summary:
            yield sse({'phase': 'error', 'error': 'Incident summary is required'})
            return
        yield sse({'phase': 'classify', 'status': 'running'})
        metric = intent_rules_service.extract_metric(summary)
        if metric not in TICKET_AGENT_METRICS:
            yield sse({
                'phase': 'final',
                'classified': False,
                'incident_number': incident_number,
                'message': (
                    'Could not classify this incident to a governed domain '
                    '(CPU, memory, disk, or network). Add a clearer symptom to the summary.'
                ),
            })
            return
        matches = get_skill_registry().route(metric=metric, text=summary)
        skill = matches[0].skill.skill_id if matches else None
        yield sse({
            'phase': 'classify',
            'status': 'done',
            'metric': metric,
            'skill': skill,
            'hostname': 'serversense_lab',
        })
        ticket = f"{incident_number + ': ' if incident_number else ''}{summary}"
        try:
            for event in stream_start_ticket_agent(
                ticket=ticket,
                user=user,
                conversation_context=f"Incident {incident_number}".strip(),
            ):
                if event.get('phase') == 'final':
                    event = {
                        **event,
                        'classified': True,
                        'incident_number': incident_number,
                        'metric': metric,
                        'skill': skill,
                    }
                yield sse(event)
        except ValueError as error:
            yield sse({'phase': 'error', 'error': str(error)})
        except Exception as error:  # pragma: no cover - surfaced to the operator
            yield sse({'phase': 'error', 'error': str(error)})

    response = StreamingHttpResponse(event_stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'
    return response


@csrf_exempt
@api_view(['POST'])
def incident_start(request):
    """Classify a pasted incident and start the governed remediation agent."""
    from .managed_models import TicketAgentRun
    from .services import intent_rules_service
    from .services.ticket_agent_service import (
        format_ticket_agent_answer,
        start_ticket_agent,
        ticket_agent_controls,
    )
    from .services.skill_registry_service import get_skill_registry

    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=status.HTTP_401_UNAUTHORIZED)
    data = request.data
    incident_number = (data.get('incident_number') or '').strip()
    summary = (data.get('summary') or '').strip()
    if not summary:
        return Response({'error': 'Incident summary is required'}, status=status.HTTP_400_BAD_REQUEST)

    metric = intent_rules_service.extract_metric(summary)
    if metric not in TICKET_AGENT_METRICS:
        return Response({
            'classified': False,
            'incident_number': incident_number,
            'message': (
                'Could not classify this incident to a governed domain '
                '(CPU, memory, disk, or network). Add a clearer symptom to the summary.'
            ),
        })

    matches = get_skill_registry().route(metric=metric, text=summary)
    skill = matches[0].skill.skill_id if matches else None
    ticket = f"{incident_number + ': ' if incident_number else ''}{summary}"
    try:
        run = start_ticket_agent(
            ticket=ticket,
            user=request.user,
            conversation_context=f"Incident {incident_number}".strip(),
        )
    except ValueError as error:
        return Response({'error': str(error)}, status=status.HTTP_400_BAD_REQUEST)

    proposed = run.proposed_action or {}
    return Response({
        'classified': True,
        'incident_number': incident_number,
        'metric': metric,
        'skill': skill,
        'agent_run_id': run.run_id,
        'agent_status': run.status,
        **ticket_agent_controls(run),
        'answer': format_ticket_agent_answer(
            run.state, include_recurring_warning=False
        ),
        'proposed_action': proposed,
        'risk_assessment': proposed.get('risk_assessment') or {},
        'running_applications': proposed.get('running_applications') or {},
    })


@api_view(['GET', 'POST'])
def incident_handoff(request, run_id):
    """Read or record manual-review comments without approving any agent action."""
    from .services.ticket_agent_service import (
        record_ticket_agent_handoff,
        ticket_agent_controls,
    )

    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=status.HTTP_401_UNAUTHORIZED)
    try:
        if request.method == 'POST':
            run = record_ticket_agent_handoff(
                run_id, request.user, request.data.get('comments')
            )
        else:
            run = TicketAgentRun.objects.get(run_id=run_id, user=request.user)
    except TicketAgentRun.DoesNotExist:
        return Response({'error': 'Agent run not found'}, status=status.HTTP_404_NOT_FOUND)
    except ValueError as error:
        return Response({'error': str(error)}, status=status.HTTP_409_CONFLICT)
    response = Response({
        'agent_run_id': run.run_id,
        'agent_status': run.status,
        'proposed_action': run.proposed_action,
        **ticket_agent_controls(run),
    })
    response['Cache-Control'] = 'private, no-store'
    return response


@api_view(['GET'])
def incident_report(request, run_id):
    """Return a resolved incident's evidence report to its owning user."""
    from .services.incident_report_service import build_incident_report

    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=status.HTTP_401_UNAUTHORIZED)
    try:
        run = TicketAgentRun.objects.get(run_id=run_id, user=request.user)
    except TicketAgentRun.DoesNotExist:
        return Response({'error': 'Resolved incident report not found'}, status=status.HTTP_404_NOT_FOUND)
    if run.status != TicketAgentRun.STATUS_RESOLVED:
        return Response(
            {'error': 'The incident report is available only after verified resolution'},
            status=status.HTTP_409_CONFLICT,
        )
    response = Response(build_incident_report(run))
    response['Cache-Control'] = 'private, no-store'
    return response


@api_view(['GET'])
def incident_report_pdf(request, run_id):
    """Download a resolved incident's evidence report as a PDF."""
    from .services.incident_report_service import (
        build_incident_report,
        render_incident_report_pdf,
    )

    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=status.HTTP_401_UNAUTHORIZED)
    try:
        run = TicketAgentRun.objects.get(run_id=run_id, user=request.user)
    except TicketAgentRun.DoesNotExist:
        return Response({'error': 'Resolved incident report not found'}, status=status.HTTP_404_NOT_FOUND)
    if run.status != TicketAgentRun.STATUS_RESOLVED:
        return Response(
            {'error': 'The incident report is available only after verified resolution'},
            status=status.HTTP_409_CONFLICT,
        )
    safe_run_id = re.sub(r'[^A-Za-z0-9_-]+', '-', run.run_id)[:64]
    response = HttpResponse(
        render_incident_report_pdf(build_incident_report(run)),
        content_type='application/pdf',
    )
    response['Content-Disposition'] = (
        f'attachment; filename="serversense-incident-{safe_run_id}.pdf"'
    )
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def _agent_policy_admin(user):
    if not getattr(user, 'is_authenticated', False):
        return False
    profile = getattr(user, 'profile', None)
    return bool(
        user.is_superuser
        or user.is_staff
        or (profile and profile.is_admin and profile.approved)
    )


def _policy_proposal_payload(proposal):
    return {
        'proposal_id': str(proposal.proposal_id),
        'status': proposal.status,
        'window_start': proposal.window_start.isoformat(),
        'window_end': proposal.window_end.isoformat(),
        'minimum_comparable_runs': proposal.minimum_comparable_runs,
        'sample_size': proposal.sample_size,
        'confidence_pct': proposal.confidence_pct,
        'base_policy_version': proposal.base_policy_version,
        'proposed_policy_version': proposal.proposed_policy_version,
        'proposed_changes': proposal.proposed_changes,
        'shadow_evaluation': proposal.shadow_evaluation,
        'created_by': (
            proposal.created_by.get_username() if proposal.created_by else None
        ),
        'created_at': proposal.created_at.isoformat(),
        'reviewed_at': proposal.reviewed_at.isoformat() if proposal.reviewed_at else None,
        'review_comment': proposal.review_comment,
    }


def _agent_learning_demo_state():
    from .management.commands.seed_agent_learning_demo import (
        DEMO_DATASET,
        DEMO_RUN_PREFIX,
        DEMO_USERNAME,
    )
    from .managed_models import (
        AgentPolicyProposal,
        AgentPolicyVersion,
        OperatorFeedback,
        TicketAgentRun,
    )

    proposals = AgentPolicyProposal.objects.filter(
        created_by__username=DEMO_USERNAME,
    )
    pending = proposals.filter(
        status=AgentPolicyProposal.STATUS_PENDING,
    ).first()
    active = AgentPolicyVersion.objects.filter(
        is_active=True,
        proposal__created_by__username=DEMO_USERNAME,
    ).first()
    latest = proposals.first()
    return {
        'dataset': DEMO_DATASET,
        'synthetic': True,
        'run_count': TicketAgentRun.objects.filter(
            run_id__startswith=DEMO_RUN_PREFIX,
        ).count(),
        'feedback_count': OperatorFeedback.objects.filter(
            context__dataset=DEMO_DATASET,
        ).count(),
        'pending_proposal_id': str(pending.proposal_id) if pending else None,
        'pending_policy_version': (
            pending.proposed_policy_version if pending else None
        ),
        'active_policy_version': active.version if active else None,
        'latest_proposal_status': latest.status if latest else None,
        'latest_policy_version': (
            latest.proposed_policy_version if latest else None
        ),
        'audited_policy_versions': AgentPolicyVersion.objects.filter(
            proposal__created_by__username=DEMO_USERNAME,
        ).count(),
    }


@csrf_exempt
@api_view(['GET', 'POST'])
def agent_learning_weekly(request):
    """Inspect or generate a governed seven-day policy-learning proposal."""
    from .managed_models import (
        AgentPerformanceSnapshot,
        AgentPolicyProposal,
        AgentPolicyVersion,
        AuditLog,
    )
    from .auth_pkg.audit import log_action
    from .services import agent_learning_service

    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=status.HTTP_401_UNAUTHORIZED)
    if not _agent_policy_admin(request.user):
        return Response({'error': 'Admin role required'}, status=status.HTTP_403_FORBIDDEN)

    if request.method == 'GET':
        from .services import agent_policy_service

        proposals = AgentPolicyProposal.objects.all()[:20]
        snapshots = AgentPerformanceSnapshot.objects.all()[:50]
        active = AgentPolicyVersion.objects.filter(is_active=True).first()
        versions = AgentPolicyVersion.objects.select_related(
            'activated_by', 'proposal'
        ).all()[:20]
        effective = agent_policy_service.active_policy_configuration()
        return Response({
            'window_days': agent_learning_service.DEFAULT_WINDOW_DAYS,
            'minimum_comparable_runs': agent_learning_service.DEFAULT_MINIMUM_COMPARABLE_RUNS,
            'active_policy_version': active.version if active else None,
            'active_policy_is_learned': bool(active and active.proposal_id),
            'effective_policy_version': effective['version'],
            'demo': _agent_learning_demo_state(),
            'policy_versions': [{
                'version': item.version,
                'is_active': item.is_active,
                'activated_at': (
                    item.activated_at.isoformat() if item.activated_at else None
                ),
                'deactivated_at': (
                    item.deactivated_at.isoformat() if item.deactivated_at else None
                ),
                'activated_by': (
                    item.activated_by.get_username() if item.activated_by else None
                ),
                'proposal_id': (
                    str(item.proposal.proposal_id) if item.proposal else None
                ),
            } for item in versions],
            'proposals': [_policy_proposal_payload(item) for item in proposals],
            'performance_snapshots': [{
                'window_start': item.window_start.isoformat(),
                'window_end': item.window_end.isoformat(),
                'metric': item.metric,
                'action_id': item.action_id,
                'attempt': item.attempt,
                'sample_size': item.sample_size,
                'average_reward': item.average_reward,
                'resolved_count': item.resolved_count,
                'escalated_count': item.escalated_count,
                'service_regression_count': item.service_regression_count,
                'average_attempts': item.average_attempts,
                'average_duration_seconds': item.average_duration_seconds,
                'metadata': item.metadata,
            } for item in snapshots],
        })

    minimum_runs = request.data.get(
        'minimum_comparable_runs',
        agent_learning_service.DEFAULT_MINIMUM_COMPARABLE_RUNS,
    )
    try:
        minimum_runs = int(minimum_runs)
    except (TypeError, ValueError):
        return Response(
            {'error': 'minimum_comparable_runs must be an integer'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if minimum_runs < agent_learning_service.DEFAULT_MINIMUM_COMPARABLE_RUNS:
        return Response(
            {'error': 'minimum_comparable_runs cannot be lower than 20'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    result = agent_learning_service.generate_weekly_policy_proposal(
        created_by=request.user,
        minimum_comparable_runs=minimum_runs,
    )
    proposal = result.get('proposal')
    created = bool(proposal) and result.get('proposal_created', True)
    if created:
        log_action(
            request,
            AuditLog.ACTION_POLICY_PROPOSAL_CREATE,
            target=proposal.proposed_policy_version,
            details={
                'proposal_id': str(proposal.proposal_id),
                'sample_size': proposal.sample_size,
                'changes': proposal.proposed_changes,
            },
        )
    return Response({
        'created': created,
        'reused_pending': bool(result.get('reused_pending')),
        'reason': result.get('reason'),
        'summary': result['summary'],
        'shadow_evaluation': result['shadow_evaluation'],
        'proposal': _policy_proposal_payload(proposal) if proposal else None,
    }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


@csrf_exempt
@api_view(['POST'])
def agent_learning_demo(request):
    """Prepare or reset isolated synthetic evidence for an RL governance demo."""
    from django.core.management import call_command
    from django.core.management.base import CommandError
    from .auth_pkg.audit import log_action
    from .management.commands.seed_agent_learning_demo import DEMO_DATASET
    from .managed_models import AgentPolicyProposal, AgentPolicyVersion, AuditLog

    if not request.user.is_authenticated:
        return Response(
            {'error': 'Authentication required'},
            status=status.HTTP_401_UNAUTHORIZED,
        )
    if not _agent_policy_admin(request.user):
        return Response(
            {'error': 'Admin role required'},
            status=status.HTTP_403_FORBIDDEN,
        )
    action = str(request.data.get('action') or '').strip().lower()
    if action not in {'prepare', 'reset'}:
        return Response(
            {'error': 'action must be prepare or reset'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if request.data.get('confirm_synthetic') is not True:
        return Response(
            {'error': 'Explicit synthetic-demo confirmation is required'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if action == 'prepare':
        pending = AgentPolicyProposal.objects.filter(
            status=AgentPolicyProposal.STATUS_PENDING,
        ).first()
        if pending:
            return Response({
                'error': 'A policy proposal is already pending review',
                'pending_proposal_id': str(pending.proposal_id),
            }, status=status.HTTP_409_CONFLICT)
        active_version = AgentPolicyVersion.objects.filter(
            is_active=True,
            proposal__isnull=False,
        ).first()
        if active_version:
            return Response({
                'error': (
                    'Roll back to the deterministic baseline before preparing '
                    'a demo proposal'
                ),
                'active_policy_version': active_version.version,
            }, status=status.HTTP_409_CONFLICT)

    output = io.StringIO()
    try:
        if action == 'prepare':
            call_command(
                'seed_agent_learning_demo',
                runs_per_scenario=20,
                run_learning=True,
                stdout=output,
                verbosity=0,
            )
        else:
            call_command(
                'seed_agent_learning_demo',
                cleanup=True,
                stdout=output,
                verbosity=0,
            )
    except CommandError as error:
        return Response(
            {'error': str(error), 'demo': _agent_learning_demo_state()},
            status=status.HTTP_409_CONFLICT,
        )

    try:
        command_result = json.loads(output.getvalue())
    except (TypeError, ValueError, json.JSONDecodeError):
        command_result = {}
    proposal = None
    if action == 'prepare' and command_result.get('proposal_id'):
        proposal = AgentPolicyProposal.objects.filter(
            proposal_id=command_result['proposal_id'],
        ).first()
    if action == 'prepare' and proposal is None:
        return Response({
            'error': 'Synthetic evidence was prepared but no proposal was generated',
            'reason': command_result.get('reason'),
            'demo': _agent_learning_demo_state(),
        }, status=status.HTTP_409_CONFLICT)

    if proposal is not None:
        log_action(
            request,
            AuditLog.ACTION_POLICY_PROPOSAL_CREATE,
            target=proposal.proposed_policy_version,
            details={
                'proposal_id': str(proposal.proposal_id),
                'dataset': DEMO_DATASET,
                'synthetic': True,
                'sample_size': proposal.sample_size,
                'changes': proposal.proposed_changes,
            },
        )
    return Response({
        'status': 'prepared' if action == 'prepare' else 'reset',
        'synthetic': True,
        'command_result': command_result,
        'proposal': _policy_proposal_payload(proposal) if proposal else None,
        'demo': _agent_learning_demo_state(),
    }, status=(
        status.HTTP_201_CREATED if action == 'prepare' else status.HTTP_200_OK
    ))


@csrf_exempt
@api_view(['POST'])
def agent_policy_proposal_decision(request, proposal_id):
    """Approve or reject a pending policy proposal as an SRE administrator."""
    from .managed_models import AgentPolicyProposal, AuditLog
    from .auth_pkg.audit import log_action
    from .services import agent_learning_service

    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=status.HTTP_401_UNAUTHORIZED)
    if not _agent_policy_admin(request.user):
        return Response({'error': 'Admin role required'}, status=status.HTTP_403_FORBIDDEN)
    decision = str(request.data.get('decision') or '').strip().lower()
    comment = str(request.data.get('comment') or '').strip()
    try:
        if decision == 'approve':
            version = agent_learning_service.approve_policy_proposal(
                proposal_id, request.user, comment
            )
            action = AuditLog.ACTION_POLICY_PROPOSAL_APPROVE
            payload = {'status': 'approved', 'active_policy_version': version.version}
        elif decision == 'reject':
            proposal = agent_learning_service.reject_policy_proposal(
                proposal_id, request.user, comment
            )
            action = AuditLog.ACTION_POLICY_PROPOSAL_REJECT
            payload = {'status': proposal.status, 'proposal_id': str(proposal.proposal_id)}
        else:
            return Response(
                {'error': 'decision must be approve or reject'},
                status=status.HTTP_400_BAD_REQUEST,
            )
    except AgentPolicyProposal.DoesNotExist:
        return Response({'error': 'Policy proposal not found'}, status=status.HTTP_404_NOT_FOUND)
    except ValueError as error:
        return Response({'error': str(error)}, status=status.HTTP_409_CONFLICT)
    log_action(
        request, action, target=str(proposal_id),
        details={'decision': decision, 'comment': comment[:500]},
    )
    return Response(payload)


@csrf_exempt
@api_view(['POST'])
def agent_policy_rollback(request, version):
    """Reactivate a prior validated policy version."""
    from .managed_models import AgentPolicyVersion, AuditLog
    from .auth_pkg.audit import log_action
    from .services import agent_learning_service

    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=status.HTTP_401_UNAUTHORIZED)
    if not _agent_policy_admin(request.user):
        return Response({'error': 'Admin role required'}, status=status.HTTP_403_FORBIDDEN)
    try:
        active = agent_learning_service.rollback_policy_version(version, request.user)
    except AgentPolicyVersion.DoesNotExist:
        return Response({'error': 'Policy version not found'}, status=status.HTTP_404_NOT_FOUND)
    except ValueError as error:
        return Response({'error': str(error)}, status=status.HTTP_409_CONFLICT)
    log_action(
        request,
        AuditLog.ACTION_POLICY_ROLLBACK,
        target=active.version,
        details={'active_policy_version': active.version},
    )
    return Response({'status': 'rolled_back', 'active_policy_version': active.version})


@csrf_exempt
@api_view(['POST'])
def chatbot_nl_query(request):
    """
    Guarded natural-language -> SQL endpoint.

    Translates a plain-English data question into a validated, parameterized,
    read-only SELECT (whitelisted tables/columns only) and returns the rows.
    The LLM never emits raw SQL — see nl_query_service for the security model.
    """
    try:
        data = json.loads(request.body)
        question = (data.get('question') or '').strip()
        if not question:
            return Response({'error': 'question is required'},
                            status=status.HTTP_400_BAD_REQUEST)
        if len(question) > 500:
            return Response({'error': 'question too long'},
                            status=status.HTTP_400_BAD_REQUEST)

        available_data = get_available_data()
        hostnames = available_data.get('servers', [])

        result = nl_query_service.answer_nl_query(question, hostnames=hostnames)
        return Response({
            'answer': nl_query_service.format_nl_result(result),
            'rows': result['rows'],
            'spec': result['spec'],
            'sql': result['sql'],
        })
    except nl_query_service.NLQueryError as nq:
        return Response({'error': str(nq)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        print(f"[NL QUERY ERROR] {str(e)}")
        return Response({'error': 'Could not process query.'},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@csrf_exempt
@api_view(['POST'])
def chatbot_ask(request):
    """Chatbot API endpoint - uses Ollama Gemma LLM for multi-server analysis."""
    from django.core.cache import cache
    import hashlib
    
    try:
        data = json.loads(request.body)
        question = data.get('question', '').strip()
        request_id = data.get('request_id', None)
        session_id = data.get('session_id', None)
        
        if not question:
            return Response({'error': 'Question is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        # -- NeMo Guardrails: check input safety before any processing --
        try:
            from guardrails import check_input
            is_safe, blocked_msg = check_input(question)
            if not is_safe:
                print(f"[GUARDRAILS] Blocked: '{question[:60]}' -> '{blocked_msg[:80]}'")
                return Response({
                    'answer': blocked_msg,
                    'blocked_by_guardrails': True,
                    'question': question,
                })
        except ImportError:
            pass  # guardrails module not available, skip
        except Exception as e:
            print(f"[GUARDRAILS] Error (allowing through): {e}")
        
        # -- Conversation Memory: resolve follow-up questions --
        memory_resolved = False
        memory_original = None
        memory_context_str = ""
        
        if MEMORY_AVAILABLE and session_id:
            # Store the user's question in history
            add_to_history(session_id, "user", question)
            
            # Try to resolve follow-up references using conversation context
            resolved_question, was_modified, ctx_meta = resolve_follow_up(question, session_id)
            if was_modified:
                memory_original = question
                question = resolved_question
                memory_resolved = True
                print(f"[MEMORY] Resolved follow-up: '{memory_original}' -> '{question}'")
            
            # Build conversation context string for LLM prompts
            memory_context_str = build_conversation_context(session_id)
            if memory_context_str:
                print(f"[MEMORY] Context available: {len(memory_context_str)} chars from session {session_id[:20]}...")

        # -- Persist user question to PostgreSQL chat history (logged-in users) --
        _saved_user_msg = None
        _user_already_persisted = bool(data.get('_user_msg_already_persisted'))
        if session_id and request.user.is_authenticated and not _user_already_persisted:
            try:
                _saved_user_msg = persist_user_msg(
                    session_id=session_id,
                    user=request.user,
                    content=memory_original or question,
                    metadata={'resolved_question': question if memory_resolved else None},
                )
            except Exception as _e:
                print(f"[chat_persistence] save_user_message failed: {_e}")

        # -- Audit log the chatbot query --
        try:
            log_action(request, _AuditLog.ACTION_CHATBOT_QUERY,
                       target=session_id or '', details={'question': (memory_original or question)[:500]})
        except Exception as _e:
            print(f"[audit] chatbot query log failed: {_e}")
        
        # Check if request was cancelled before we even started
        if is_request_cancelled(request_id):
            print(f"[CANCELLED] Request {request_id} was cancelled before processing")
            return Response({'answer': 'Request cancelled by user.', 'cancelled': True})

        agent_command = _parse_ticket_agent_message(
            memory_original or question, session_id, request.user
        )
        if agent_command:
            return _handle_ticket_agent_message(
                request, agent_command, session_id, memory_context_str
            )
        
        # Create cache key from normalized question
        question_lower = question.lower().strip()
        cache_key = (
            f"chatbot_response_{CHATBOT_CACHE_VERSION}_"
            f"{hashlib.md5(question_lower.encode()).hexdigest()}"
        )
        
        # Try to get cached response (5 minute TTL for fresh data)
        cached_response = cache.get(cache_key)
        if cached_response:
            print(f"[CACHE HIT] Returning cached response for: {question[:50]}...")
            # Still persist assistant message + return message_id for bookmarks
            if session_id and request.user.is_authenticated:
                try:
                    cached_copy = dict(cached_response)
                    saved_msg = persist_assistant_msg(
                        session_id=session_id,
                        user=request.user,
                        content=cached_copy.get('answer', '') or '',
                        metadata={
                            'intent': cached_copy.get('intent'),
                            'server': cached_copy.get('server'),
                            'metric': cached_copy.get('metric'),
                            'has_chart': bool(cached_copy.get('graph_data')),
                            'cache_hit': True,
                        },
                    )
                    if saved_msg is not None:
                        cached_copy['message_id'] = saved_msg.id
                    return Response(cached_copy)
                except Exception as _e:
                    print(f"[chat_persistence] cache-hit persist failed: {_e}")
            return Response(cached_response)
        
        print(f"[CACHE MISS] Processing new question: {question[:50]}...")
        
        # Get available data metadata
        available_data = get_available_data()
        server_names = available_data['servers']  # Dynamic server list from DB
        server_names_lower = {s.lower() for s in server_names}  # For fast lookups
        server_names_display = ', '.join(server_names)  # For prompts
        
        # Handle conversational/polite phrases (allowed exceptions)
        if question_lower in ['hi', 'hello', 'hey', 'greetings', 'good morning', 'good afternoon', 'good evening']:
            return Response({
                'answer': 'Hello! I\'m your ServerSense AI assistant. Ask me about your servers - CPU, memory, disk, network, or general health status. For example: "How is prod-server-02 doing?" or "Show me disk usage for server 1".'
            })
        
        if question_lower in ['thank you', 'thanks', 'thankyou', 'thank', 'thx', 'ty','thank you']:
            return Response({
                'answer': 'You\'re welcome! Feel free to ask me anything about your server performance.'
            })
        
        if question_lower in ['bye', 'goodbye', 'exit', 'quit', 'see you']:
            return Response({
                'answer': 'Goodbye! Come back anytime you need server performance insights.'
            })
        
        if question_lower in ['help', 'what can you do', 'how to use', 'commands',
                               'what are the features', 'what do you do', 'features',
                               'what are your features', 'what can you help with',
                               'what are your capabilities', 'capabilities',
                               'what can i ask', 'what can i do', 'how does this work',
                               'what is this', 'guide', 'usage', 'how it works']:
            # Show dynamic available data
            servers_list = ', '.join(available_data['servers'])
            date_start = available_data['start_date'].strftime('%B %d, %Y') if available_data['start_date'] else 'Unknown'
            date_end = available_data['end_date'].strftime('%B %d, %Y') if available_data['end_date'] else 'Unknown'
            
            return Response({
                'answer': f'''**ServerSense AI  -  Complete Guide**

I understand **natural language** and automatically detect what you need. Here are all the things I can do:

---

**Available Data:**
Servers: **{servers_list}**
Date Range: **{date_start}** to **{date_end}** | Records: **{available_data['total_records']:,}**

---

**1. Metric Queries**  -  Get specific performance numbers
- "What is the CPU usage of Server 1?"
- "Show me memory usage for Server 3 on Jan 5"
- "Disk performance of Server 2 from Jan 4 to Jan 7"
- "Network traffic for Server 1 from 10am to 2pm"

**2. Health Score**  -  Overall server health (0-100)
- "How is Server 1 doing?"
- "What is the health score of Server 3?"
- "Server 2 health status"

**3. Comparison**  -  Compare servers or rank them
- "Compare all servers"
- "Which server has the highest CPU?"
- "Rank servers by memory usage"
- "Best and worst performing servers"

**4. Trend Analysis**  -  Performance over time with charts
- "Show CPU trend for Server 1"
- "Memory trend of Server 2 from Jan 3 to Jan 8"
- "Network trend for Server 5"

**5. Alerts & Issues**  -  Find problems and warnings
- "Are there any problems with Server 2?"
- "Show me all alerts"
- "Any critical issues?"
- "List problems for Server 1"

**6. Root Cause Analysis**  -  Understand why issues happen
- "Why is Server 3 slow?"
- "What caused the CPU spike on Server 1?"
- "Explain the memory pressure on Server 4"

**7. Recommendations**  -  Get optimization advice
- "Give me recommendations for Server 2"
- "How can I improve Server 1 performance?"
- "Suggest optimizations for Server 3"

**8. Troubleshooting**  -  Step-by-step resolution guides
- "How to fix high CPU on Server 1?"
- "Troubleshoot memory issues on Server 4"
- "Steps to resolve disk bottleneck"

**9. CSV Export**  -  Download data as spreadsheet
- "Export CPU data for Server 1"
- "Download memory data from Jan 5 to Jan 10"
- "Give me disk data as CSV"

**10. PDF Report**  -  Generate executive summary reports
- "Generate report for Server 1"
- "PDF report for Server 3"
- "Create performance report for all servers"

**11. Time Comparison**  -  Compare two time periods
- "Compare Jan 5 vs Jan 6 for Server 1"
- "Week over week comparison"

---

**Tips:**
- I auto-correct typos (e.g., "memoyr" -> "memory")
- Use "Server 1" or "Server1" or "prod-server-01"  -  all work
- Add dates like "on Jan 5" or "from Jan 3 to Jan 7"
- Add times like "from 10am to 2pm" or "at 3pm"

Just type your question and I'll figure out the rest!'''
            })
        
        # STEP 1A: Autocorrect using pyspellchecker (English dictionary + domain terms)
        # pyspellchecker has 100k+ English words built-in  -  we only add domain-specific terms.
        original_question = question
        from spellchecker import SpellChecker
        
        _spell = SpellChecker()
        # Only add domain-specific terms NOT in a standard English dictionary
        _spell.word_frequency.load_words([
            'cpu', 'gpu', 'iops', 'ssd', 'hdd', 'nic', 'nmon',
            'csv', 'pdf', 'tx', 'kbs', 'mbs', 'pct', 'vm', 'vms',
            'sampleserver', 'serversense', 'prod', 'prod-server',
            'mem', 'io', 'rx', 'avg', 'pct', 'cfg', 'mgmt', 'rto', 'rpo',
            'qualys', 'control-m', 'itm', 'scom',
        ])
        # Boost frequency of key domain words so they beat generic English matches
        # (e.g. "sever"->"server" not "sever", "disck"->"disk" not "dick")
        _boost_words = [
            'server', 'disk', 'network', 'memory', 'mem', 'cpu', 'status',
            'health', 'export', 'report', 'trend', 'alert', 'performance',
            'troubleshoot', 'compare', 'download', 'generate', 'analysis',
        ]
        for _w in _boost_words:
            _spell.word_frequency.load_words([_w] * 1000)
        # Add dynamic server names so they're never "corrected"
        _spell.word_frequency.load_words([s.lower() for s in server_names])
        
        # Preprocessing: Remove repeated characters (3+ in a row): "showwww" -> "show"
        question = re.sub(r'(.)\1{2,}', r'\1', question)
        
        # --- Pass 1: Fix word+digit combos (e.g. "sever3" -> "server 3") ---
        def _fix_word_digit(m):
            text_part = m.group(1).lower()
            digit_part = m.group(2)
            # If known word, just split; otherwise try correction
            if _spell.known([text_part]):
                return f"{text_part} {digit_part}"
            correction = _spell.correction(text_part)
            if correction and correction != text_part:
                print(f"[AUTOCORRECT] '{m.group(0)}' -> '{correction} {digit_part}'")
                return f"{correction} {digit_part}"
            return m.group(0)
        
        question = re.sub(r'\b([a-zA-Z]{3,})(\d+)\b', _fix_word_digit, question)
        
        # Normalise "server1" -> "server 1" (if not already split above)
        question = re.sub(r'\bserver(\d+)\b', r'server \1', question, flags=re.IGNORECASE)
        
        # --- Pass 2: Spellcheck every word ---
        words = question.split()
        corrected_words = []
        for word in words:
            # Preserve trailing punctuation
            stripped = word.rstrip('.,!?;:')
            suffix = word[len(stripped):] if len(stripped) < len(word) else ''
            word_lower = stripped.lower()
            
            # Skip: too short, digits, server name patterns, time patterns, already known
            if (len(word_lower) <= 2 or word_lower.isdigit() or
                    re.match(r'^sampleserver\d*$', word_lower) or
                    re.match(r'^\d+[ap]m$', word_lower) or
                    re.match(r'^\d{1,2}:\d{2}([ap]m)?$', word_lower) or
                    _spell.known([word_lower])):
                corrected_words.append(word)
                continue
            
            correction = _spell.correction(word_lower)
            if correction and correction != word_lower:
                print(f"[AUTOCORRECT] '{stripped}' -> '{correction}'")
                corrected_words.append(correction + suffix)
            else:
                corrected_words.append(word)
        
        question = ' '.join(corrected_words)
        
        if question != original_question:
            print(f"[AUTOCORRECT] '{original_question}' -> '{question}'")
        
        # CRITICAL: Refresh question_lower after autocorrect so intent detection
        # uses the corrected text, not the original misspelled version.
        question_lower = question.lower().strip()
        
        # STEP 1B: One closed-world semantic classification for every
        # non-conversational request. Entity extraction remains deterministic.
        semantic_classification = intent_rules_service.classify_semantic_intent(question)
        if not semantic_classification['supported']:
            if semantic_classification['source'] == 'semantic_llm_unavailable':
                print(
                    "[SEMANTIC INTENT] LLM unavailable: "
                    f"{semantic_classification.get('error') or 'unknown provider error'}"
                )
                return Response({
                    'answer': intent_rules_service.semantic_service_unavailable_answer(),
                    'intent': 'temporarily_unavailable',
                    'classification_source': semantic_classification['source'],
                    'classification_confidence': semantic_classification['confidence'],
                }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            print(
                f"[SEMANTIC INTENT] Unsupported: source={semantic_classification['source']}, "
                f"confidence={semantic_classification['confidence']:.2f}"
            )
            return Response({
                'answer': intent_rules_service.unsupported_capability_answer(),
                'intent': intent_rules_service.UNSUPPORTED_INTENT,
                'classification_source': semantic_classification['source'],
                'classification_confidence': semantic_classification['confidence'],
            })

        explicit_operational_intent = semantic_classification['intent']
        server_target = intent_rules_service.extract_server(question, server_names)
        metric_target = intent_rules_service.extract_metric(question)
        print(
            f"[Semantic Intent] intent='{explicit_operational_intent}', "
            f"confidence={semantic_classification['confidence']:.2f}, "
            f"server='{server_target}', metric='{metric_target}'"
        )
        
        # Detect if multiple metrics are requested (use word boundaries to avoid false matches)
        metrics_requested = []
        if re.search(r'\bcpu\b|\bprocessor\b|\bprocessing\b|\bcore\b|\bcores\b|\bcompute\b|\bload\b|\bload average\b', question_lower):
            metrics_requested.append('cpu')
        if re.search(r'\bmemory\b|\bmem\b|\bram\b|\bheap\b|\bswap\b|\bmemfree\b|\bmemused\b', question_lower):
            metrics_requested.append('memory')
        if re.search(r'\bdisk\b|\bstorage\b|\bio\b|\bread write\b|\bvolume\b|\bhdd\b|\bssd\b|\biops\b', question_lower):
            metrics_requested.append('disk')
        if re.search(r'\bnetwork\b|\bnet\b|\bbandwidth\b|\btraffic\b|\bthroughput\b|\blatency\b|\bpacket\b|\bpackets\b|\brx\b|\btx\b|\binterface\b|\bethernet\b|\bnic\b', question_lower):
            metrics_requested.append('network')
        
        print(f"[Metrics Detected] {len(metrics_requested)} metrics: {metrics_requested}")
        
        # Normalize server names - more robust detection
        print(f"[PRE-NORMALIZE] Original server_target: '{server_target}'")
        
        # PRESERVE comparison/all/general values - don't normalize them
        if server_target.lower() not in ['all', 'comparison', 'general']:
            # 1) Full canonical name like "prod-server-04" (or with space/underscore)
                #     accepts: prod-server-04, prod-server-4, prod server 4, prod_server_04
            prod_match = re.search(r'prod[\s_-]*server[\s_-]*0*(\d{1,2})', question_lower)
            # 2) Generic "server 3" / "server3"
            server_match = re.search(r'server\s*0*(\d{1,2})', question_lower)
            # 3) Legacy "sampleserver3"
            sample_match = re.search(r'sampleserver\s*0*(\d{1,2})', question_lower)

            chosen_num = None
            if prod_match:
                chosen_num = int(prod_match.group(1))
                print(f"[PROD SERVER MATCH] -> prod-server-{chosen_num:02d}")
            elif sample_match:
                chosen_num = int(sample_match.group(1))
                print(f"[SAMPLE LEGACY MATCH] -> prod-server-{chosen_num:02d}")
            elif server_match:
                chosen_num = int(server_match.group(1))
                print(f"[GENERIC SERVER MATCH] -> prod-server-{chosen_num:02d}")
            else:
                ordinal_map = {'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5,
                               'sixth': 6, 'seventh': 7, 'eighth': 8, 'ninth': 9, 'tenth': 10}
                for word, num in ordinal_map.items():
                    if word in server_target.lower():
                        chosen_num = num
                        print(f"[ORDINAL MATCH] '{word}' -> prod-server-{chosen_num:02d}")
                        break

            if chosen_num is not None and 1 <= chosen_num <= 99:
                server_target = f'prod-server-{chosen_num:02d}'
        else:
            print(f"[PRESERVED] Keeping server_target as '{server_target}' for comparison/all query")
        
        print(f"[Normalized] server_target: '{server_target}'")
        
        # VALIDATION: Check if requested server exists in database
        if server_target not in ['all', 'comparison', 'general'] and server_target not in available_data['servers']:
            servers_list = ', '.join(available_data['servers'])
            return Response({
                'answer': f"Server '{server_target}' not found in database.\n\nAvailable servers: {servers_list}\n\nPlease ask about one of the available servers."
            })
        
        # STEP 2: Detect question intent type BEFORE gathering data
        question_intent = None

        # Month-name regex fragment for intent-level date detection (any month, not just Jan)
        _MONTH_RX_INTENT = (r'(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|'
                            r'jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)')

        # Check for various intent markers
        has_csv_export = any(word in question_lower for word in ['export', 'download', 'csv', 'excel', 'spreadsheet', 'give me data', 'export data'])
        has_pdf_report = any(phrase in question_lower for phrase in [
            'pdf report', 'generate report', 'executive summary', 'download report',
            'performance report', 'create report', 'pdf', 'report for', 'report of',
            'give me a report', 'give report', 'make report', 'make a report',
            'server report', 'full report', 'summary report', 'get report',
            'build report', 'export report', 'print report'
        ])
        has_metric_query = any(word in question_lower for word in ['what happened', 'show me', 'what is', 'how much'])
        has_recommendation = any(word in question_lower for word in ['recommend', 'recommendation', 'suggest', 'advice']) or explicit_operational_intent == 'recommendation'
        has_troubleshooting = any(word in question_lower for word in ['troubleshoot', 'how to fix', 'resolve', 'steps for', 'fix', 'how do i fix'])
        has_forecast = explicit_operational_intent == 'forecast'
        has_trend = any(word in question_lower for word in ['trend', 'over time', 'graph', 'chart'])
        has_comparison = any(word in question_lower for word in ['compare', 'comparison', 'highest', 'lowest', 'rank', 'which server', 'top', 'best', 'worst'])
        has_root_cause = any(word in question_lower for word in ['why', 'reason', 'explain', 'cause', 'what caused']) or explicit_operational_intent == 'root_cause'
        has_baseline = explicit_operational_intent == 'baseline'
        has_historical_search = explicit_operational_intent == 'historical_search'
        has_recurrence = explicit_operational_intent == 'recurrence'
        has_episodes = explicit_operational_intent == 'episodes'
        has_health = any(word in question_lower for word in ['health', 'healthy', 'status', 'overall status', 'how is', 'doing well', 'condition'])
        has_time_comparison = (
            any(phrase in question_lower for phrase in ['today vs yesterday', 'yesterday vs today', 'compare today', 'week-over-week', 'week over week', 'this week vs last week', 'last week vs this week', 'daily comparison', 'weekly comparison']) or
            bool(re.search(r'(?:compare|vs)\s+' + _MONTH_RX_INTENT + r'\s*\d{1,2}\s+(?:vs|and)\s+' + _MONTH_RX_INTENT + r'\s*\d{1,2}', question_lower)) or
            bool(re.search(_MONTH_RX_INTENT + r'\s*\d{1,2}\s+vs\s+' + _MONTH_RX_INTENT + r'\s*\d{1,2}', question_lower))
        )
        # Alerts: be specific - look for actual alert phrases or keywords
        # Make it flexible to handle typos by checking for key words individually
        has_show_or_list = any(word in question_lower for word in ['show', 'any', 'list', 'display', 'find'])
        has_problem_words = any(word in question_lower for word in ['problem', 'issue', 'error', 'probl', 'issues', 'problems'])
        
        has_alerts = explicit_operational_intent == 'alerts' or any(phrase in question_lower for phrase in ['show me problems', 'any alerts', 'any problems', 'show problems', 'show alerts', 'list alerts', 'list problems']) or \
                     (any(word in question_lower for word in ['alert', 'warning', 'critical']) and not has_root_cause) or \
                     (has_problem_words and has_show_or_list and not has_root_cause)
        
        # Special case: "give me recommendations/advice" should be pure recommendation, not metric query
        if any(phrase in question_lower for phrase in ['give me recommend', 'give me advice', 'give me suggest']):
            has_metric_query = False

        # NL->SQL data-query detection (guarded natural-language to SQL)
        # Explicit opt-in prefix always routes to the data-query engine.
        has_explicit_query = bool(re.match(r'^\s*(?:query|run query|sql query|data query|db query)\b', question_lower))
        # Natural aggregate-value question (e.g. "average swap on prod-server-06",
        # "total memory pressure events"). Kept LOW priority so ranking/trend/etc win.
        has_aggregate_value = (
            any(w in question_lower for w in ['average ', 'avg ', 'mean ', 'sum of', 'total of',
                                              'count of', 'how many', 'total number'])
            and len(metrics_requested) > 0
        )

        # The validated semantic result is authoritative. The legacy ladder remains
        # only as a defensive fallback for internal callers that do not classify first.
        if explicit_operational_intent:
            question_intent = explicit_operational_intent
            print(f"[SEMANTIC INTENT DETECTED] {question_intent}")
        # Priority 0: Explicit NL->SQL data query (unambiguous opt-in)
        elif has_explicit_query:
            question_intent = 'nl_query'
            print(f"[NL QUERY DETECTED] Explicit data-query request")
        # Priority 0.1: CSV Export
        elif has_csv_export:
            question_intent = 'csv_data'
            print(f"[CSV EXPORT DETECTED] Data export request")
        # Priority 0.4: PDF Report generation
        elif has_pdf_report and server_target:
            question_intent = 'pdf_report'
            print(f"[PDF REPORT DETECTED] Report generation request for {server_target}")
        # Priority 0.5: Health Score queries (but NOT if it's actually a time comparison)
        elif has_health and server_target and not has_time_comparison:
            question_intent = 'health'
            print(f"[HEALTH SCORE DETECTED] Server health query for {server_target}")
        # Priority 0.6: Time Comparison queries
        elif has_time_comparison:
            question_intent = 'time_comparison'
            print(f"[TIME COMPARISON DETECTED] Period-over-period analysis")
        # Priority 0.65: Capacity forecast / threshold ETA questions
        elif has_forecast:
            question_intent = 'forecast'
            print(f"[FORECAST DETECTED] Projection or threshold ETA question")
        # Priority 0.7: Explicit baseline / expected-range questions
        elif has_baseline:
            question_intent = 'baseline'
            print(f"[BASELINE DETECTED] Time-aware normal-range question")
        # Priority 0.75: Constrained historical multi-metric search
        elif has_historical_search:
            question_intent = 'historical_search'
            print(f"[HISTORICAL SEARCH DETECTED] Constrained temporal search question")
        # Priority 0.8: Explicit recurrence / historical-pattern questions
        elif has_recurrence:
            question_intent = 'recurrence'
            print(f"[RECURRENCE DETECTED] Historical temporal-pattern question")
        # Priority 0.9: Explicit grouped incident-episode questions
        elif has_episodes:
            question_intent = 'episodes'
            print(f"[EPISODES DETECTED] Grouped anomaly-episode question")
        # Priority 1: Comparison queries (highest priority to avoid misclassification as metric)
        elif has_comparison:
            question_intent = 'comparison'
            print(f"[COMPARISON DETECTED] Server comparison/ranking query")
        # Priority 2: Alerts/Issues queries
        elif has_alerts:
            question_intent = 'alerts'
            print(f"[ALERTS DETECTED] Alert/issue/problem query")
        # Priority 3: Root cause queries
        elif has_root_cause:
            question_intent = 'root_cause'
            print(f"[ROOT CAUSE DETECTED] Why/explain/cause query")
        # Priority 4: Pure recommendation/troubleshooting (without "what is", "show me")
        elif (has_recommendation or has_troubleshooting) and not has_metric_query:
            if has_recommendation:
                question_intent = 'recommendation'
                print(f"[RECOMMENDATION DETECTED] Pure recommendation query")
            else:
                question_intent = 'troubleshooting'
                print(f"[TROUBLESHOOTING DETECTED] Pure troubleshooting query")
        # Priority 5: Compound queries (data + recommendation/troubleshooting)
        elif (has_metric_query or len(metrics_requested) > 0) and (has_recommendation or has_troubleshooting):
            question_intent = 'compound'
            print(f"[Compound Query Detected] Metric data + {'recommendations' if has_recommendation else 'troubleshooting'}")
        # Priority 6: Trend/date range queries
        elif has_trend or re.search(r'jan\s*\d+\s+to\s+jan\s*\d+', question_lower) or re.search(r'from.*to', question_lower):
            question_intent = 'trend'
            print(f"[TREND DETECTED] Trend/time-series query")
        # Priority 7: Full analysis
        elif any(word in question_lower for word in ['tell me about', 'analyze', 'analysis', 'how is', 'status of', 'full analysis']):
            question_intent = 'full_analysis'
        # Priority 8: Natural aggregate-value data query (lowest priority before metric)
        elif has_aggregate_value:
            question_intent = 'nl_query'
            print(f"[NL QUERY DETECTED] Aggregate-value data query")
        # Default: Metric query
        else:
            question_intent = 'metric'
        
        print(f"[Intent Detected] {question_intent}")

        if question_intent == 'knowledge_graph':
            print("[KNOWLEDGE GRAPH] Running read-only Neo4j query")
            try:
                graph_result = KnowledgeGraphQuestionService().answer(question)
            except KnowledgeGraphUnavailableError as error:
                print(f"[KNOWLEDGE GRAPH] unavailable: {error}")
                return Response({
                    'answer': (
                        'The ServerSense knowledge graph is temporarily unavailable. '
                        'Metric and time-series capabilities are still available.'
                    ),
                    'intent': 'knowledge_graph',
                    'knowledge_graph_unavailable': True,
                }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

            graph_answer = graph_result['answer']
            response_data = {
                'answer': graph_answer,
                'timestamp': datetime.now().isoformat(),
                'intent': 'knowledge_graph',
                'evidence_citations': graph_result['evidence'],
                'knowledge_graph': {
                    'query_type': graph_result['query_type'],
                    'entities': graph_result['entities'],
                    'rows': graph_result['rows'],
                },
            }
            if question != original_question:
                response_data['autocorrected'] = True
                response_data['original_question'] = original_question
                response_data['corrected_question'] = question
            if MEMORY_AVAILABLE and session_id:
                add_to_history(
                    session_id, 'assistant', graph_answer[:500],
                    metadata={
                        'server': graph_result['entities'].get('server', 'general'),
                        'metric': graph_result['entities'].get('metric', 'general'),
                        'intent': 'knowledge_graph',
                    },
                )
            return Response(response_data)

        # ── NL→SQL data query short-circuit ──
        # Answers precise aggregate questions via the guarded NL→SQL engine and
        # returns immediately, bypassing the LLM narrative pipeline. Falls back to
        # the normal 'metric' flow if the query can't be built/validated.
        if question_intent == 'nl_query':
            nl_question = re.sub(
                r'^\s*(?:query|run query|sql query|data query|db query)\b[:\-\s]*',
                '', question, flags=re.IGNORECASE
            ).strip() or question
            nl_answer = None
            try:
                nl_result = nl_query_service.answer_nl_query(nl_question, hostnames=list(server_names))
                nl_answer = nl_query_service.format_nl_result(nl_result)
            except nl_query_service.NLQueryError as nqe:
                print(f"[NL QUERY] validation failed, falling back to metric: {nqe}")
            except Exception as nl_exc:
                print(f"[NL QUERY] error, falling back to metric: {nl_exc}")

            if nl_answer:
                response_data = {
                    'answer': nl_answer,
                    'timestamp': datetime.now().isoformat(),
                    'intent': 'nl_query',
                }
                if question != original_question:
                    response_data['autocorrected'] = True
                    response_data['original_question'] = original_question
                    response_data['corrected_question'] = question
                if MEMORY_AVAILABLE and session_id:
                    add_to_history(
                        session_id, 'assistant', nl_answer[:500],
                        metadata={
                            'server': server_target,
                            'metric': metrics_requested[0] if metrics_requested else 'general',
                            'intent': 'nl_query',
                        },
                    )
                follow_ups = get_follow_up_suggestion('nl_query', server_target)
                if follow_ups:
                    response_data['follow_up_suggestions'] = follow_ups
                return Response(response_data)

            # Could not build a safe query → degrade gracefully to normal metric flow
            question_intent = 'metric'
            print(f"[NL QUERY] fell back to 'metric' intent")

        # Intelligent metric selection based on question intent
        # For comprehensive analysis intents (WITHOUT user-specified metrics), fetch ALL metrics
        if question_intent in ['full_analysis', 'root_cause', 'comparizson', 'recommendation', 'troubleshooting']:
            # Only fetch all metrics if user didn't specify particular ones
            if len(metrics_requested) == 0:
                metrics_requested = ['cpu', 'memory', 'disk', 'network']
                print(f"[Comprehensive Mode] No specific metrics requested, fetching ALL metrics for {question_intent} analysis")
            else:
                print(f"[Specific Metrics in {question_intent}] User requested: {metrics_requested}")
        # For COMPOUND queries, respect user's specific metric request
        elif question_intent == 'compound':
            # If user specified metrics (e.g., "network and give recommendations"), use only those
            if len(metrics_requested) > 0:
                print(f"[Compound with Specific Metrics] Fetching only requested: {metrics_requested}")
            else:
                # If no specific metrics, fetch all for comprehensive compound response
                metrics_requested = ['cpu', 'memory', 'disk', 'network']
                print(f"[Compound All Metrics] No specific metric, fetching ALL for compound response")
        # For metric queries, only fetch what user asked (but ensure at least one metric)
        elif len(metrics_requested) == 0 and question_intent not in ['recommendation', 'troubleshooting', 'alerts']:
            # If no specific metric detected, default to CPU and Memory (EXCEPT for rec/troubleshooting/alerts)
            metrics_requested = ['cpu', 'memory']
            print(f"[Default] No specific metric requested, defaulting to CPU and Memory")
        else:
            if len(metrics_requested) > 0:
                print(f"[Specific Query] Fetching only requested metrics: {metrics_requested}")
            else:
                print(f"[{question_intent.upper()}] Skipping metric fetch - will use Vector DB or anomaly detection")
        
        # STEP 3: Parse date and time from question if present
        question_lower = question.lower()
        
        # Parse date range with multiple pattern support
        start_date_filter = None
        end_date_filter = None
        date_range_str = None
        individual_dates = []  # Store individual dates in the range for separate analysis
        start_hour = None
        end_hour = None
        time_range_str = None
        
        print(f"[DATE PARSE] question_lower: '{question_lower}'")

        # Month-name support (case-insensitive). Maps spoken/abbreviated month -> number.
        MONTH_MAP = {
            'jan': 1, 'january': 1, 'feb': 2, 'february': 2, 'mar': 3, 'march': 3,
            'apr': 4, 'april': 4, 'may': 5, 'jun': 6, 'june': 6, 'jul': 7, 'july': 7,
            'aug': 8, 'august': 8, 'sep': 9, 'sept': 9, 'september': 9,
            'oct': 10, 'october': 10, 'nov': 11, 'november': 11, 'dec': 12, 'december': 12,
        }
        # Regex fragment matching any month name/abbreviation
        MONTH_RX = (r'(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|'
                    r'jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)')
        # Default year derived from the data we actually have (falls back to current year)
        _default_year = (available_data['start_date'].year
                         if available_data.get('start_date') else timezone.now().year)

        def month_num(name):
            """Resolve a matched month token to its number (1-12)."""
            return MONTH_MAP.get(name.lower(), None)

        # Helper function to parse time strings to hour (0-23)
        def parse_time_to_hour(time_str):
            time_str = time_str.lower().strip()
            # Match patterns like "2pm", "14:00", "2:00 pm", "14"
            hour_match = re.match(r'(\d{1,2})(?::(\d{2}))?\s*([ap]m)?', time_str)
            if hour_match:
                hour = int(hour_match.group(1))
                am_pm = hour_match.group(3)
                
                if am_pm == 'pm' and hour != 12:
                    hour += 12
                elif am_pm == 'am' and hour == 12:
                    hour = 0
                
                return hour if 0 <= hour <= 23 else None
            return None
        
        # Try multiple date range patterns (month-aware)
        # Pattern 1: "may 4 to may 7", "january 3 to january 6", "may 5-to may 8"
        date_range_match = re.search(
            MONTH_RX + r'\s*(\d{1,2})(?:,?\s*\d{4})?\s*-?\s*to\s+' + MONTH_RX + r'\s*(\d{1,2})',
            question_lower
        )
        _range_two_months = bool(date_range_match)

        # Pattern 1b: "may 4 to 7" (without repeating month name)
        if not date_range_match:
            date_range_match = re.search(
                MONTH_RX + r'\s*(\d{1,2})\s*(?:-|to)\s*(\d{1,2})\b',
                question_lower
            )

        print(f"[DATE PARSE] date_range_match: {date_range_match}")
        if date_range_match:
            print(f"[DATE PARSE] Match groups: {date_range_match.groups()}")
            if _range_two_months:
                # groups: (month_a, day_a, month_b, day_b)
                start_month = month_num(date_range_match.group(1))
                start_day = int(date_range_match.group(2))
                end_month = month_num(date_range_match.group(3))
                end_day = int(date_range_match.group(4))
            else:
                # groups: (month, start_day, end_day) -> same month for both
                start_month = end_month = month_num(date_range_match.group(1))
                start_day = int(date_range_match.group(2))
                end_day = int(date_range_match.group(3))

            if (start_month and end_month and 1 <= start_day <= 31 and 1 <= end_day <= 31):
                start_date_filter = timezone.make_aware(datetime(_default_year, start_month, start_day))
                end_date_filter = timezone.make_aware(datetime(_default_year, end_month, end_day, 23, 59, 59))
                _sname = datetime(_default_year, start_month, 1).strftime('%B')
                _ename = datetime(_default_year, end_month, 1).strftime('%B')
                if start_month == end_month:
                    date_range_str = f"{_sname} {start_day} to {end_day}, {_default_year}"
                else:
                    date_range_str = f"{_sname} {start_day} to {_ename} {end_day}, {_default_year}"

                # Store individual dates for separate analysis
                _cursor = datetime(_default_year, start_month, start_day)
                _stop = datetime(_default_year, end_month, end_day)
                while _cursor <= _stop:
                    individual_dates.append(timezone.make_aware(_cursor))
                    _cursor += timedelta(days=1)

                print(f"[Date Range] {date_range_str}")
                print(f"[Individual Dates] {len(individual_dates)} dates: {[d.strftime('%b %d') for d in individual_dates]}")

        
        # Parse absolute datetime ranges (e.g., "may4 2pm to may5 6am")
        # Pattern 1: Cross-day datetime range "may4 2pm to may5 6am"
        absolute_datetime_match = re.search(
            MONTH_RX + r'\s*(\d{1,2})\s+([\d:]+\s*[ap]m?)\s+to\s+' + MONTH_RX + r'\s*(\d{1,2})\s+([\d:]+\s*[ap]m?)',
            question_lower
        )
        
        absolute_start_datetime = None
        absolute_end_datetime = None
        
        if absolute_datetime_match:
            start_month = month_num(absolute_datetime_match.group(1))
            start_day = int(absolute_datetime_match.group(2))
            start_time_str = absolute_datetime_match.group(3)
            end_month = month_num(absolute_datetime_match.group(4))
            end_day = int(absolute_datetime_match.group(5))
            end_time_str = absolute_datetime_match.group(6)
            
            start_hour = parse_time_to_hour(start_time_str)
            end_hour = parse_time_to_hour(end_time_str)
            
            if (start_hour is not None and end_hour is not None and start_month and end_month
                    and 1 <= start_day <= 31 and 1 <= end_day <= 31):
                absolute_start_datetime = timezone.make_aware(datetime(_default_year, start_month, start_day, start_hour, 0, 0))
                absolute_end_datetime = timezone.make_aware(datetime(_default_year, end_month, end_day, end_hour, 59, 59))
                _sname = datetime(_default_year, start_month, 1).strftime('%b')
                _ename = datetime(_default_year, end_month, 1).strftime('%b')
                time_range_str = f"{start_time_str} on {_sname} {start_day} to {end_time_str} on {_ename} {end_day}"
                print(f"[ABSOLUTE DATETIME] {absolute_start_datetime} to {absolute_end_datetime}")
                
                # Clear date_range_match to prevent conflict
                date_range_match = None
        
        # Parse time ranges (e.g., "from 10am to 2pm", "between 8am and 6pm", "at 2pm")
        # Only if not using absolute datetime range
        if not absolute_datetime_match:
            # Pattern 1: "from 10am to 2pm" or "between 8am and 6pm"
            time_range_match = re.search(r'(?:from|between)\s+([\d:]+\s*[ap]m?)\s+(?:to|and)\s+([\d:]+\s*[ap]m?)', question_lower)
            if time_range_match:
                start_time_str = time_range_match.group(1)
                end_time_str = time_range_match.group(2)
                start_hour = parse_time_to_hour(start_time_str)
                end_hour = parse_time_to_hour(end_time_str)
                if start_hour is not None and end_hour is not None:
                    time_range_str = f"{start_time_str} to {end_time_str}"
                    print(f"[TIME RANGE] Detected: {start_hour}:00 to {end_hour}:00")
            
            # Pattern 2: "at 2pm" or "at 14:00"
            if not time_range_match:
                single_time_match = re.search(r'at\s+([\d:]+\s*[ap]m?)', question_lower)
                if single_time_match:
                    time_str = single_time_match.group(1)
                    start_hour = parse_time_to_hour(time_str)
                    if start_hour is not None:
                        end_hour = start_hour  # Same hour for single time queries
                        time_range_str = f"at {time_str}"
                        print(f"[SINGLE TIME] Detected: {start_hour}:00")
        
        # Parse single date (e.g., "on may 4", "may4", "may 4") - only if no range
        date_filter = None
        date_str = None
        if not date_range_match:
            single_date_match = re.search(r'(?:on\s+)?' + MONTH_RX + r'\s*(\d{1,2})\b', question_lower)
            if single_date_match:
                _m = month_num(single_date_match.group(1))
                day = int(single_date_match.group(2))
                if _m and 1 <= day <= 31:
                    date_filter = timezone.make_aware(datetime(_default_year, _m, day))
                    date_str = f"{datetime(_default_year, _m, 1).strftime('%B')} {day}, {_default_year}"
        
        # VALIDATION: Check if requested dates are within available range
        if available_data['start_date'] and available_data['end_date']:
            # Check single date
            if date_filter:
                # Extract just the date part for comparison (ignore time)
                request_date = date_filter.replace(hour=0, minute=0, second=0, microsecond=0)
                available_start = available_data['start_date'].replace(hour=0, minute=0, second=0, microsecond=0)
                available_end = available_data['end_date'].replace(hour=23, minute=59, second=59, microsecond=999999)
                
                if request_date < available_start or request_date > available_end:
                    return Response({
                        'answer': f"No data available for {date_str}.\n\nAvailable date range: {available_data['start_date'].strftime('%B %d, %Y')} to {available_data['end_date'].strftime('%B %d, %Y')}\n\nPlease ask about dates within this range."
                    })
            
            # Check date range - allow if ANY overlap with available data
            if start_date_filter and end_date_filter:
                # Extract date parts for comparison
                request_start = start_date_filter.replace(hour=0, minute=0, second=0, microsecond=0)
                request_end = end_date_filter.replace(hour=23, minute=59, second=59, microsecond=999999)
                available_start = available_data['start_date'].replace(hour=0, minute=0, second=0, microsecond=0)
                available_end = available_data['end_date'].replace(hour=23, minute=59, second=59, microsecond=999999)
                
                # Only reject if ENTIRELY outside range (no overlap)
                if request_end < available_start or request_start > available_end:
                    return Response({
                        'answer': f"Requested date range ({date_range_str}) is outside available data.\n\nAvailable date range: {available_data['start_date'].strftime('%B %d, %Y')} to {available_data['end_date'].strftime('%B %d, %Y')}\n\nPlease adjust your date range."
                    })
            
            # Check absolute datetime - allow if ANY overlap with available data
            if absolute_start_datetime and absolute_end_datetime:
                # Only reject if ENTIRELY outside range (no overlap)
                if absolute_end_datetime < available_data['start_date'] or absolute_start_datetime > available_data['end_date']:
                    return Response({
                        'answer': f"Requested time range is outside available data.\n\nAvailable date range: {available_data['start_date'].strftime('%B %d, %Y %H:%M')} to {available_data['end_date'].strftime('%B %d, %Y %H:%M')}\n\nPlease adjust your time range."
                    })
        
        # STEP 3: Fetch relevant data based on extracted intent
        data_summary = ""
        metric_observations = {}
        
        # Determine which metric path to take - prioritize multi-metric if detected
        process_cpu = 'cpu' in metrics_requested
        process_memory = 'memory' in metrics_requested
        process_disk = 'disk' in metrics_requested
        process_network = 'network' in metrics_requested
        
        print(f"[Metric Processing] CPU={process_cpu}, Memory={process_memory}, Disk={process_disk}, Network={process_network}")
        
        # Route based on metric type - skip health route if specific metrics requested
        # ALSO skip health route for recommendation/troubleshooting/alerts (they use Vector DB, not metrics)
        if (metric_target == 'health' or metric_target == 'general' or server_target == 'comparison') and not any([process_cpu, process_memory, process_disk, process_network]) and question_intent not in ['recommendation', 'troubleshooting', 'alerts']:
            # Server health check or comparison (only if no specific metrics requested)
            summaries = NmonDailySummary.objects.values('hostname').annotate(
                avg_cpu=Avg('avg_cpu_utilization'),
                peak_cpu=Max('peak_cpu_utilization'),
                avg_memory=Avg('avg_memory_used_pct'),
                total_saturation=Sum('cpu_saturation_count'),
                total_pressure=Sum('memory_pressure_count')
            ).order_by('-avg_cpu')
            
            data_summary += "**Server Performance Overview:**\n\n"
            for i, srv in enumerate(summaries, 1):
                health_status = "[OK] Healthy" if srv['avg_cpu'] < 50 and srv['avg_memory'] < 80 else "[WARN] Moderate" if srv['avg_cpu'] < 70 else "[CRIT] Critical"
                rank_labels = {1: "RANK #1 (HIGHEST)", 2: "RANK #2 (MIDDLE)", 3: "RANK #3 (LOWEST)"}
                rank_desc = rank_labels.get(i, f"RANK #{i}")
                
                data_summary += f"{rank_desc}: {srv['hostname']}\n"
                data_summary += f"  Status: {health_status}\n"
                data_summary += f"  CPU: {srv['avg_cpu']:.1f}% avg, {srv['peak_cpu']:.1f}% peak\n"
                data_summary += f"  Memory: {srv['avg_memory']:.1f}% avg\n"
                data_summary += f"  Alerts: {srv['total_saturation']} CPU, {srv['total_pressure']} Memory\n\n"
        
        # CPU analysis - changed from elif to if to support multi-metric
        if process_cpu:
            print(f"[Processing] CPU metrics for {server_target}")
            print(f"   Date filter: {date_filter}, Date string: {date_str}")
            
            # Determine if specific server or all servers
            specific_server = server_target if server_target in server_names else None
            
            if specific_server:
                # Show ONLY the requested server
                cpu_query = NmonCpuAnalytics.objects.filter(hostname=specific_server)
                
                print(f"[CPU Query] Querying for hostname='{specific_server}'")
                print(f"[CPU Query] Query count: {cpu_query.count()} records")
                
                # Apply date filter if specified
                if absolute_start_datetime and absolute_end_datetime:
                    # Absolute datetime range (e.g., "jan4 2pm to jan5 6am")
                    cpu_query = cpu_query.filter(
                        time__gte=absolute_start_datetime,
                        time__lte=absolute_end_datetime
                    )
                    print(f"[CPU FILTER] Absolute datetime: {absolute_start_datetime} to {absolute_end_datetime}")
                elif date_filter:
                    if start_hour is not None and end_hour is not None:
                        # Hour-specific filtering
                        cpu_query = cpu_query.filter(
                            time__gte=date_filter + timedelta(hours=start_hour),
                            time__lt=date_filter + timedelta(hours=end_hour + 1)
                        )
                        print(f"[CPU FILTER] Hourly: {start_hour}:00 to {end_hour}:00")
                    else:
                        # Full day
                        cpu_query = cpu_query.filter(
                            time__gte=date_filter,
                            time__lt=date_filter + timedelta(days=1)
                        )
                # Apply date range filter if present
                elif start_date_filter and end_date_filter:
                    if start_hour is not None and end_hour is not None:
                        # Multi-day with hour filtering (same hours each day)
                        cpu_query = cpu_query.filter(
                            time__hour__gte=start_hour,
                            time__hour__lte=end_hour,
                            time__gte=start_date_filter,
                            time__lte=end_date_filter
                        )
                        print(f"[CPU FILTER] Multi-day hourly: {start_hour}:00 to {end_hour}:00 each day")
                    else:
                        # Full days
                        cpu_query = cpu_query.filter(
                            time__gte=start_date_filter,
                            time__lte=end_date_filter
                        )
                
                cpu_data = cpu_query.aggregate(
                    avg_cpu=Avg(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct')),
                    saturation=Sum('cpu_saturation_events')
                )
                
                print(f"[CPU DATA] Query returned: {cpu_data}")
                print(f"[CPU DATA] Record count: {cpu_query.count()}")
                
                # Check if data exists
                if cpu_data['avg_cpu'] is None or cpu_query.count() == 0:
                    print(f"[CPU DATA] No data found for the specified time range")
                    header = _format_metric_scope_header(
                        "CPU", specific_server,
                        date_str=date_str,
                        date_range_str=date_range_str,
                        time_range_str=time_range_str,
                        absolute_start_datetime=absolute_start_datetime,
                        absolute_end_datetime=absolute_end_datetime,
                    )
                    data_summary += f"\n**{header}**\n\n"
                    data_summary += f"No CPU data available for the specified time range.\n"
                else:
                    # Get peak CPU from the analytics (already contains hourly averages)
                    peak_record = cpu_query.annotate(
                        total_cpu=F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct')
                    ).order_by('-total_cpu').first()
                    
                    peak_cpu = float(peak_record.total_cpu) if peak_record else cpu_data['avg_cpu']
                    
                    header = _format_metric_scope_header(
                        "CPU", specific_server,
                        date_str=date_str,
                        date_range_str=date_range_str,
                        time_range_str=time_range_str,
                        absolute_start_datetime=absolute_start_datetime,
                        absolute_end_datetime=absolute_end_datetime,
                    )
                    data_summary += f"\n**{header}**\n\n"
                    data_summary += f"Average CPU Usage: {cpu_data['avg_cpu']:.1f}%\n"
                    data_summary += f"Peak CPU Usage: {peak_cpu:.1f}%\n"
                    data_summary += f"CPU Saturation Events: {cpu_data['saturation']}\n"
                    metric_observations['cpu'] = {
                        'average': float(cpu_data['avg_cpu']),
                        'peak': float(peak_cpu),
                        'events': int(cpu_data['saturation'] or 0),
                    }
                    print(f"[CPU Data] Added to data_summary: avg={cpu_data['avg_cpu']:.1f}%, peak={peak_cpu:.1f}%")
            else:
                # All servers comparison
                cpu_by_server = NmonCpuAnalytics.objects.values('hostname').annotate(
                    avg_cpu=Avg(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct')),
                    saturation=Sum('cpu_saturation_events')
                ).order_by('-avg_cpu')
                
                data_summary += "**CPU Performance by Server (HIGHEST to LOWEST):**\n\n"
                for i, srv in enumerate(cpu_by_server, 1):
                    rank_labels = {1: "RANK #1 (HIGHEST)", 2: "RANK #2 (MIDDLE)", 3: "RANK #3 (LOWEST)"}
                    rank_desc = rank_labels.get(i, f"RANK #{i}")
                    data_summary += f"{rank_desc}: {srv['hostname']} - {srv['avg_cpu']:.1f}% avg, {srv['saturation']} saturation events\n"
                
                # Add summary
                data_summary += f"\n**Summary:**\n"
                data_summary += f"**Highest CPU:** {cpu_by_server[0]['hostname']} ({cpu_by_server[0]['avg_cpu']:.1f}%)\n"
                data_summary += f"**Lowest CPU:** {cpu_by_server[len(cpu_by_server)-1]['hostname']} ({cpu_by_server[len(cpu_by_server)-1]['avg_cpu']:.1f}%)\n"
        
        # Memory analysis - changed from elif to if to support multi-metric
        if process_memory:
            print(f"[Processing] Memory analysis for server_target='{server_target}'")
            # Determine if specific server or all servers
            specific_server = server_target if server_target in server_names else None
            
            if specific_server:
                # Single server memory analysis
                mem_query = NmonMemoryAnalytics.objects.filter(hostname=specific_server)
                
                # Apply absolute datetime filter if specified (cross-day time ranges)
                if absolute_start_datetime and absolute_end_datetime:
                    mem_query = mem_query.filter(
                        time__gte=absolute_start_datetime,
                        time__lte=absolute_end_datetime
                    )
                    print(f"[MEMORY FILTER] Absolute datetime: {absolute_start_datetime} to {absolute_end_datetime}")
                # Apply date filter if specified
                elif date_filter:
                    if start_hour is not None and end_hour is not None:
                        mem_query = mem_query.filter(
                            time__gte=date_filter + timedelta(hours=start_hour),
                            time__lt=date_filter + timedelta(hours=end_hour + 1)
                        )
                        print(f"[MEMORY FILTER] Date {date_filter.date()} with hours {start_hour}-{end_hour}")
                    else:
                        mem_query = mem_query.filter(
                            time__gte=date_filter,
                            time__lt=date_filter + timedelta(days=1)
                        )
                        print(f"[MEMORY FILTER] Date: {date_filter.date()}")
                # Apply date range filter if present
                elif start_date_filter and end_date_filter:
                    if start_hour is not None and end_hour is not None:
                        mem_query = mem_query.filter(
                            time__gte=start_date_filter,
                            time__lte=end_date_filter,
                            time__hour__gte=start_hour,
                            time__hour__lte=end_hour
                        )
                        print(f"[MEMORY FILTER] Date range {start_date_filter.date()} to {end_date_filter.date()} with hours {start_hour}-{end_hour}")
                    else:
                        mem_query = mem_query.filter(
                            time__gte=start_date_filter,
                            time__lte=end_date_filter
                        )
                        print(f"[MEMORY FILTER] Date range: {start_date_filter.date()} to {end_date_filter.date()}")
                
                mem_data = mem_query.aggregate(
                    avg_mem=Avg('avg_mem_used_pct'),
                    peak_mem=Max('max_mem_used_pct'),
                    pressure=Sum('memory_pressure_events')
                )
                
                header = _format_metric_scope_header(
                    "Memory", specific_server,
                    date_str=date_str,
                    date_range_str=date_range_str,
                    time_range_str=time_range_str,
                    absolute_start_datetime=absolute_start_datetime,
                    absolute_end_datetime=absolute_end_datetime,
                )
                data_summary += f"\n**{header}**\n\n"
                data_summary += f"Average Memory Usage: {mem_data['avg_mem']:.1f}%\n"
                data_summary += f"Peak Memory Usage: {mem_data['peak_mem']:.1f}%\n"
                data_summary += f"Memory Pressure Events: {mem_data['pressure']}\n"
                metric_observations['memory'] = {
                    'average': float(mem_data['avg_mem']),
                    'peak': float(mem_data['peak_mem']),
                    'events': int(mem_data['pressure'] or 0),
                }
                print(f"[Memory Data] Added to data_summary: avg={mem_data['avg_mem']:.1f}%, peak={mem_data['peak_mem']:.1f}%")
            else:
                # All servers comparison
                mem_by_server = NmonMemoryAnalytics.objects.values('hostname').annotate(
                    avg_mem=Avg('avg_mem_used_pct'),
                    peak_mem=Max('max_mem_used_pct'),
                    pressure=Sum('memory_pressure_events')
                ).order_by('-avg_mem')
                
                data_summary += "**Memory Performance by Server (HIGHEST to LOWEST):**\n\n"
                for i, srv in enumerate(mem_by_server, 1):
                    rank_labels = {1: "RANK #1 (HIGHEST)", 2: "RANK #2 (MIDDLE)", 3: "RANK #3 (LOWEST)"}
                    rank_desc = rank_labels.get(i, f"RANK #{i}")
                    data_summary += f"{rank_desc}: {srv['hostname']} - {srv['avg_mem']:.1f}% avg, {srv['peak_mem']:.1f}% peak, {srv['pressure']} pressure events\n"
        
        # Disk analysis - changed from elif to if to support multi-metric
        if process_disk:
            # Determine if specific server or all servers
            specific_server = server_target if server_target in server_names else None
            
            if specific_server:
                # Single server disk analysis
                disk_query = NmonDiskAnalytics.objects.filter(hostname=specific_server)
                
                # Apply absolute datetime filter if specified (cross-day time ranges)
                if absolute_start_datetime and absolute_end_datetime:
                    disk_query = disk_query.filter(
                        time__gte=absolute_start_datetime,
                        time__lte=absolute_end_datetime
                    )
                    print(f"[DISK FILTER] Absolute datetime: {absolute_start_datetime} to {absolute_end_datetime}")
                # Apply date filter if specified
                elif date_filter:
                    if start_hour is not None and end_hour is not None:
                        disk_query = disk_query.filter(
                            time__gte=date_filter + timedelta(hours=start_hour),
                            time__lt=date_filter + timedelta(hours=end_hour + 1)
                        )
                        print(f"[DISK FILTER] Date {date_filter.date()} with hours {start_hour}-{end_hour}")
                    else:
                        disk_query = disk_query.filter(
                            time__gte=date_filter,
                            time__lt=date_filter + timedelta(days=1)
                        )
                        print(f"[DISK FILTER] Date: {date_filter.date()}")
                # Apply date range filter if present
                elif start_date_filter and end_date_filter:
                    if start_hour is not None and end_hour is not None:
                        disk_query = disk_query.filter(
                            time__gte=start_date_filter,
                            time__lte=end_date_filter,
                            time__hour__gte=start_hour,
                            time__hour__lte=end_hour
                        )
                        print(f"[DISK FILTER] Date range {start_date_filter.date()} to {end_date_filter.date()} with hours {start_hour}-{end_hour}")
                    else:
                        disk_query = disk_query.filter(
                            time__gte=start_date_filter,
                            time__lte=end_date_filter
                        )
                        print(f"[DISK FILTER] Date range: {start_date_filter.date()} to {end_date_filter.date()}")
                
                disk_data = disk_query.aggregate(
                    avg_busy=Avg('avg_busy_pct'),
                    peak_busy=Max('max_busy_pct'),
                    total_read=Sum('total_read_mb'),
                    total_write=Sum('total_write_mb'),
                    high_util_events=Sum('high_utilization_events')
                )
                
                header = _format_metric_scope_header(
                    "Disk", specific_server,
                    date_str=date_str,
                    date_range_str=date_range_str,
                    time_range_str=time_range_str,
                    absolute_start_datetime=absolute_start_datetime,
                    absolute_end_datetime=absolute_end_datetime,
                )
                data_summary += f"\n**{header}**\n\n"
                data_summary += f"Average Disk Busy: {disk_data['avg_busy']:.1f}%\n"
                data_summary += f"Peak Disk Busy: {disk_data['peak_busy']:.1f}%\n"
                data_summary += f"Total Data Read: {disk_data['total_read']:.2f} MB\n"
                data_summary += f"Total Data Written: {disk_data['total_write']:.2f} MB\n"
                data_summary += f"Disk High Utilization Events: {disk_data['high_util_events']}\n"
                metric_observations['disk'] = {
                    'average': float(disk_data['avg_busy']),
                    'peak': float(disk_data['peak_busy']),
                    'events': int(disk_data['high_util_events'] or 0),
                }
            else:
                # All servers comparison
                disk_by_server = NmonDiskAnalytics.objects.values('hostname').annotate(
                    avg_busy=Avg('avg_busy_pct'),
                    peak_busy=Max('max_busy_pct'),
                    total_read=Sum('total_read_mb'),
                    total_write=Sum('total_write_mb')
                ).order_by('-avg_busy')
                
                data_summary += "**Disk Performance by Server (HIGHEST to LOWEST):**\n\n"
                for i, srv in enumerate(disk_by_server, 1):
                    rank_labels = {1: "RANK #1 (HIGHEST)", 2: "RANK #2 (MIDDLE)", 3: "RANK #3 (LOWEST)"}
                    rank_desc = rank_labels.get(i, f"RANK #{i}")
                    data_summary += f"{rank_desc}: {srv['hostname']} - {srv['avg_busy']:.1f}% busy, Read: {srv['total_read']:.2f} MB, Write: {srv['total_write']:.2f} MB\n"
        
        # Network analysis - changed from elif to if to support multi-metric
        if process_network:
            # Determine if specific server or all servers
            specific_server = server_target if server_target in server_names else None
            
            if specific_server:
                # Single server network analysis
                network_query = NmonNetworkAnalytics.objects.filter(hostname=specific_server)
                
                # Apply absolute datetime filter if specified (cross-day time ranges)
                if absolute_start_datetime and absolute_end_datetime:
                    network_query = network_query.filter(
                        time__gte=absolute_start_datetime,
                        time__lte=absolute_end_datetime
                    )
                    print(f"[NETWORK FILTER] Absolute datetime: {absolute_start_datetime} to {absolute_end_datetime}")
                # Apply date filter if specified
                elif date_filter:
                    if start_hour is not None and end_hour is not None:
                        network_query = network_query.filter(
                            time__gte=date_filter + timedelta(hours=start_hour),
                            time__lt=date_filter + timedelta(hours=end_hour + 1)
                        )
                        print(f"[NETWORK FILTER] Date {date_filter.date()} with hours {start_hour}-{end_hour}")
                    else:
                        network_query = network_query.filter(
                            time__gte=date_filter,
                            time__lt=date_filter + timedelta(days=1)
                        )
                        print(f"[NETWORK FILTER] Date: {date_filter.date()}")
                # Apply date range filter if present
                elif start_date_filter and end_date_filter:
                    if start_hour is not None and end_hour is not None:
                        network_query = network_query.filter(
                            time__gte=start_date_filter,
                            time__lte=end_date_filter,
                            time__hour__gte=start_hour,
                            time__hour__lte=end_hour
                        )
                        print(f"[NETWORK FILTER] Date range {start_date_filter.date()} to {end_date_filter.date()} with hours {start_hour}-{end_hour}")
                    else:
                        network_query = network_query.filter(
                            time__gte=start_date_filter,
                            time__lte=end_date_filter
                        )
                        print(f"[NETWORK FILTER] Date range: {start_date_filter.date()} to {end_date_filter.date()}")
                
                network_data = network_query.aggregate(
                    total_rx=Sum('total_rx_mb'),
                    total_tx=Sum('total_tx_mb'),
                    avg_rx_rate=Avg('avg_rx_kbs'),
                    avg_tx_rate=Avg('avg_tx_kbs'),
                    traffic_spikes=Sum('traffic_spike_events')
                )
                
                # Get interface breakdown
                interface_query = network_query
                interface_stats = interface_query.values('interface').annotate(
                    total_rx=Sum('total_rx_mb'),
                    total_tx=Sum('total_tx_mb')
                ).order_by('-total_rx')
                
                total_traffic = (network_data['total_rx'] or 0) + (network_data['total_tx'] or 0)
                
                header = _format_metric_scope_header(
                    "Network", specific_server,
                    date_str=date_str,
                    date_range_str=date_range_str,
                    time_range_str=time_range_str,
                    absolute_start_datetime=absolute_start_datetime,
                    absolute_end_datetime=absolute_end_datetime,
                )
                data_summary += f"\n**{header}**\n\n"
                data_summary += f"Total Data Received (RX): {network_data['total_rx']:.2f} MB\n"
                data_summary += f"Total Data Transmitted (TX): {network_data['total_tx']:.2f} MB\n"
                data_summary += f"Total Network Traffic: {total_traffic:.2f} MB\n"
                data_summary += f"Average RX Rate: {network_data['avg_rx_rate']:.2f} KB/s\n"
                data_summary += f"Average TX Rate: {network_data['avg_tx_rate']:.2f} KB/s\n"
                data_summary += f"Network Traffic Spike Events: {network_data['traffic_spikes']}\n\n"
                metric_observations['network'] = {
                    'average': float(network_data['avg_rx_rate'] or 0) + float(network_data['avg_tx_rate'] or 0),
                    'peak': float(network_data['avg_rx_rate'] or 0) + float(network_data['avg_tx_rate'] or 0),
                    'events': int(network_data['traffic_spikes'] or 0),
                }
                
                # Interface breakdown
                if interface_stats:
                    data_summary += "**Traffic by Interface:**\n"
                    for intf in interface_stats:
                        data_summary += f"  - {intf['interface']}: RX {intf['total_rx']:.2f} MB, TX {intf['total_tx']:.2f} MB\n"
            else:
                # All servers comparison
                network_by_server = NmonNetworkAnalytics.objects.values('hostname').annotate(
                    total_rx=Sum('total_rx_mb'),
                    total_tx=Sum('total_tx_mb'),
                    avg_rx_rate=Avg('avg_rx_kbs'),
                    avg_tx_rate=Avg('avg_tx_kbs'),
                    traffic_spikes=Sum('traffic_spike_events')
                ).order_by('-total_rx')
                
                data_summary += "**Network Performance by Server (HIGHEST to LOWEST by RX):**\n\n"
                for i, srv in enumerate(network_by_server, 1):
                    rank_labels = {1: "RANK #1 (HIGHEST)", 2: "RANK #2 (MIDDLE)", 3: "RANK #3 (LOWEST)"}
                    rank_desc = rank_labels.get(i, f"RANK #{i}")
                    total_traffic = (srv['total_rx'] or 0) + (srv['total_tx'] or 0)
                    data_summary += f"{rank_desc}: {srv['hostname']}\n"
                    data_summary += f"  RX: {srv['total_rx']:.2f} MB, TX: {srv['total_tx']:.2f} MB\n"
                    data_summary += f"  Total: {total_traffic:.2f} MB, Spikes: {srv['traffic_spikes']}\n\n"
        
        # Add intent-specific context based on question type (intent was already detected earlier)
        if question_intent == 'alerts':
            specific_server = server_target if server_target in server_names else None
            alert_metrics = [metric for metric in metrics_requested if metric in {'cpu', 'memory', 'disk', 'network'}]
            data_summary += "\n"
            data_summary += "**Alerts and Issues:**\n\n"

            # Metric-specific event counters keep a network question from
            # dumping unrelated CPU/memory/disk alerts.
            if specific_server and alert_metrics:
                event_lines = []
                if 'cpu' in alert_metrics:
                    values = NmonCpuAnalytics.objects.filter(hostname=specific_server).aggregate(
                        total=Sum('cpu_saturation_events'),
                        peak=Max(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct')),
                    )
                    count = values['total'] or 0
                    peak = float(values['peak'] or 0)
                    verdict = "CPU saturation detected" if count > 0 else "No CPU saturation detected"
                    event_lines.append(f"{verdict}: {count} saturation events; peak CPU {peak:.1f}%")
                if 'memory' in alert_metrics:
                    values = NmonMemoryAnalytics.objects.filter(hostname=specific_server).aggregate(
                        total=Sum('memory_pressure_events'), peak=Max('max_mem_used_pct')
                    )
                    count = values['total'] or 0
                    peak = float(values['peak'] or 0)
                    verdict = "Memory pressure detected" if count > 0 else "No memory pressure detected"
                    event_lines.append(f"{verdict}: {count} pressure events; peak memory {peak:.1f}%")
                if 'disk' in alert_metrics:
                    values = NmonDiskAnalytics.objects.filter(hostname=specific_server).aggregate(
                        total=Sum('high_utilization_events'), peak=Max('max_busy_pct')
                    )
                    count = values['total'] or 0
                    peak = float(values['peak'] or 0)
                    saturated = count > 0 or peak >= 70
                    verdict = "Disk saturation indicators detected" if saturated else "No disk saturation detected"
                    event_lines.append(
                        f"{verdict}: {count} high-utilization events; peak disk busy {peak:.1f}%"
                    )
                if 'network' in alert_metrics:
                    count = NmonNetworkAnalytics.objects.filter(hostname=specific_server).aggregate(
                        total=Sum('traffic_spike_events')
                    )['total'] or 0
                    verdict = "Network spikes detected" if count > 0 else "No network spikes detected"
                    event_lines.append(f"{verdict}: {count} traffic spike events")
                data_summary += f"**{specific_server}:**\n"
                for line in event_lines:
                    data_summary += f"- {line}\n"
                data_summary += "\n"
            else:
                alerts_query = NmonDailySummary.objects.filter(cpu_saturation_count__gt=0)
                if specific_server:
                    alerts_query = alerts_query.filter(hostname=specific_server)
                alerts = alerts_query.values(
                    'hostname', 'utilization_category',
                    'cpu_saturation_count', 'memory_pressure_count'
                )
                if alerts:
                    for alert in alerts:
                        data_summary += f"**Warning:** {alert['hostname']} - {alert['utilization_category']}\n"
                        data_summary += f"   CPU Saturation Events: {alert['cpu_saturation_count']}\n"
                        data_summary += f"   Memory Pressure Events: {alert['memory_pressure_count']}\n\n"
                else:
                    server_msg = f"for {server_target}" if specific_server else "across all servers"
                    data_summary += f"No threshold alerts detected {server_msg}.\n"

            # ---- Statistical anomaly detection (numpy/scipy/sklearn) ----
            # Adds explainable "when did it deviate" detail on top of the
            # threshold-count alerts above.
            try:
                anomaly_servers = [server_target] if server_target in server_names else list(server_names)
                anomaly_servers = anomaly_servers[:5]  # keep response bounded
                stat_section = ""
                for srv in anomaly_servers:
                    results = statistical_anomaly_service.detect_server_anomalies(
                        srv, metrics=alert_metrics or ['cpu', 'memory', 'disk', 'network'],
                        start_date=locals().get('absolute_start_datetime') or locals().get('start_date_filter'),
                        end_date=locals().get('absolute_end_datetime') or locals().get('end_date_filter'),
                    )
                    if results and any(r['anomalies'] for r in results.values()):
                        stat_section += "\n" + statistical_anomaly_service.format_anomaly_report(srv, results) + "\n"
                if stat_section:
                    data_summary += "\n" + stat_section
            except Exception as _anom_exc:
                print(f"[STAT ANOMALY] skipped: {_anom_exc}")
        
        elif question_intent == 'comparison':
            # Add top resource consumers if not already included
            if 'top' in question_lower or 'highest' in question_lower or 'busiest' in question_lower:
                top_cpu = NmonCpuAnalytics.objects.values('hostname').annotate(
                    cpu_usage=Avg(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct'))
                ).order_by('-cpu_usage')[:3]
                
                top_mem = NmonMemoryAnalytics.objects.values('hostname').annotate(
                    mem_usage=Avg('avg_mem_used_pct')
                ).order_by('-mem_usage')[:3]
                
                data_summary += "\n"
                data_summary += "**Top Resource Consumers:**\n\n"
                data_summary += "**CPU Leaders:**\n"
                for i, srv in enumerate(top_cpu, 1):
                    data_summary += f"  {i}. {srv['hostname']}: {srv['cpu_usage']:.1f}% CPU\n"
                
                data_summary += "\n**Memory Leaders:**\n"
                for i, srv in enumerate(top_mem, 1):
                    data_summary += f"  {i}. {srv['hostname']}: {srv['mem_usage']:.1f}% Memory\n"
        
        # For recommendations, troubleshooting, root cause - the LLM will generate based on available data
        # No additional data gathering needed, the LLM prompt will handle these intents

        # ---- Cross-metric root-cause correlation (numpy/pandas) ----
        if question_intent in ['root_cause', 'troubleshooting']:
            try:
                corr_servers = [server_target] if server_target in server_names else list(server_names)[:3]
                corr_section = ""
                for srv in corr_servers:
                    corr = correlation_service.correlate_metrics(
                        srv,
                        start_date=locals().get('absolute_start_datetime') or locals().get('start_date_filter'),
                        end_date=locals().get('absolute_end_datetime') or locals().get('end_date_filter'),
                    )
                    rendered = correlation_service.format_correlation_report(corr)
                    if rendered:
                        corr_section += "\n" + rendered + "\n"
                if corr_section:
                    data_summary += "\n" + corr_section
            except Exception as _corr_exc:
                print(f"[CORRELATION] skipped: {_corr_exc}")
        
        # ==================== VECTOR DB INTELLIGENCE ====================
        # Add anomaly detection and incident matching insights
        # ONLY for comprehensive analysis intents, NOT for simple metric queries
        vector_insights = ""
        incident_matches = []  # populated by Vector DB, used in recommendation output
        
        if VECTOR_DB_AVAILABLE and question_intent in ['full_analysis', 'root_cause', 'troubleshooting', 'recommendation', 'alerts']:
            try:
                print(f"[VECTOR DB] Running anomaly detection for {question_intent} intent")
                vector_db = NmonVectorDB()
                
                # Determine which servers to analyze
                servers_to_analyze = []
                if server_target in server_names:
                    servers_to_analyze = [server_target]
                else:
                    # Analyze all servers for overview questions
                    servers_to_analyze = server_names
                
                # Get current metrics for each server
                conn = psycopg2.connect(
                    dbname="nmon_db",
                    user="MnsUser",
                    password="NMON2026",
                    host="localhost",
                    port="5432"
                )
                cursor = conn.cursor(cursor_factory=RealDictCursor)
                
                anomaly_count = 0
                incident_matches = []
                
                for srv in servers_to_analyze:
                    # Fetch latest metrics
                    print(f"[TimescaleDB] Fetching CPU metrics for {srv}")
                    cursor.execute("""
                        SELECT 
                            (avg_user_pct + avg_sys_pct) as cpu,
                            avg_wait_pct as cpu_wait
                        FROM nmon_cpu_analytics
                        WHERE hostname = %s
                        ORDER BY time DESC LIMIT 1
                    """, (srv,))
                    cpu_row = cursor.fetchone() or {}
                    print(f"   CPU: {cpu_row.get('cpu', 0):.2f}%")
                    
                    print(f"[TimescaleDB] Fetching Memory metrics for {srv}")
                    cursor.execute("""
                        SELECT avg_mem_used_pct as memory, avg_swap_used_pct as swap_used
                        FROM nmon_memory_analytics
                        WHERE hostname = %s
                        ORDER BY time DESC LIMIT 1
                    """, (srv,))
                    mem_row = cursor.fetchone() or {}
                    print(f"   Memory: {mem_row.get('memory', 0):.2f}%")
                    
                    print(f"[TimescaleDB] Fetching Disk metrics for {srv}")
                    cursor.execute("""
                        SELECT AVG(avg_busy_pct) as disk_busy, SUM(total_read_mb) as disk_read, SUM(total_write_mb) as disk_write
                        FROM nmon_disk_analytics
                        WHERE hostname = %s
                        AND time = (
                            SELECT MAX(time) FROM nmon_disk_analytics WHERE hostname = %s
                        )
                        GROUP BY hostname
                    """, (srv, srv))
                    disk_row = cursor.fetchone() or {}
                    print(f"   Disk Busy: {disk_row.get('disk_busy', 0):.2f}%")
                    
                    print(f"[TimescaleDB] Fetching Network metrics for {srv}")
                    cursor.execute("""
                        SELECT AVG(avg_rx_kbs) as network_rx, AVG(avg_tx_kbs) as network_tx
                        FROM nmon_network_analytics
                        WHERE hostname = %s
                        AND time = (
                            SELECT MAX(time) FROM nmon_network_analytics WHERE hostname = %s
                        )
                        GROUP BY hostname
                    """, (srv, srv))
                    net_row = cursor.fetchone() or {}
                    print(f"   Network: RX={net_row.get('network_rx', 0):.2f} KB/s, TX={net_row.get('network_tx', 0):.2f} KB/s")
                    
                    current_metrics = {
                        "cpu": float(cpu_row.get('cpu', 0) or 0),
                        "cpu_wait": float(cpu_row.get('cpu_wait', 0) or 0),
                        "memory": float(mem_row.get('memory', 0) or 0),
                        "swap_used": float(mem_row.get('swap_used', 0) or 0),
                        "disk_busy": float(disk_row.get('disk_busy', 0) or 0),
                        "disk_read": float(disk_row.get('disk_read', 0) or 0),
                        "disk_write": float(disk_row.get('disk_write', 0) or 0),
                        "network_rx": float(net_row.get('network_rx', 0) or 0),
                        "network_tx": float(net_row.get('network_tx', 0) or 0),
                    }
                    
                    # Anomaly detection for this server
                    is_anomaly, similarity, normal_pattern = vector_db.detect_anomaly(
                        hostname=srv,
                        current_metrics=current_metrics,
                        threshold=0.70
                    )
                    
                    if is_anomaly:
                        anomaly_count += 1
                        if not vector_insights:
                            vector_insights += f"\n\n**AI Anomaly Detection Results**\n"
                        
                        vector_insights += f"\nAnomaly Detected on {srv}:\n"
                        vector_insights += f"   Current behavior is {abs((1-similarity)*100):.1f}% different from normal patterns\n"
                        vector_insights += f"   Similarity to normal: {similarity*100:.1f}% (Threshold: 70%)\n"
                        if normal_pattern:
                            pname = normal_pattern.get('pattern_name', 'unknown')
                            vector_insights += f"   Closest normal pattern: {pname}\n"
                            # Include labelled baseline values so the LLM compares correctly
                            pmeta = normal_pattern.get('metadata', {})
                            bp_cpu = pmeta.get('cpu')
                            bp_mem = pmeta.get('memory')
                            bp_disk = pmeta.get('disk_busy')
                            bp_parts = []
                            if bp_cpu is not None:
                                bp_parts.append(f"CPU baseline={bp_cpu:.1f}%")
                            if bp_mem is not None:
                                bp_parts.append(f"Memory baseline={bp_mem:.1f}%")
                            if bp_disk is not None:
                                bp_parts.append(f"Disk baseline={bp_disk:.1f}%")
                            if bp_parts:
                                vector_insights += f"   LABELLED BASELINE ({pname}): {', '.join(bp_parts)}\n"
                        vector_insights += f"   Current Metrics: CPU={current_metrics['cpu']:.1f}%, Memory={current_metrics['memory']:.1f}%, Disk={current_metrics['disk_busy']:.1f}%\n"
                    
                    # Check for similar incidents
                    similar_incidents = vector_db.find_similar_incidents(
                        current_metrics=current_metrics,
                        hostname=None,
                        n_results=3
                    )
                    
                    high_match_incidents = [inc for inc in similar_incidents if inc['similarity'] > 0.70]
                    if question_intent == 'alerts' and alert_metrics:
                        incident_types_by_metric = {
                            'cpu': {'cpu_spike', 'noisy_neighbor', 'slow_degradation'},
                            'memory': {'memory_leak', 'noisy_neighbor'},
                            'disk': {'disk_fill'},
                            'network': {'network_saturation'},
                        }
                        allowed_incident_types = set().union(*(
                            incident_types_by_metric.get(metric, set())
                            for metric in alert_metrics
                        ))
                        high_match_incidents = [
                            inc for inc in high_match_incidents
                            if inc.get('incident_type') in allowed_incident_types
                        ]
                    
                    if high_match_incidents:
                        for inc in high_match_incidents[:2]:
                            incident_matches.append({
                                'server': srv,
                                'incident': inc
                            })
                
                cursor.close()
                
                # Add incident matches to insights
                if incident_matches:
                    if not vector_insights:
                        vector_insights += "\n\n"
                    vector_insights += f"\n**Similar Past Incidents Found ({len(incident_matches)} matches):**\n\n"
                    
                    for idx, match in enumerate(incident_matches[:3], 1):
                        inc = match['incident']
                        original_server = inc['metadata'].get('hostname', 'Unknown')
                        vector_insights += f"Match #{idx} (analyzing {match['server']}, incident was on {original_server}):\n"
                        vector_insights += f"   Incident Type: {inc['incident_type']}\n"
                        vector_insights += f"   Similarity: {inc['similarity']*100:.1f}%\n"
                        vector_insights += f"   Original Server: {original_server}\n"
                        vector_insights += f"   **Proven Solution:** {inc['solution'][:150]}...\n\n"
                
                # Add summary if we found issues
                if anomaly_count > 0 or incident_matches:
                    vector_insights += "\n"
                    if anomaly_count > 0:
                        vector_insights += f"**Total Anomalies Detected:** {anomaly_count} server(s)\n"
                    if incident_matches:
                        vector_insights += f"**Knowledge Base Matches:** {len(incident_matches)} similar incident(s) with proven solutions\n"

                # ---- RAG: retrieve grounded knowledge (capacity insights /
                # anomaly explanations) relevant to the user's question ----
                try:
                    kb_matches = vector_db.search_knowledge(question, n_results=3)
                    kb_matches = [m for m in kb_matches if m.get('relevance', 0) >= 0.55]
                    if kb_matches:
                        vector_insights += "\n**Relevant Knowledge Base Context:**\n"
                        for km in kb_matches:
                            title = km['metadata'].get('title', 'Knowledge')
                            vector_insights += f"  - {title}: {km['document'][:220]}\n"
                except Exception as _kb_exc:
                    print(f"[RAG KNOWLEDGE] skipped: {_kb_exc}")
                
                # For RECOMMENDATION queries, search performance patterns for best practices
                if question_intent == 'recommendation':
                    print(f"[VECTOR DB] Searching performance patterns for recommendations")
                    for srv in servers_to_analyze:
                        # Fetch latest metrics for pattern search
                        cursor = conn.cursor(cursor_factory=RealDictCursor)
                        cursor.execute("""
                            SELECT 
                                (avg_user_pct + avg_sys_pct) as cpu,
                                avg_wait_pct as cpu_wait
                            FROM nmon_cpu_analytics
                            WHERE hostname = %s
                            ORDER BY time DESC LIMIT 1
                        """, (srv,))
                        cpu_row = cursor.fetchone() or {}
                        
                        cursor.execute("""
                            SELECT avg_mem_used_pct as memory, avg_swap_used_pct as swap_used
                            FROM nmon_memory_analytics
                            WHERE hostname = %s
                            ORDER BY time DESC LIMIT 1
                        """, (srv,))
                        mem_row = cursor.fetchone() or {}
                        
                        cursor.execute("""
                            SELECT AVG(avg_busy_pct) as disk_busy
                            FROM nmon_disk_analytics
                            WHERE hostname = %s
                            AND time = (
                                SELECT MAX(time) FROM nmon_disk_analytics WHERE hostname = %s
                            )
                        """, (srv, srv))
                        disk_row = cursor.fetchone() or {}
                        
                        cursor.execute("""
                            SELECT AVG(avg_rx_kbs) as network_rx, AVG(avg_tx_kbs) as network_tx
                            FROM nmon_network_analytics
                            WHERE hostname = %s
                            AND time = (
                                SELECT MAX(time) FROM nmon_network_analytics WHERE hostname = %s
                            )
                        """, (srv, srv))
                        net_row = cursor.fetchone() or {}
                        cursor.close()
                        
                        current_metrics = {
                            "cpu": float(cpu_row.get('cpu', 0) or 0),
                            "cpu_wait": float(cpu_row.get('cpu_wait', 0) or 0),
                            "memory": float(mem_row.get('memory', 0) or 0),
                            "swap_used": float(mem_row.get('swap_used', 0) or 0),
                            "disk_busy": float(disk_row.get('disk_busy', 0) or 0),
                            "network_rx": float(net_row.get('network_rx', 0) or 0),
                            "network_tx": float(net_row.get('network_tx', 0) or 0),
                        }
                        
                        # Search for similar performance patterns
                        similar_patterns = vector_db.find_similar_patterns(
                            current_metrics=current_metrics,
                            hostname=srv,
                            n_results=3
                        )
                        
                        if similar_patterns:
                            if not vector_insights or ' PERFORMANCE PATTERNS' not in vector_insights:
                                if not vector_insights:
                                    vector_insights = "\n\n"
                                vector_insights += f"\n**Performance Patterns from Vector DB:**\n\n"
                            
                            vector_insights += f"Pattern Analysis for {srv}:\n"
                            for idx, pattern in enumerate(similar_patterns[:2], 1):
                                vector_insights += f"   Match #{idx}: {pattern['metadata'].get('pattern_name', 'Unknown Pattern')}\n"
                                vector_insights += f"   Similarity: {pattern['similarity']*100:.1f}%\n"
                                vector_insights += f"   Details: {pattern['document'][:200]}...\n\n"
                
                # Close the database connection after all Vector DB work is done
                try:
                    conn.close()
                except Exception:
                    pass
            
            except Exception as vec_error:
                # If Vector DB fails, add a note but continue with regular analysis
                vector_insights = f"\n\n[Note: Advanced AI analysis unavailable - {str(vec_error)}]\n"
        
        # Append vector insights to data summary
        if vector_insights:
            data_summary += vector_insights

        # Structured operational intelligence: temporal recurrence, citations,
        # episodes, forecasts, timelines, fleet comparisons, and playbooks.
        # The same evidence is appended to the prompt and returned as metadata,
        # so the UI never needs to reverse-engineer prose.
        intelligence_bundle = {}
        technical_intents = {
            'metric', 'comparison', 'alerts', 'trend', 'recommendation', 'compound',
            'capacity', 'health', 'root_cause', 'troubleshooting', 'full_analysis',
            'baseline', 'episodes', 'forecast', 'historical_search', 'recurrence',
        }
        if question_intent in technical_intents:
            try:
                intelligence_vector_db = None
                if VECTOR_DB_AVAILABLE:
                    intelligence_vector_db = locals().get('vector_db') or NmonVectorDB()
                requested_for_intelligence = [
                    metric for metric in (metrics_requested or [])
                    if metric in operational_intelligence_service.METRICS
                ]
                intelligence_bundle = operational_intelligence_service.build_chat_intelligence_bundle(
                    question=question,
                    hostname=server_target,
                    intent=question_intent,
                    metrics=requested_for_intelligence,
                    vector_db=intelligence_vector_db,
                )
                rendered_intelligence = operational_intelligence_service.format_chat_intelligence(
                    intelligence_bundle
                )
                if rendered_intelligence:
                    data_summary += f"\n\n{rendered_intelligence}\n"
            except Exception as intelligence_error:
                print(f"[OPERATIONAL INTELLIGENCE] skipped: {intelligence_error}")
                intelligence_bundle = {}

        # Simple metric/date questions use exact TimescaleDB rows as evidence,
        # never semantically similar historical windows or remediation playbooks.
        if question_intent in {'metric', 'compound'} and server_target in server_names:
            try:
                direct_metrics = [
                    metric for metric in (metrics_requested or [metric_target])
                    if metric in operational_intelligence_service.METRICS
                ]
                direct_start = absolute_start_datetime or start_date_filter or date_filter
                direct_end = absolute_end_datetime or end_date_filter
                if date_filter and not direct_end:
                    direct_end = date_filter + timedelta(days=1)
                intelligence_bundle['evidence_citations'] = (
                    operational_intelligence_service.build_direct_metric_citations(
                        server_target, direct_metrics, direct_start, direct_end
                    )
                )
            except Exception as direct_evidence_error:
                print(f"[DIRECT EVIDENCE] skipped: {direct_evidence_error}")
        
        # Check if data_summary is empty for intents that need it
        if question_intent == 'alerts' and not data_summary.strip():
            # For alerts: explicitly say no issues found
            return Response({
                'answer': f"No critical alerts or anomalies detected for {server_target if server_target in server_names else 'monitored servers'}.\n\nAll systems operating within normal parameters."
            })
        
        # Add Capacity Planning insights for recommendation/capacity queries
        # NOTE: Disabled for now - NmonCapacityInsights table structure needs update
        # if question_intent in ['recommendation', 'capacity']:
        #     try:
        #         # Query capacity insights for the specific server or all servers
        #         if server_target in ['Sampleserver1', 'Sampleserver2', 'Sampleserver3', 'Sampleserver4', 'Sampleserver5']:
        #             capacity_data = NmonCapacityInsights.objects.filter(hostname=server_target).first()
        #             if capacity_data:
        #                 data_summary += f"\n\n{'='*60}\n CAPACITY PLANNING - {server_target}\n{'='*60}\n\n"
        #                 data_summary += f"CPU Headroom: {capacity_data.cpu_headroom_pct:.1f}%\n"
        #                 data_summary += f"Memory Headroom: {capacity_data.memory_headroom_pct:.1f}%\n"
        #                 data_summary += f"Disk Headroom: {capacity_data.disk_headroom_pct:.1f}%\n"
        #                 data_summary += f"Network Headroom: {capacity_data.network_headroom_pct:.1f}%\n"
        #                 data_summary += f"Overall Risk Level: {capacity_data.risk_level}\n"
        #                 data_summary += f"Days Until Threshold: {capacity_data.days_until_threshold or 'N/A'}\n"
        #                 if capacity_data.recommendation:
        #                     data_summary += f"\nRecommendation: {capacity_data.recommendation}\n"
        #                 print(f"[Capacity] Added capacity planning data for {server_target}")
        #             else:
        #                 # Calculate capacity on the fly if not in database
        #                 print(f"[Capacity] No pre-calculated capacity data, using current metrics")
        #                 data_summary += f"\n\n{'='*60}\n CAPACITY ANALYSIS - {server_target}\n{'='*60}\n\n"
        #                 data_summary += f"Note: Based on current performance metrics above:\n"
        #                 data_summary += f"- CPU usage averaging {cpu_data.get('avg_cpu', 0):.1f}% suggests good headroom for growth\n" if 'cpu_data' in locals() else ""
        #                 data_summary += f"- Memory usage averaging {mem_data.get('avg_mem', 0):.1f}% indicates sufficient capacity\n" if 'mem_data' in locals() else ""
        #         else:
        #             # All servers capacity summary
        #             all_capacity = NmonCapacityInsights.objects.all()
        #             if all_capacity.exists():
        #                 data_summary += f"\n\n{'='*60}\n CAPACITY PLANNING - ALL SERVERS\n{'='*60}\n\n"
        #                 for cap in all_capacity:
        #                     data_summary += f"\n{cap.hostname}:\n"
        #                     data_summary += f"  CPU Headroom: {cap.cpu_headroom_pct:.1f}%, Memory: {cap.memory_headroom_pct:.1f}%\n"
        #                     data_summary += f"  Risk Level: {cap.risk_level}\n"
        #     except Exception as cap_error:
        #         print(f"[Capacity] Error fetching capacity data: {cap_error}")
        
        # NEW FLOW: Add individual date data for date ranges (SKIP for TREND queries)
        if individual_dates and len(individual_dates) > 0 and question_intent != 'trend':
            specific_server = server_target if server_target in server_names else None
            
            if specific_server:
                data_summary += f"\n\n**Date-by-Date Breakdown for {specific_server}**\n"
                
                for single_date in individual_dates:
                    date_display = single_date.strftime('%B %d, %Y')
                    data_summary += f"\n**{date_display}**\n"
                    
                    # CPU data for this specific date
                    cpu_daily = NmonCpuAnalytics.objects.filter(
                        hostname=specific_server,
                        time__gte=single_date,
                        time__lt=single_date + timedelta(days=1)
                    ).aggregate(
                        avg_cpu=Avg(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct')),
                        peak_cpu=Max(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct')),
                        saturation=Sum('cpu_saturation_events')
                    )
                    
                    # Memory data for this specific date
                    mem_daily = NmonMemoryAnalytics.objects.filter(
                        hostname=specific_server,
                        time__gte=single_date,
                        time__lt=single_date + timedelta(days=1)
                    ).aggregate(
                        avg_mem=Avg('avg_mem_used_pct'),
                        peak_mem=Max('max_mem_used_pct'),
                        pressure=Sum('memory_pressure_events')
                    )
                    
                    # Disk data for this specific date
                    disk_daily = NmonDiskAnalytics.objects.filter(
                        hostname=specific_server,
                        time__gte=single_date,
                        time__lt=single_date + timedelta(days=1)
                    ).aggregate(
                        avg_busy=Avg('avg_busy_pct'),
                        peak_busy=Max('max_busy_pct')
                    )
                    
                    # Network data for this specific date
                    net_daily = NmonNetworkAnalytics.objects.filter(
                        hostname=specific_server,
                        time__gte=single_date,
                        time__lt=single_date + timedelta(days=1)
                    ).aggregate(
                        avg_rx=Avg('avg_rx_kbs'),
                        avg_tx=Avg('avg_tx_kbs')
                    )
                    
                    # Add daily data to summary
                    if cpu_daily['avg_cpu']:
                        data_summary += f"CPU: Avg {cpu_daily['avg_cpu']:.1f}%, Peak {cpu_daily['peak_cpu']:.1f}%, Saturation {cpu_daily['saturation'] or 0}\n"
                    if mem_daily['avg_mem']:
                        data_summary += f"Memory: Avg {mem_daily['avg_mem']:.1f}%, Peak {mem_daily['peak_mem']:.1f}%, Pressure {mem_daily['pressure'] or 0}\n"
                    if disk_daily['avg_busy']:
                        data_summary += f"Disk: Avg Busy {disk_daily['avg_busy']:.1f}%, Peak {disk_daily['peak_busy']:.1f}%\n"
                    if net_daily['avg_rx']:
                        data_summary += f"Network: RX {net_daily['avg_rx']:.2f} KB/s, TX {net_daily['avg_tx']:.2f} KB/s\n"
                
                print(f"[Individual Dates] Added data for {len(individual_dates)} dates to data_summary")
        
        # Debug: Check if data_summary is empty
        print(f"[Data Summary Length] {len(data_summary)} characters")
        if len(data_summary) < 50:
            print(f"[WARNING] Data summary is very short or empty!")
            print(f"Data Summary Content: {data_summary}")
        
        # Generate response - Optimized prompt (system prompt handles rules, user msg has data only)
        prompt_messages = build_main_response_messages(question, data_summary, question_intent)

        # SPECIAL HANDLING FOR HEALTH SCORE - Call health score logic directly
        if question_intent == 'health':
            print(f"[HEALTH SCORE] Fetching health score for {server_target}")
            
            try:
                health_data = _calculate_health_score(server_target)
                
                if health_data is not None:
                    score = health_data['health_score']
                    health_status = health_data['status']
                    color = health_data['color']
                    breakdown = health_data['breakdown']
                    
                    data_date = health_data.get('data_date', 'latest available day')
                    
                    answer_text = f"""**Health Report - {server_target}**

**Overall Score:** {score}/100 ({health_status})

**Component Breakdown:**
- **CPU:** {breakdown['cpu']['score']}/100 (Usage: {breakdown['cpu']['usage']}%, Weight: {breakdown['cpu']['weight']})
- **Memory:** {breakdown['memory']['score']}/100 (Usage: {breakdown['memory']['usage']}%, Weight: {breakdown['memory']['weight']})
- **Disk:** {breakdown['disk']['score']}/100 (Usage: {breakdown['disk']['usage']}%, Weight: {breakdown['disk']['weight']})
- **Network:** {breakdown['network']['score']}/100 (Activity: {breakdown['network']['usage']} KB/s, Weight: {breakdown['network']['weight']})

**Interpretation:**
- **Green (75-100):** Healthy, no action needed
- **Yellow (50-74):** Warning, monitor closely
- **Red (0-49):** Critical, immediate attention required

Based on data from {data_date}."""
                    
                    response_data = {
                        'answer': answer_text,
                        'intent': 'health',
                        'hostname': server_target,
                        'health_data': health_data
                    }
                    # Cache the health score response (5 minutes)
                    cache.set(cache_key, response_data, timeout=300)
                    print(f"[CACHE SET] Cached health response for: {question[:50]}...")
                    return Response(response_data)
                else:
                    return Response({
                        'answer': f'Unable to fetch health score for {server_target}. Please ensure the server exists and has recent data.',
                        'intent': 'health',
                        'error': True
                    })
                    
            except Exception as e:
                print(f"[HEALTH SCORE ERROR] {e}")
                import traceback
                traceback.print_exc()
                return Response({
                    'answer': f'Error calculating health score: {str(e)}',
                    'intent': 'health',
                    'error': True
                })

        # SPECIAL HANDLING FOR PDF REPORT - Generate executive summary PDF
        if question_intent == 'pdf_report':
            print(f"[PDF REPORT] Generating executive summary for {server_target}")
            
            try:
                from pdf_report_service import NmonPDFReport
                
                conn = psycopg2.connect(
                    dbname="nmon_db",
                    user="MnsUser",
                    password="NMON2026",
                    host="localhost",
                    port="5432"
                )
                cursor = conn.cursor()
                
                # If server is 'all' or 'comparison', default to first available server
                report_server = server_target
                if report_server in ['all', 'comparison', 'general']:
                    if available_data['servers']:
                        report_server = available_data['servers'][0]
                    else:
                        cursor.close()
                        conn.close()
                        return Response({
                            'answer': 'No server data available for report generation.',
                            'intent': 'pdf_report',
                            'error': True
                        })
                
                # Get date range
                cursor.execute("""
                    SELECT MIN(DATE(time)) as min_date, MAX(DATE(time)) as max_date
                    FROM nmon_cpu_analytics
                    WHERE hostname = %s
                """, (report_server,))
                date_range_result = cursor.fetchone()
                
                if not date_range_result or not date_range_result[0]:
                    cursor.close()
                    conn.close()
                    return Response({
                        'answer': f'No data found for {report_server}.',
                        'intent': 'pdf_report',
                        'error': True
                    })
                
                min_date, max_date = date_range_result
                date_range_str = f"{min_date} to {max_date}"
                
                # Fetch metrics for the entire period
                # CPU
                cursor.execute("""
                    SELECT AVG(avg_user_pct + avg_sys_pct + avg_wait_pct) as avg_cpu,
                           MAX(avg_user_pct + avg_sys_pct + avg_wait_pct) as peak_cpu,
                           SUM(cpu_saturation_events) as cpu_events
                    FROM nmon_cpu_analytics
                    WHERE hostname = %s
                """, (report_server,))
                cpu_data = cursor.fetchone()
                
                # Memory
                cursor.execute("""
                    SELECT AVG(avg_mem_used_pct) as avg_mem,
                           MAX(max_mem_used_pct) as peak_mem,
                           SUM(memory_pressure_events) as mem_events
                    FROM nmon_memory_analytics
                    WHERE hostname = %s
                """, (report_server,))
                mem_data = cursor.fetchone()
                
                # Disk
                cursor.execute("""
                    SELECT AVG(avg_busy_pct) as avg_disk,
                           MAX(max_busy_pct) as peak_disk
                    FROM nmon_disk_analytics
                    WHERE hostname = %s
                """, (report_server,))
                disk_data = cursor.fetchone()
                
                # Network
                cursor.execute("""
                    SELECT AVG(avg_rx_kbs + avg_tx_kbs) as avg_net,
                           MAX(avg_rx_kbs + avg_tx_kbs) as peak_net
                    FROM nmon_network_analytics
                    WHERE hostname = %s
                """, (report_server,))
                net_data = cursor.fetchone()
                
                # Get trend data for charts (daily averages)
                # CPU trend
                cursor.execute("""
                    SELECT DATE(time) as date, 
                           AVG(avg_user_pct + avg_sys_pct + avg_wait_pct) as cpu_avg
                    FROM nmon_cpu_analytics
                    WHERE hostname = %s
                    GROUP BY DATE(time)
                    ORDER BY date
                """, (report_server,))
                cpu_trend_data = cursor.fetchall()
                
                # Memory trend
                cursor.execute("""
                    SELECT DATE(time) as date, 
                           AVG(avg_mem_used_pct) as mem_avg
                    FROM nmon_memory_analytics
                    WHERE hostname = %s
                    GROUP BY DATE(time)
                    ORDER BY date
                """, (report_server,))
                mem_trend_data = cursor.fetchall()
                
                # Disk trend
                cursor.execute("""
                    SELECT DATE(time) as date, 
                           AVG(avg_busy_pct) as disk_avg
                    FROM nmon_disk_analytics
                    WHERE hostname = %s
                    GROUP BY DATE(time)
                    ORDER BY date
                """, (report_server,))
                disk_trend_data = cursor.fetchall()
                
                # Network trend (RX + TX in MB/s)
                cursor.execute("""
                    SELECT DATE(time) as date, 
                           AVG((avg_rx_kbs + avg_tx_kbs) / 1024.0) as net_avg_mb
                    FROM nmon_network_analytics
                    WHERE hostname = %s
                    GROUP BY DATE(time)
                    ORDER BY date
                """, (report_server,))
                net_trend_data = cursor.fetchall()
                
                # Fetch anomalies (high CPU, memory, disk events)
                anomalies = []
                
                # CPU anomalies (usage > 80%)
                cursor.execute("""
                    SELECT time, avg_user_pct + avg_sys_pct + avg_wait_pct as cpu_total
                    FROM nmon_cpu_analytics
                    WHERE hostname = %s AND (avg_user_pct + avg_sys_pct + avg_wait_pct) > 80
                    ORDER BY cpu_total DESC
                    LIMIT 10
                """, (report_server,))
                for row in cursor.fetchall():
                    severity = 'Critical' if float(row[1]) > 90 else 'Warning'
                    anomalies.append({
                        'time': row[0].strftime('%Y-%m-%d %H:%M'),
                        'metric': 'CPU',
                        'value': float(row[1]),
                        'threshold': 80,
                        'severity': severity
                    })
                
                # Memory anomalies (usage > 75%)
                cursor.execute("""
                    SELECT time, max_mem_used_pct
                    FROM nmon_memory_analytics
                    WHERE hostname = %s AND max_mem_used_pct > 75
                    ORDER BY max_mem_used_pct DESC
                    LIMIT 10
                """, (report_server,))
                for row in cursor.fetchall():
                    severity = 'Critical' if float(row[1]) > 90 else 'Warning'
                    anomalies.append({
                        'time': row[0].strftime('%Y-%m-%d %H:%M'),
                        'metric': 'Memory',
                        'value': float(row[1]),
                        'threshold': 75,
                        'severity': severity
                    })
                
                # Disk anomalies (busy > 70%)
                cursor.execute("""
                    SELECT time, max_busy_pct
                    FROM nmon_disk_analytics
                    WHERE hostname = %s AND max_busy_pct > 70
                    ORDER BY max_busy_pct DESC
                    LIMIT 5
                """, (report_server,))
                for row in cursor.fetchall():
                    severity = 'Critical' if float(row[1]) > 90 else 'Warning'
                    anomalies.append({
                        'time': row[0].strftime('%Y-%m-%d %H:%M'),
                        'metric': 'Disk',
                        'value': float(row[1]),
                        'threshold': 70,
                        'severity': severity
                    })
                
                # Sort anomalies by severity (Critical first) then by value
                anomalies.sort(key=lambda x: (0 if x['severity'] == 'Critical' else 1, -x['value']))
                
                # Fetch daily summary data
                daily_breakdown = []
                cursor.execute("""
                    SELECT date, avg_cpu_utilization, avg_memory_used_pct,
                           total_disk_read_gb, total_disk_write_gb, utilization_category
                    FROM nmon_daily_summary
                    WHERE hostname = %s
                    ORDER BY date
                """, (report_server,))
                for row in cursor.fetchall():
                    daily_breakdown.append({
                        'date': str(row[0]),
                        'cpu_avg': float(row[1]),
                        'mem_avg': float(row[2]),
                        'disk_read_gb': float(row[3]),
                        'disk_write_gb': float(row[4]),
                        'category': row[5] or 'Low'
                    })
                
                cursor.close()
                conn.close()
                
                # Calculate health score
                cpu_avg = float(cpu_data[0] or 0)
                mem_avg = float(mem_data[0] or 0)
                disk_avg = float(disk_data[0] or 0)
                
                health_score = round(
                    (max(0, 100 - cpu_avg) * 0.30) + 
                    (max(0, 100 - mem_avg) * 0.30) + 
                    (max(0, 100 - disk_avg) * 0.20) +
                    (50 * 0.20)  # Network baseline
                )
                
                if health_score >= 75:
                    overall_health = 'Healthy'
                elif health_score >= 50:
                    overall_health = 'Warning'
                else:
                    overall_health = 'Critical'
                
                # Generate findings and recommendations
                key_findings = []
                recommendations = []
                
                if cpu_avg < 50:
                    key_findings.append(f"CPU usage averaging {cpu_avg:.1f}%, well within normal range")
                elif cpu_avg < 70:
                    key_findings.append(f"CPU usage at {cpu_avg:.1f}%, moderate utilization")
                    recommendations.append("Monitor CPU trends for potential capacity planning")
                else:
                    key_findings.append(f"HIGH CPU usage at {cpu_avg:.1f}%, requires attention")
                    recommendations.append("Investigate CPU-intensive processes and consider scaling")
                
                if mem_avg < 70:
                    key_findings.append(f"Memory utilization stable at {mem_avg:.1f}%")
                else:
                    key_findings.append(f"Memory usage at {mem_avg:.1f}%, approaching capacity")
                    recommendations.append("Consider memory upgrade if usage exceeds 80%")
                
                if disk_avg < 50:
                    key_findings.append(f"Disk I/O averaging {disk_avg:.1f}% busy, within normal range")
                else:
                    key_findings.append(f"Disk I/O at {disk_avg:.1f}% busy, elevated activity")
                    recommendations.append("Review disk-intensive operations and consider SSD upgrade")
                
                total_events = int(cpu_data[2] or 0) + int(mem_data[2] or 0)
                if total_events == 0:
                    key_findings.append("No critical saturation or pressure events detected")
                else:
                    key_findings.append(f"{int(cpu_data[2] or 0)} CPU saturation events, {int(mem_data[2] or 0)} memory pressure events")
                    recommendations.append("Review alert logs for root cause analysis")
                
                if len(anomalies) > 0:
                    key_findings.append(f"{len(anomalies)} performance anomalies detected during the period")
                
                # Generate PDF
                file_id = str(uuid.uuid4())
                pdf_filename = f"report_{report_server}_{file_id}.pdf"
                pdf_dir = os.path.join(os.path.dirname(__file__), '..', 'temp_exports')
                os.makedirs(pdf_dir, exist_ok=True)
                pdf_path = os.path.join(pdf_dir, pdf_filename)
                
                report = NmonPDFReport(pdf_path, f"Performance Report - {report_server}")
                
                # Page 1: Header + Executive Summary + Metrics Table
                report.add_header(report_server, date_range_str)
                
                report.add_executive_summary({
                    'overall_health': overall_health,
                    'health_score': health_score,
                    'key_findings': key_findings,
                    'recommendations': recommendations if recommendations else ['System operating normally, continue monitoring']
                })
                
                report.add_metrics_table({
                    'cpu': {
                        'average': cpu_avg,
                        'peak': float(cpu_data[1] or 0),
                        'status': 'Normal' if cpu_avg < 70 else 'Warning' if cpu_avg < 85 else 'Critical'
                    },
                    'memory': {
                        'average': mem_avg,
                        'peak': float(mem_data[1] or 0),
                        'status': 'Normal' if mem_avg < 70 else 'Warning' if mem_avg < 85 else 'Critical'
                    },
                    'disk': {
                        'average': disk_avg,
                        'peak': float(disk_data[1] or 0),
                        'status': 'Normal' if disk_avg < 50 else 'Warning' if disk_avg < 75 else 'Critical'
                    },
                    'network': {
                        'average': float(net_data[0] or 0),
                        'peak': float(net_data[1] or 0),
                        'status': 'Normal'
                    }
                }, "Performance Metrics Summary")
                
                # Add anomalies section
                report.add_anomaly_section(anomalies)
                
                # Page 2: Multi-metric overview chart + Individual trend charts
                report.add_page_break()
                
                # Build multi-metric chart data
                multi_metric_data = {}
                if cpu_trend_data:
                    multi_metric_data['CPU'] = {
                        'labels': [str(row[0]) for row in cpu_trend_data],
                        'values': [float(row[1]) for row in cpu_trend_data]
                    }
                if mem_trend_data:
                    multi_metric_data['Memory'] = {
                        'labels': [str(row[0]) for row in mem_trend_data],
                        'values': [float(row[1]) for row in mem_trend_data]
                    }
                if disk_trend_data:
                    multi_metric_data['Disk'] = {
                        'labels': [str(row[0]) for row in disk_trend_data],
                        'values': [float(row[1]) for row in disk_trend_data]
                    }
                
                if multi_metric_data:
                    report.add_multi_metric_chart(multi_metric_data, "All Metrics Overview")
                
                # Individual trend charts
                if cpu_trend_data:
                    report.add_chart_from_data({
                        'labels': [str(row[0]) for row in cpu_trend_data],
                        'values': [float(row[1]) for row in cpu_trend_data],
                        'y_label': 'CPU %'
                    }, "CPU Usage Trend")
                
                if mem_trend_data:
                    report.add_chart_from_data({
                        'labels': [str(row[0]) for row in mem_trend_data],
                        'values': [float(row[1]) for row in mem_trend_data],
                        'y_label': 'Memory %'
                    }, "Memory Usage Trend")
                
                if disk_trend_data:
                    report.add_chart_from_data({
                        'labels': [str(row[0]) for row in disk_trend_data],
                        'values': [float(row[1]) for row in disk_trend_data],
                        'y_label': 'Disk Busy %'
                    }, "Disk I/O Trend")
                
                if net_trend_data:
                    report.add_chart_from_data({
                        'labels': [str(row[0]) for row in net_trend_data],
                        'values': [float(row[1]) for row in net_trend_data],
                        'y_label': 'Network MB/s'
                    }, "Network Throughput Trend")
                
                # Page 3: Daily breakdown table
                if daily_breakdown:
                    report.add_page_break()
                    report.add_daily_breakdown_table(daily_breakdown)
                
                report.add_footer_note(f"Generated by NMON Performance Monitoring System on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                
                report.build()
                
                # Return download link
                download_url = f"/api/export/download/{file_id}/"
                
                # Count pages for summary
                page_count = 2
                if daily_breakdown:
                    page_count = 3
                
                return Response({
                    'answer': f"""**PDF Performance Report** generated for **{report_server}**

**Report Contents ({page_count} pages):**
- Executive Summary with health score ({health_score}/100 - {overall_health})
- Performance metrics table (CPU, Memory, Disk, Network)
- {len(anomalies)} anomalies detected and listed
- All metrics overview chart
- Individual CPU, Memory, Disk, Network trend charts
{'- Daily performance breakdown table' if daily_breakdown else ''}

**Period:** {date_range_str}

Click the download button below to get your report.""",
                    'intent': 'pdf_report',
                    'download_url': download_url,
                    'file_type': 'pdf',
                    'filename': pdf_filename
                })
                
            except Exception as e:
                print(f"[PDF REPORT ERROR] {e}")
                import traceback
                traceback.print_exc()
                return Response({
                    'answer': f'Error generating PDF report: {str(e)}',
                    'intent': 'pdf_report',
                    'error': True
                })

        # SPECIAL HANDLING FOR TIME COMPARISON - Today vs Yesterday / Week-over-Week
        if question_intent == 'time_comparison':
            print(f"[TIME COMPARISON] Generating period comparison for {server_target}")
            
            try:
                conn = psycopg2.connect(
                    dbname="nmon_db",
                    user="MnsUser",
                    password="NMON2026",
                    host="localhost",
                    port="5432"
                )
                cursor = conn.cursor()
                
                # Check for specific date comparison pattern (e.g., "may1 vs may5", "compare jan 3 and jan 7")
                _MONTH_RX_CMP = (r'(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|'
                                 r'jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)')
                _MONTH_MAP_CMP = {
                    'jan': 1, 'january': 1, 'feb': 2, 'february': 2, 'mar': 3, 'march': 3,
                    'apr': 4, 'april': 4, 'may': 5, 'jun': 6, 'june': 6, 'jul': 7, 'july': 7,
                    'aug': 8, 'august': 8, 'sep': 9, 'sept': 9, 'september': 9,
                    'oct': 10, 'october': 10, 'nov': 11, 'november': 11, 'dec': 12, 'december': 12,
                }
                _cmp_year = (available_data['start_date'].year
                             if available_data.get('start_date') else timezone.now().year)
                date_comparison_match = re.search(
                    r'(?:compare|vs)?\s*' + _MONTH_RX_CMP + r'\s*(\d{1,2})\s+(?:vs|and)\s+' + _MONTH_RX_CMP + r'\s*(\d{1,2})',
                    question_lower
                )
                if not date_comparison_match:
                    date_comparison_match = re.search(
                        _MONTH_RX_CMP + r'\s*(\d{1,2})\s+vs\s+' + _MONTH_RX_CMP + r'\s*(\d{1,2})',
                        question_lower
                    )

                if date_comparison_match:
                    # Specific date comparison (groups: month_a, day_a, month_b, day_b)
                    month1 = _MONTH_MAP_CMP.get(date_comparison_match.group(1).lower())
                    day1 = int(date_comparison_match.group(2))
                    month2 = _MONTH_MAP_CMP.get(date_comparison_match.group(3).lower())
                    day2 = int(date_comparison_match.group(4))

                    # Validate days
                    if not (month1 and month2 and 1 <= day1 <= 31 and 1 <= day2 <= 31):
                        cursor.close()
                        conn.close()
                        return Response({
                            'answer': f'Invalid dates. Days must be between 1 and 31.',
                            'intent': 'time_comparison',
                            'error': True
                        })

                    from datetime import date
                    d1 = date(_cmp_year, month1, day1)
                    d2 = date(_cmp_year, month2, day2)
                    # "current" = later date, "previous" = earlier date
                    later, earlier = (d1, d2) if d1 >= d2 else (d2, d1)
                    current_period_start = current_period_end = later
                    previous_period_start = previous_period_end = earlier
                    period_label_current = f"{later.strftime('%B')} {later.day}, {later.year}"
                    period_label_previous = f"{earlier.strftime('%B')} {earlier.day}, {earlier.year}"
                    comparison_type = f"{period_label_previous} vs {period_label_current}"

                    print(f"[TIME COMPARISON] Specific dates: {period_label_previous} vs {period_label_current}")

                    
                else:
                    # Determine comparison type - weekly or daily
                    is_weekly = any(phrase in question_lower for phrase in ['week-over-week', 'week over week', 'this week vs last week', 'last week vs this week', 'weekly'])
                    
                    # Get latest 2 days or 2 weeks of data
                    cursor.execute("""
                        SELECT DISTINCT DATE(time) as date
                        FROM nmon_cpu_analytics
                        WHERE hostname = %s
                        ORDER BY date DESC
                        LIMIT %s
                    """, (server_target, 14 if is_weekly else 2))
                    
                    dates = [row[0] for row in cursor.fetchall()]
                    
                    if len(dates) < (14 if is_weekly else 2):
                        cursor.close()
                        conn.close()
                        return Response({
                            'answer': f'Insufficient data for time comparison. Need at least {14 if is_weekly else 2} days of data for {server_target}.',
                            'intent': 'time_comparison',
                            'error': True
                        })
                    
                    if is_weekly:
                        # Week-over-week: Last 7 days vs previous 7 days
                        current_period_start = dates[6]
                        current_period_end = dates[0]
                        previous_period_start = dates[13]
                        previous_period_end = dates[7]
                        period_label_current = f"{current_period_start} to {current_period_end}"
                        period_label_previous = f"{previous_period_start} to {previous_period_end}"
                        comparison_type = "Week-over-Week"
                    else:
                        # Daily: Today vs Yesterday
                        current_period_start = current_period_end = dates[0]
                        previous_period_start = previous_period_end = dates[1]
                        period_label_current = str(dates[0])
                        period_label_previous = str(dates[1])
                        comparison_type = "Day-over-Day"
                    
                    print(f"[TIME COMPARISON] Current: {period_label_current}, Previous: {period_label_previous}")
                
                # Fetch metrics for both periods
                def get_period_metrics(start_date, end_date):
                    # CPU
                    cursor.execute("""
                        SELECT AVG(avg_user_pct + avg_sys_pct + avg_wait_pct) as avg_cpu,
                               MAX(avg_user_pct + avg_sys_pct + avg_wait_pct) as peak_cpu
                        FROM nmon_cpu_analytics
                        WHERE hostname = %s AND DATE(time) >= %s AND DATE(time) <= %s
                    """, (server_target, start_date, end_date))
                    cpu_data = cursor.fetchone()
                    
                    # Memory
                    cursor.execute("""
                        SELECT AVG(avg_mem_used_pct) as avg_mem,
                               MAX(max_mem_used_pct) as peak_mem
                        FROM nmon_memory_analytics
                        WHERE hostname = %s AND DATE(time) >= %s AND DATE(time) <= %s
                    """, (server_target, start_date, end_date))
                    mem_data = cursor.fetchone()
                    
                    # Disk
                    cursor.execute("""
                        SELECT AVG(avg_busy_pct) as avg_disk,
                               AVG(avg_read_kbs) / 1024.0 as avg_read,
                               AVG(avg_write_kbs) / 1024.0 as avg_write
                        FROM nmon_disk_analytics
                        WHERE hostname = %s AND DATE(time) >= %s AND DATE(time) <= %s
                    """, (server_target, start_date, end_date))
                    disk_data = cursor.fetchone()
                    
                    # Network
                    cursor.execute("""
                        SELECT AVG(avg_rx_kbs) as avg_rx,
                               AVG(avg_tx_kbs) as avg_tx
                        FROM nmon_network_analytics
                        WHERE hostname = %s AND DATE(time) >= %s AND DATE(time) <= %s
                    """, (server_target, start_date, end_date))
                    net_data = cursor.fetchone()
                    
                    return {
                        'cpu_avg': float(cpu_data[0] or 0),
                        'cpu_peak': float(cpu_data[1] or 0),
                        'mem_avg': float(mem_data[0] or 0),
                        'mem_peak': float(mem_data[1] or 0),
                        'disk_avg': float(disk_data[0] or 0),
                        'disk_read': float(disk_data[1] or 0),
                        'disk_write': float(disk_data[2] or 0),
                        'net_rx': float(net_data[0] or 0),
                        'net_tx': float(net_data[1] or 0)
                    }
                
                current_metrics = get_period_metrics(current_period_start, current_period_end)
                previous_metrics = get_period_metrics(previous_period_start, previous_period_end)
                
                cursor.close()
                conn.close()
                
                # Calculate percentage changes
                def calc_change(current, previous):
                    if previous == 0:
                        return 0 if current == 0 else 100
                    return ((current - previous) / previous) * 100
                
                def format_change(value, reverse=False):
                    """Format change with color indicator. reverse=True for metrics where lower is better"""
                    if abs(value) < 0.05:
                        # Treat near-zero changes as no change (handles floating point precision)
                        return "-> 0.0%", "gray"
                    if value > 0:
                        symbol = "^"
                        color = "green" if reverse else "red"
                    else:
                        symbol = "v"
                        color = "red" if reverse else "green"
                    return f"{symbol} {abs(value):.1f}%", color
                
                changes = {
                    'cpu_avg': calc_change(current_metrics['cpu_avg'], previous_metrics['cpu_avg']),
                    'cpu_peak': calc_change(current_metrics['cpu_peak'], previous_metrics['cpu_peak']),
                    'mem_avg': calc_change(current_metrics['mem_avg'], previous_metrics['mem_avg']),
                    'mem_peak': calc_change(current_metrics['mem_peak'], previous_metrics['mem_peak']),
                    'disk_avg': calc_change(current_metrics['disk_avg'], previous_metrics['disk_avg']),
                    'disk_read': calc_change(current_metrics['disk_read'], previous_metrics['disk_read']),
                    'disk_write': calc_change(current_metrics['disk_write'], previous_metrics['disk_write']),
                    'net_rx': calc_change(current_metrics['net_rx'], previous_metrics['net_rx']),
                    'net_tx': calc_change(current_metrics['net_tx'], previous_metrics['net_tx'])
                }
                
                # Format response (comparison_type is already set above based on the query type)
                answer_text = f"""**{comparison_type} Performance Comparison for {server_target}**

**Current Period:** {period_label_current}
**Previous Period:** {period_label_previous}

**CPU Usage:**
- Average: {current_metrics['cpu_avg']:.1f}% (was {previous_metrics['cpu_avg']:.1f}%) - {format_change(changes['cpu_avg'], True)[0]}
- Peak: {current_metrics['cpu_peak']:.1f}% (was {previous_metrics['cpu_peak']:.1f}%) - {format_change(changes['cpu_peak'], True)[0]}

**Memory Usage:**
- Average: {current_metrics['mem_avg']:.1f}% (was {previous_metrics['mem_avg']:.1f}%) - {format_change(changes['mem_avg'], True)[0]}
- Peak: {current_metrics['mem_peak']:.1f}% (was {previous_metrics['mem_peak']:.1f}%) - {format_change(changes['mem_peak'], True)[0]}

**Disk Activity:**
- Busy: {current_metrics['disk_avg']:.1f}% (was {previous_metrics['disk_avg']:.1f}%) - {format_change(changes['disk_avg'], True)[0]}
- Read: {current_metrics['disk_read']:.1f} MB (was {previous_metrics['disk_read']:.1f} MB) - {format_change(changes['disk_read'])[0]}
- Write: {current_metrics['disk_write']:.1f} MB (was {previous_metrics['disk_write']:.1f} MB) - {format_change(changes['disk_write'])[0]}

**Network Activity:**
- RX: {current_metrics['net_rx']:.1f} KB/s (was {previous_metrics['net_rx']:.1f} KB/s) - {format_change(changes['net_rx'])[0]}
- TX: {current_metrics['net_tx']:.1f} KB/s (was {previous_metrics['net_tx']:.1f} KB/s) - {format_change(changes['net_tx'])[0]}

**Legend:**  ^ Increased  v Decreased  -> No change
(For CPU/Memory: v is better, for Disk/Network: depends on workload)"""
                
                return Response({
                    'answer': answer_text,
                    'intent': 'time_comparison',
                    'comparison_data': {
                        'type': comparison_type,
                        'current_period': period_label_current,
                        'previous_period': period_label_previous,
                        'current_metrics': current_metrics,
                        'previous_metrics': previous_metrics,
                        'changes': changes
                    }
                })
                
            except Exception as e:
                print(f"[TIME COMPARISON ERROR] {e}")
                import traceback
                traceback.print_exc()
                return Response({
                    'answer': f'Error generating time comparison: {str(e)}',
                    'intent': 'time_comparison',
                    'error': True
                })

        # SPECIAL HANDLING FOR CSV EXPORT - Generate CSV file and return download link
        if question_intent == 'csv_data':
            print(f"[CSV EXPORT] Generating CSV file for download")
            
            try:
                # Generate unique file ID
                file_id = str(uuid.uuid4())
                
                # Prepare data for CSV export based on selected metrics
                csv_data = []
                
                # Determine which metrics to export (use metrics_requested or default to all)
                export_metrics = metrics_requested if len(metrics_requested) > 0 else ['cpu', 'memory', 'disk', 'network']
                print(f"[CSV EXPORT] Exporting metrics: {export_metrics}")
                
                # Priority 1: Use absolute datetime range (jan4 2pm to jan5 6am)
                if absolute_start_datetime and absolute_end_datetime:
                    csv_start_date = absolute_start_datetime
                    csv_end_date = absolute_end_datetime
                    date_range_display = f"{absolute_start_datetime.strftime('%Y-%m-%d %H:%M')} to {absolute_end_datetime.strftime('%Y-%m-%d %H:%M')}"
                    print(f"[CSV EXPORT] Using absolute datetime range: {date_range_display}")
                
                # Priority 2: Use date range with hourly filters (jan 5 from 10am to 2pm)
                elif start_date_filter and end_date_filter:
                    # If hourly filters exist, apply them to the date range
                    if start_hour is not None and end_hour is not None:
                        csv_start_date = start_date_filter.replace(hour=start_hour, minute=0, second=0)
                        csv_end_date = end_date_filter.replace(hour=end_hour, minute=59, second=59)
                        date_range_display = f"{csv_start_date.strftime('%Y-%m-%d %H:%M')} to {csv_end_date.strftime('%Y-%m-%d %H:%M')}"
                        print(f"[CSV EXPORT] Using date range with hourly filters: {date_range_display}")
                    else:
                        # Full day range
                        csv_start_date = start_date_filter
                        csv_end_date = end_date_filter
                        date_range_display = f"{start_date_filter.strftime('%Y-%m-%d')} to {end_date_filter.strftime('%Y-%m-%d')}"
                        print(f"[CSV EXPORT] Using full day range: {date_range_display}")
                
                # Priority 3: Use single date with hourly filters
                elif date_filter:
                    if start_hour is not None and end_hour is not None:
                        csv_start_date = date_filter.replace(hour=start_hour, minute=0, second=0)
                        csv_end_date = date_filter.replace(hour=end_hour, minute=59, second=59)
                        date_range_display = f"{csv_start_date.strftime('%Y-%m-%d %H:%M')} to {csv_end_date.strftime('%Y-%m-%d %H:%M')}"
                        print(f"[CSV EXPORT] Using single date with hourly filters: {date_range_display}")
                    else:
                        # Full day
                        csv_start_date = date_filter
                        csv_end_date = date_filter.replace(hour=23, minute=59, second=59)
                        date_range_display = date_filter.strftime('%Y-%m-%d')
                        print(f"[CSV EXPORT] Using single full day: {date_range_display}")
                
                # Priority 4: Default to last 7 days if no date filter specified
                else:
                    csv_end_date = timezone.now()
                    csv_start_date = csv_end_date - timedelta(days=7)
                    date_range_display = f"{csv_start_date.strftime('%Y-%m-%d')} to {csv_end_date.strftime('%Y-%m-%d')}"
                    print(f"[CSV EXPORT] Using default last 7 days: {date_range_display}")
                
                # Collect data for each metric
                for metric in export_metrics:
                    if metric == 'cpu':
                        cpu_records = NmonCpuAnalytics.objects.filter(
                            hostname=server_target,
                            time__gte=csv_start_date,
                            time__lte=csv_end_date
                        ).order_by('time').values(
                            'time', 'hostname', 'avg_user_pct', 'avg_sys_pct', 
                            'avg_wait_pct', 'avg_idle_pct', 'cpu_saturation_events'
                        )[:50000]  # Hard limit
                        
                        for record in cpu_records:
                            csv_data.append({
                                'timestamp': record['time'],
                                'server': record['hostname'],
                                'metric_type': 'CPU',
                                'cpu_user': record['avg_user_pct'],
                                'cpu_sys': record['avg_sys_pct'],
                                'cpu_wait': record['avg_wait_pct'],
                                'cpu_idle': record['avg_idle_pct'],
                                'cpu_saturation_events': record['cpu_saturation_events'],
                                'memory_used': '',
                                'memory_free': '',
                                'disk_read': '',
                                'disk_write': '',
                                'network_in': '',
                                'network_out': ''
                            })
                    
                    if metric == 'memory':
                        mem_records = NmonMemoryAnalytics.objects.filter(
                            hostname=server_target,
                            time__gte=csv_start_date,
                            time__lte=csv_end_date
                        ).order_by('time').values(
                            'time', 'hostname', 'avg_mem_used_pct', 'avg_mem_free_mb'
                        )[:50000]
                        
                        for record in mem_records:
                            csv_data.append({
                                'timestamp': record['time'],
                                'server': record['hostname'],
                                'metric_type': 'Memory',
                                'cpu_user': '',
                                'cpu_sys': '',
                                'cpu_wait': '',
                                'cpu_idle': '',
                                'cpu_saturation_events': '',
                                'memory_used': record['avg_mem_used_pct'],
                                'memory_free': record['avg_mem_free_mb'],
                                'disk_read': '',
                                'disk_write': '',
                                'network_in': '',
                                'network_out': ''
                            })
                    
                    if metric == 'disk':
                        disk_records = NmonDiskAnalytics.objects.filter(
                            hostname=server_target,
                            time__gte=csv_start_date,
                            time__lte=csv_end_date
                        ).order_by('time').values(
                            'time', 'hostname', 'disk_name', 'total_read_mb', 'total_write_mb'
                        )[:50000]
                        
                        for record in disk_records:
                            csv_data.append({
                                'timestamp': record['time'],
                                'server': record['hostname'],
                                'metric_type': f"Disk ({record['disk_name']})",
                                'cpu_user': '',
                                'cpu_sys': '',
                                'cpu_wait': '',
                                'cpu_idle': '',
                                'cpu_saturation_events': '',
                                'memory_used': '',
                                'memory_free': '',
                                'disk_read': record['total_read_mb'],
                                'disk_write': record['total_write_mb'],
                                'network_in': '',
                                'network_out': ''
                            })
                    
                    if metric == 'network':
                        net_records = NmonNetworkAnalytics.objects.filter(
                            hostname=server_target,
                            time__gte=csv_start_date,
                            time__lte=csv_end_date
                        ).order_by('time').values(
                            'time', 'hostname', 'interface', 'avg_rx_kbs', 'avg_tx_kbs'
                        )[:50000]
                        
                        for record in net_records:
                            csv_data.append({
                                'timestamp': record['time'],
                                'server': record['hostname'],
                                'metric_type': f"Network ({record['interface']})",
                                'cpu_user': '',
                                'cpu_sys': '',
                                'cpu_wait': '',
                                'cpu_idle': '',
                                'cpu_saturation_events': '',
                                'memory_used': '',
                                'memory_free': '',
                                'disk_read': '',
                                'disk_write': '',
                                'network_in': float(record['avg_rx_kbs']) / 1024,  # Convert KB/s to MB/s
                                'network_out': float(record['avg_tx_kbs']) / 1024  # Convert KB/s to MB/s
                            })
                
                # Check row count and warn if needed
                row_count = len(csv_data)
                warning_msg = ""
                if row_count > 10000:
                    warning_msg = f"\nWARNING: Large dataset: {row_count} rows. Download may take a moment."
                if row_count >= 50000:
                    warning_msg = f"\nWARNING: Dataset truncated to 50,000 rows (limit reached)."
                
                # Create DataFrame and save to CSV
                df = pd.DataFrame(csv_data)
                
                # Determine actual date range from the data
                if row_count > 0 and 'timestamp' in df.columns:
                    actual_start = df['timestamp'].min()
                    actual_end = df['timestamp'].max()
                    
                    # Check if we need to show hours (same day but different hours, or explicit hour request)
                    if actual_start.date() == actual_end.date() and (start_hour is not None or end_hour is not None or absolute_start_datetime):
                        # Show with hours for same-day hourly queries
                        actual_date_display = f"{actual_start.strftime('%Y-%m-%d %H:%M')} to {actual_end.strftime('%H:%M')}"
                    elif actual_start.date() != actual_end.date() and (start_hour is not None or end_hour is not None or absolute_start_datetime):
                        # Show full datetime for multi-day hourly queries
                        actual_date_display = f"{actual_start.strftime('%Y-%m-%d %H:%M')} to {actual_end.strftime('%Y-%m-%d %H:%M')}"
                    else:
                        # Show dates only for full-day queries
                        actual_date_display = f"{actual_start.strftime('%Y-%m-%d')} to {actual_end.strftime('%Y-%m-%d')}"
                    
                    # Add note if actual range differs from requested
                    if actual_date_display != date_range_display:
                        warning_msg += f"\nNote: Data available for {actual_date_display} (requested: {date_range_display})"
                        date_range_display = actual_date_display
                
                # Save to temp directory
                csv_dir = os.path.join(os.path.dirname(__file__), '..', 'temp_exports')
                os.makedirs(csv_dir, exist_ok=True)
                
                csv_filename = f"{file_id}.csv"
                csv_filepath = os.path.join(csv_dir, csv_filename)
                
                df.to_csv(csv_filepath, index=False)
                
                # Create download URL
                download_url = f"/api/export/download/{file_id}"
                
                # Format response message
                llm_answer = f"""**CSV Export Ready**

Your data export has been prepared successfully!

**Export Details:**
- Server: {server_target}
- Metrics: {', '.join(export_metrics)}
- Date Range: {date_range_display}
- Total Rows: {row_count:,}{warning_msg}

Note: Download link expires in 1 hour. Click the button below to download."""
                
                # Return CSV export response
                response_data = {
                    'answer': llm_answer,
                    'intent': 'csv_data',
                    'server': server_target,
                    'metrics': export_metrics,
                    'date_range': date_range_display,
                    'download_url': download_url,
                    'file_id': file_id,
                    'row_count': row_count
                }
                
                return Response(response_data, status=status.HTTP_200_OK)
                
            except Exception as csv_error:
                print(f"[CSV EXPORT] Error generating CSV: {csv_error}")
                return Response({
                    'answer': f"[X] **CSV Export Failed**\n\nError: {str(csv_error)}\n\nPlease try again or contact support.",
                    'intent': 'csv_data',
                    'error': str(csv_error)
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        # Adjust num_predict based on question intent
        if question_intent == 'full_analysis':
            num_predict = 600  # Comprehensive analysis needs more tokens
        elif question_intent in ['troubleshooting', 'recommendation', 'root_cause', 'compound']:
            num_predict = 400  # Compound queries need more tokens for data + recommendations
        elif question_intent == 'comparison':
            num_predict = 800  # Comparison needs enough tokens for all rankings
        else:
            num_predict = 150  # Simple queries stay concise
        
        # SPECIAL HANDLING: For COMPARISON, TREND, ALERTS, METRIC, and FULL_ANALYSIS queries, skip LLM and use data_summary directly
        # The data is already formatted correctly, LLM just messes them up
        if question_intent == 'root_cause':
            print(f"[ROOT CAUSE] Building deterministic correlation and lead/lag RCA")
            llm_answer = operational_intelligence_service.format_root_cause_answer(
                server_target, intelligence_bundle, metrics_requested, question
            )
        elif question_intent == 'historical_search':
            print(f"[HISTORICAL SEARCH] Building deterministic matching-window response")
            llm_answer = operational_intelligence_service.format_historical_search_answer(
                server_target, intelligence_bundle
            )
        elif question_intent == 'forecast':
            print(f"[FORECAST] Building deterministic capacity projection")
            llm_answer = operational_intelligence_service.format_forecast_answer(
                server_target, intelligence_bundle
            )
        elif question_intent == 'baseline':
            print(f"[BASELINE] Building deterministic time-aware comparison")
            llm_answer = operational_intelligence_service.format_baseline_answer(
                server_target, intelligence_bundle
            )
        elif question_intent == 'recurrence':
            print(f"[RECURRENCE] Building deterministic recurrence summary")
            llm_answer = operational_intelligence_service.format_recurrence_answer(
                server_target, intelligence_bundle
            )
        elif question_intent == 'episodes':
            print(f"[EPISODES] Building deterministic incident episode summary")
            llm_answer = operational_intelligence_service.format_episode_answer(
                server_target, intelligence_bundle
            )
        elif question_intent == 'comparison':
            print(f"[COMPARISON] Skipping LLM - using data_summary directly")
            llm_answer = data_summary.strip() if data_summary.strip() else "Comparison data not available."
        elif question_intent == 'alerts':
            print(f"[ALERTS] Skipping LLM - using data_summary directly") 
            # For alerts, present the anomalies and issues found
            llm_answer = data_summary.strip() if data_summary.strip() else "No critical alerts or anomalies detected. All systems operating within normal parameters."
        elif question_intent == 'trend':
            print(f"[TREND] Skipping LLM - using data_summary directly with graph")
            llm_answer = data_summary.strip() if data_summary.strip() else "Trend data prepared for visualization."
            # Add trend forecast if specific server
            if server_target in server_names:
                # Honor any date range the user specified so the forecast window matches the request
                trend_start, trend_end = None, None
                if absolute_start_datetime and absolute_end_datetime:
                    trend_start, trend_end = absolute_start_datetime, absolute_end_datetime
                elif start_date_filter and end_date_filter:
                    trend_start, trend_end = start_date_filter, end_date_filter
                elif date_filter:
                    trend_start = date_filter
                    trend_end = date_filter + timedelta(days=1) - timedelta(seconds=1)
                trends = calculate_trend_forecast(server_target, start_date=trend_start, end_date=trend_end)
                trend_text = format_trend_forecast(trends, metrics_filter=metrics_requested if metrics_requested else None)
                if trend_text:
                    llm_answer += f"\n{trend_text}"

                # ---- Seasonality-aware forecast (numpy/scipy) ----
                # Adds capacity ETA + confidence intervals for "when will X hit
                # 90%?" style questions. Uses the full history (not the windowed
                # view) so the projection is statistically meaningful.
                try:
                    fc_metrics = metrics_requested if metrics_requested else ['cpu', 'memory', 'disk']
                    fc_section = ""
                    for fm in fc_metrics:
                        key = statistical_anomaly_service.normalize_metric(fm) or fm
                        fc = forecast_service.forecast_metric(server_target, key, horizon_hours=24 * 14)
                        rendered = forecast_service.format_forecast(server_target, key, fc)
                        if rendered:
                            fc_section += "\n" + rendered + "\n"
                    if fc_section:
                        llm_answer += "\n" + fc_section
                except Exception as _fc_exc:
                    print(f"[FORECAST] skipped: {_fc_exc}")
            # AI Insight on every trend answer (healthy included)
            insight = get_ai_insight(llm_answer, 'trend', server_target, request_id)
            if insight:
                llm_answer += f"\n\n**AI Insight:** {insight}"
        elif question_intent == 'metric':
            print(f"[METRIC] Skipping LLM - using data_summary directly (numbers only)")
            llm_answer = data_summary.strip() if data_summary.strip() else "Metric data not available."
            # AI Insight on every metric answer (healthy included)
            insight = get_ai_insight(llm_answer, 'metric', server_target, request_id)
            if insight:
                llm_answer += f"\n\n**AI Insight:** {insight}"
        elif question_intent == 'full_analysis':
            print(f"[FULL_ANALYSIS] Skipping LLM - using comprehensive data_summary with all metrics")
            
            if not data_summary.strip():
                llm_answer = "Analysis data not available for the requested server."
            else:
                import re as _re
                _ds = data_summary.strip()
                
                llm_answer = f"**Server Performance Analysis**\n\n{_ds}\n\n"
                
                # Add Key Observations section
                observations = []
                
                # CPU observations
                cpu_match = _re.search(r'average cpu usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                peak_cpu_match = _re.search(r'peak cpu usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                sat_match = _re.search(r'cpu saturation events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                cpu_val = float(cpu_match.group(1)) if cpu_match else None
                peak_cpu = float(peak_cpu_match.group(1)) if peak_cpu_match else None
                sat_count = int(sat_match.group(1)) if sat_match else 0
                
                if cpu_val is not None:
                    if cpu_val > 80:
                        observations.append(f"CPU is critically high at {cpu_val:.1f}% average  -  immediate investigation needed. Identify top processes and decompose %user vs %system vs %iowait")
                    elif cpu_val > 60:
                        observations.append(f"CPU usage elevated at {cpu_val:.1f}%  -  monitor closely and review peak-hour workloads")
                    elif sat_count > 500:
                        observations.append(f"CPU average is healthy ({cpu_val:.1f}%) but {sat_count} saturation events indicate frequent burst spikes to {peak_cpu:.0f}%. This is scheduling contention, not sustained load - identify the processes active during spikes" if peak_cpu else f"CPU average healthy ({cpu_val:.1f}%) but {sat_count} saturation events indicate burst contention")
                    elif sat_count > 100:
                        observations.append(f"CPU average is healthy ({cpu_val:.1f}%) but {sat_count} saturation events suggest intermittent spikes to {peak_cpu:.0f}%. Monitor trend and correlate with scheduled tasks" if peak_cpu else f"CPU average healthy ({cpu_val:.1f}%) but {sat_count} saturation events detected")
                    else:
                        observations.append(f"CPU operating normally at {cpu_val:.1f}% average  -  no action needed")
                
                # Memory observations
                mem_match = _re.search(r'average memory usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                peak_mem_match = _re.search(r'peak memory usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                pressure_match = _re.search(r'memory pressure events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                mem_val = float(mem_match.group(1)) if mem_match else None
                peak_mem = float(peak_mem_match.group(1)) if peak_mem_match else None
                pressure_count = int(pressure_match.group(1)) if pressure_match else 0
                
                if mem_val is not None:
                    peak_str = f" (peak {peak_mem:.1f}%)" if peak_mem else ""
                    if mem_val > 80:
                        observations.append(f"Memory critically high at {mem_val:.1f}%{peak_str}  -  risk of OOM kills. Investigate top consumers and check for memory leaks")
                    elif mem_val > 60:
                        observations.append(f"Memory usage elevated at {mem_val:.1f}%{peak_str}  -  track growth trend and set alert at 80%")
                    elif pressure_count > 0:
                        observations.append(f"Memory average is low ({mem_val:.1f}%{peak_str}) but {pressure_count} pressure events detected  -  likely brief allocation spikes, not a sustained issue")
                    else:
                        observations.append(f"Memory healthy at {mem_val:.1f}%{peak_str} with ample headroom  -  do not add memory")
                
                # Disk observations
                disk_match = _re.search(r'average disk busy[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                peak_disk_match = _re.search(r'peak disk busy[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                disk_high_match = _re.search(r'disk high utilization events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                disk_val = float(disk_match.group(1)) if disk_match else None
                peak_disk = float(peak_disk_match.group(1)) if peak_disk_match else None
                disk_events = int(disk_high_match.group(1)) if disk_high_match else 0
                
                if disk_val is not None:
                    peak_str = f" (peak {peak_disk:.1f}%)" if peak_disk else ""
                    if disk_val > 70:
                        observations.append(f"Disk I/O is a bottleneck at {disk_val:.1f}%{peak_str} busy  -  investigate I/O-heavy processes and storage latency")
                    elif disk_val > 40:
                        observations.append(f"Disk moderately active at {disk_val:.1f}%{peak_str} with {disk_events} high utilization events  -  monitor await times")
                    elif disk_events > 0:
                        observations.append(f"Disk average low ({disk_val:.1f}%{peak_str}) but {disk_events} high utilization events  -  likely brief bursts, not a concern")
                    else:
                        observations.append(f"Disk I/O quiet and stable at {disk_val:.1f}%{peak_str}  -  do not tune disk")
                
                # Network observations
                rx_match = _re.search(r'average rx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                tx_match = _re.search(r'average tx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                net_spike_match = _re.search(r'network traffic spike events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                
                if rx_match and tx_match:
                    rx_val = float(rx_match.group(1))
                    tx_val = float(tx_match.group(1))
                    total_net = rx_val + tx_val
                    net_spikes = int(net_spike_match.group(1)) if net_spike_match else 0
                    if total_net == 0:
                        observations.append("Network shows no traffic  -  verify monitoring configuration")
                    elif total_net > 500:
                        observations.append(f"High network throughput at {total_net:.1f} KB/s combined  -  investigate traffic sources")
                    elif net_spikes > 0:
                        observations.append(f"Network throughput normal ({total_net:.1f} KB/s) but {net_spikes} spike events  -  check for periodic data syncs")
                    else:
                        observations.append(f"Network throughput low and stable at {total_net:.1f} KB/s  -  no tuning needed")
                
                # Health score
                score = 100
                if cpu_val and cpu_val > 80: score -= 30
                elif cpu_val and cpu_val > 60: score -= 15
                if sat_count > 500: score -= 15
                elif sat_count > 100: score -= 5
                if mem_val and mem_val > 80: score -= 25
                elif mem_val and mem_val > 60: score -= 10
                if pressure_count > 0: score -= 10
                if disk_val and disk_val > 70: score -= 20
                elif disk_val and disk_val > 40: score -= 10
                score = max(0, score)
                
                if score >= 80:
                    health_label = "Healthy"
                elif score >= 60:
                    health_label = "Needs Attention"
                elif score >= 40:
                    health_label = "Warning"
                else:
                    health_label = "Critical"
                
                llm_answer += f"**Key Observations:**\n\n"
                for i, obs in enumerate(observations, 1):
                    llm_answer += f"{i}. {obs}\n\n"
                
                llm_answer += f"**Health Score: {score}/100 ({health_label})**"
                
                # Add trend forecast
                if server_target in server_names:
                    trends = calculate_trend_forecast(server_target)
                    trend_text = format_trend_forecast(trends)
                    if trend_text:
                        llm_answer += f"\n{trend_text}"
                
                # Add AI Insight
                insight = get_ai_insight(llm_answer, 'full_analysis', server_target, request_id)
                if insight:
                    llm_answer += f"\n\n**AI Insight:** {insight}"
                # Priority assessment (only when anomalies detected)
                priority = get_priority_assessment(llm_answer, server_target, request_id)
                if priority:
                    llm_answer += f"\n\n**Priority:** {priority}"
        elif question_intent in ['recommendation', 'troubleshooting', 'compound']:
            print(f"[{question_intent.upper()}] Skipping LLM - building structured response from data")
            
            # Parse key metrics from data_summary for structured output
            _ds = data_summary.strip()
            _vi = vector_insights.strip() if vector_insights else ""
            
            if question_intent == 'recommendation':
                llm_answer = f"**Recommendations for {server_target}**\n\n"
                
                # Extract metrics for context
                import re as _re
                recs = []
                
                # CPU: matches "Average CPU Usage: 41.5%" or "CPU: Avg 41.5%" or "41.5% avg"
                cpu_match = _re.search(r'average cpu usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                if not cpu_match:
                    cpu_match = _re.search(r'cpu[:\s]+avg\s+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                if not cpu_match:
                    cpu_match = _re.search(r'cpu.*?(\d+\.?\d*)%\s*avg', _ds, _re.IGNORECASE)
                cpu_val = float(cpu_match.group(1)) if cpu_match else None
                
                # Extract peak CPU and saturation events
                peak_cpu_match = _re.search(r'peak cpu usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                peak_cpu = float(peak_cpu_match.group(1)) if peak_cpu_match else None
                sat_match = _re.search(r'cpu saturation events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                sat_count = int(sat_match.group(1)) if sat_match else 0
                
                if cpu_val is not None:
                    peak_str = f", Peak: {peak_cpu:.1f}%" if peak_cpu else ""
                    if cpu_val > 80:
                        recs.append(f"**Reduce CPU Load** - Avg: {cpu_val:.1f}%{peak_str}, {sat_count} saturation events. Critically high - identify top processes with `top -b -n 1 | head -20` and consider load balancing or scaling out")
                    elif cpu_val > 60:
                        recs.append(f"**Monitor CPU Trends** - Avg: {cpu_val:.1f}%{peak_str}, {sat_count} saturation events. Elevated usage - identify top consumers with `top -b -n 1 | head -20` and review scheduled task timing")
                    else:
                        if sat_count > 500:
                            recs.append(f"**CPU Burst Behavior (PRIMARY)** - Avg: {cpu_val:.1f}%{peak_str}, but {sat_count} saturation events indicate frequent spikes to 100%. This is burst contention, not sustained load. Identify the short-lived processes causing spikes with `sar -q 1 10` and `vmstat 1 10` during peak hours")
                        elif sat_count > 100:
                            recs.append(f"**Investigate CPU Bursts** - Avg: {cpu_val:.1f}%{peak_str}, but {sat_count} saturation events signal intermittent spikes. Correlate spike times with scheduled tasks using `crontab -l` and check process activity during peaks with `sar -u 1 10` (%user = application, %system = kernel, %iowait = storage-bound)")
                        elif sat_count > 0:
                            recs.append(f"**Minor CPU Spikes** - Avg: {cpu_val:.1f}%{peak_str}, {sat_count} saturation events. Generally healthy but monitor for increasing trend")
                        else:
                            recs.append(f"**CPU Health OK** - Avg: {cpu_val:.1f}%{peak_str}. Within normal range, no action required")
                
                # Memory: matches "Average Memory Usage: 55.3%" or "Memory: Avg 55.3%"
                mem_match = _re.search(r'average memory usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                if not mem_match:
                    mem_match = _re.search(r'memory[:\s]+avg\s+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                if not mem_match:
                    mem_match = _re.search(r'mem.*?avg\s+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                mem_val = float(mem_match.group(1)) if mem_match else None
                
                # Extract peak memory and pressure events
                peak_mem_match = _re.search(r'peak memory usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                peak_mem = float(peak_mem_match.group(1)) if peak_mem_match else None
                pressure_match = _re.search(r'memory pressure events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                pressure_count = int(pressure_match.group(1)) if pressure_match else 0
                
                if mem_val is not None:
                    peak_str = f", Peak: {peak_mem:.1f}%" if peak_mem else ""
                    if mem_val > 80:
                        recs.append(f"**Memory Optimization Needed (CRITICAL)** - Avg: {mem_val:.1f}%{peak_str}, {pressure_count} pressure events. Risk of OOM kills. Identify top consumers with `ps aux --sort=-%mem | head -10`. Check swap usage with `free -h` and `swapon --show`. Consider increasing RAM if under-provisioned")
                    elif mem_val > 60:
                        recs.append(f"**Monitor Memory Growth** - Avg: {mem_val:.1f}%{peak_str}, {pressure_count} pressure events. Not critical yet but approaching the caution zone. Track growth trend over days. Check if specific processes are accumulating memory over time with `smem -t -k -c 'pid user command swap uss pss rss'`. Set alert threshold at 80%")
                    else:
                        if pressure_count > 0:
                            recs.append(f"**Investigate Memory Pressure Events** - Avg: {mem_val:.1f}%{peak_str} is healthy, but {pressure_count} pressure events suggest brief spikes  -  possibly cache eviction or large allocations. Run `dmesg | grep -i oom` to check for OOM killer activity. Review cgroup limits if containerized")
                        else:
                            recs.append(f"**Memory Health OK** - Avg: {mem_val:.1f}%{peak_str}. Ample headroom  -  no tuning needed. Do not add memory")
                
                # Disk: matches "Average Disk Busy: 12.5%" or "Disk: Avg Busy 12.5%"
                disk_match = _re.search(r'average disk busy[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                if not disk_match:
                    disk_match = _re.search(r'disk[:\s]+avg\s+busy\s+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                if not disk_match:
                    disk_match = _re.search(r'disk.*?avg.*?(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                disk_val = float(disk_match.group(1)) if disk_match else None
                
                # Extract peak disk
                peak_disk_match = _re.search(r'peak disk busy[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                peak_disk = float(peak_disk_match.group(1)) if peak_disk_match else None
                
                # Extract disk high utilization events
                disk_high_match = _re.search(r'disk high utilization events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                disk_events = int(disk_high_match.group(1)) if disk_high_match else 0
                
                if disk_val is not None:
                    peak_str = f", Peak: {peak_disk:.1f}%" if peak_disk else ""
                    if disk_val > 70:
                        recs.append(f"**Disk I/O Bottleneck (CRITICAL)** - Avg Busy: {disk_val:.1f}%{peak_str}. Storage subsystem is saturated. Identify I/O-heavy processes with `iotop -o -b -n 5` and `iostat -x 1 5`. Check for: large sequential writes (backups/exports), database full-table scans, excessive logging. Consider SSD upgrade, I/O scheduler tuning (`deadline` or `none` for SSDs), or offloading writes to separate volume")
                    elif disk_val > 40:
                        recs.append(f"**Monitor Disk Activity** - Avg Busy: {disk_val:.1f}%{peak_str}, {disk_events} high utilization events. Moderate I/O - run `iostat -x 1 5` to check await times. High await = storage latency. Identify processes causing I/O with `iotop -o` or `pidstat -d 1 5`")
                    elif disk_events > 0:
                        recs.append(f"**Minor Disk Spikes** - Avg Busy: {disk_val:.1f}%{peak_str} is healthy, but {disk_events} high utilization events detected. Likely brief bursts from backups or log rotation. Verify with `sar -d 1 10` during peak windows")
                    else:
                        recs.append(f"**Disk Health OK** - Avg Busy: {disk_val:.1f}%{peak_str}. Quiet and stable  -  do not tune disk")
                
                # Network: matches "Average RX Rate:" or "Network:" or "rx" in data
                rx_val = None
                tx_val = None
                net_spike_match = _re.search(r'network traffic spike events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                net_spikes = int(net_spike_match.group(1)) if net_spike_match else 0
                if _re.search(r'network|average rx rate|average tx rate|\brx\b|\btx\b', _ds, _re.IGNORECASE):
                    rx_match = _re.search(r'average rx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                    tx_match = _re.search(r'average tx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                    if rx_match and tx_match:
                        rx_val = float(rx_match.group(1))
                        tx_val = float(tx_match.group(1))
                        total_net = rx_val + tx_val
                        if total_net > 500:
                            recs.append(f"**High Network Throughput** - RX: {rx_val:.2f} KB/s, TX: {tx_val:.2f} KB/s (combined {total_net:.1f} KB/s). Check for data replication, large file transfers, or backup traffic with `iftop` or `nethogs`. Verify bandwidth is not being consumed by non-production traffic")
                        elif total_net == 0:
                            recs.append("**Network Silent** - RX: 0 KB/s, TX: 0 KB/s. Verify monitoring is capturing network interfaces correctly. Run `ip -s link` to confirm interface activity")
                        elif net_spikes > 0:
                            recs.append(f"**Minor Network Spikes** - RX: {rx_val:.2f} KB/s, TX: {tx_val:.2f} KB/s with {net_spikes} spike events. Traffic is low overall but brief bursts detected. Check for periodic data syncs or health-check storms")
                        else:
                            recs.append(f"**Network Health OK** - RX: {rx_val:.2f} KB/s, TX: {tx_val:.2f} KB/s. Low and stable  -  no tuning needed")
                    else:
                        recs.append("**Network Monitoring** - Review network throughput patterns with `ss -tunapl` and check for unusual outbound connections")
                
                # Add Vector DB insights
                if _vi and 'anomal' in _vi.lower():
                    recs.append("**Anomaly Detected** - Vector DB pattern matching found deviations from established baseline. Correlate anomaly timestamps with application deployments, config changes, or scheduled jobs. Focus investigation on the metric(s) flagged above, not on healthy subsystems")
                
                if _vi and 'incident' in _vi.lower() and incident_matches:
                    for _im in incident_matches[:3]:
                        _inc = _im['incident']
                        _inc_server = _inc['metadata'].get('hostname', 'Unknown')
                        _inc_sim = _inc['similarity'] * 100
                        _inc_type = _inc['incident_type'].replace('_', ' ').title()
                        _inc_sol = _inc['solution']
                        recs.append(f"**Matched Incident: {_inc_type}** (ID: {_inc['incident_id']}, {_inc_sim:.0f}% similar, originally on {_inc_server}) — {_inc_sol}")
                elif _vi and 'incident' in _vi.lower():
                    recs.append("**Similar Past Patterns** - Knowledge base contains incidents with similar metric signatures. Review matched incidents for proven solutions — but note these may have occurred on different servers, so apply fixes contextually, not blindly")
                
                if not recs:
                    recs.append("**Continue Monitoring** - All metrics within acceptable ranges. Maintain existing alerting thresholds")
                    recs.append("**Capacity Planning** - Review growth trends quarterly and plan infrastructure upgrades proactively")
                
                # -- Current Status at a Glance --
                status_lines = []
                if cpu_val is not None:
                    _cpu_icon = "[CRIT]" if cpu_val > 80 or sat_count > 500 else ("[WARN]" if cpu_val > 60 or sat_count > 100 else "[OK]")
                    _cpu_label = "Critical" if cpu_val > 80 else ("Burst Contention" if sat_count > 500 else ("Elevated" if cpu_val > 60 else ("Minor Spikes" if sat_count > 100 else "Healthy")))
                    _pk = f", Peak: {peak_cpu:.0f}%" if peak_cpu else ""
                    status_lines.append(f"  {_cpu_icon} **CPU:** {cpu_val:.1f}% avg{_pk}, {sat_count} saturation events  -  {_cpu_label}")
                if mem_val is not None:
                    _mem_icon = "[CRIT]" if mem_val > 80 else ("[WARN]" if mem_val > 60 or pressure_count > 0 else "[OK]")
                    _mem_label = "Critical" if mem_val > 80 else ("Elevated" if mem_val > 60 else ("Pressure Events" if pressure_count > 0 else "Healthy"))
                    _pk = f", Peak: {peak_mem:.0f}%" if peak_mem else ""
                    status_lines.append(f"  {_mem_icon} **Memory:** {mem_val:.1f}% avg{_pk}, {pressure_count} pressure events  -  {_mem_label}")
                if disk_val is not None:
                    _disk_icon = "[CRIT]" if disk_val > 70 else ("[WARN]" if disk_val > 40 or disk_events > 0 else "[OK]")
                    _disk_label = "Critical" if disk_val > 70 else ("Moderate" if disk_val > 40 else ("Minor Spikes" if disk_events > 0 else "Healthy"))
                    _pk = f", Peak: {peak_disk:.0f}%" if peak_disk else ""
                    status_lines.append(f"  {_disk_icon} **Disk:** {disk_val:.1f}% busy avg{_pk}  -  {_disk_label}")
                if rx_val is not None and tx_val is not None:
                    _total_net = rx_val + tx_val
                    _net_icon = "[WARN]" if _total_net > 500 else ("[--]" if _total_net == 0 else "[OK]")
                    _net_label = "High Throughput" if _total_net > 500 else ("Silent" if _total_net == 0 else "Normal")
                    status_lines.append(f"  {_net_icon} **Network:** {rx_val:.2f} KB/s RX, {tx_val:.2f} KB/s TX  -  {_net_label}")
                
                if status_lines:
                    llm_answer += "** Current Status at a Glance:**\n"
                    llm_answer += "\n".join(status_lines) + "\n\n---\n\n"
                
                llm_answer += "** Action Items:**\n\n"
                
                for i, rec in enumerate(recs, 1):
                    llm_answer += f"{i}. {rec}\n\n"
                
                # -- Cross-Metric Correlation --
                correlations = []
                if cpu_val is not None and mem_val is not None:
                    if sat_count > 100 and mem_val < 30:
                        correlations.append("CPU burst spikes with low memory usage indicates a **scheduling problem** - not a memory leak or sustained overload. Use `top` and `sar -q` during spike windows to identify the processes responsible")
                    if cpu_val > 60 and mem_val > 60:
                        correlations.append("Both CPU and Memory elevated  -  possible **application scaling issue** where workload exceeds available resources. Consider horizontal scaling or code-level optimization")
                if cpu_val is not None and disk_val is not None:
                    if cpu_val > 40 and disk_val > 40:
                        correlations.append("CPU and Disk both active  -  check if **disk I/O is driving CPU wait** with `sar -u 1 10` (look at %iowait). Fixing storage bottleneck may reduce CPU pressure too")
                if mem_val is not None and disk_val is not None:
                    if mem_val > 70 and disk_val > 40:
                        correlations.append("High memory + high disk suggests possible **swap thrashing**  -  verify with `free -h` and `vmstat 1 5` (si/so columns show swap in/out)")
                # All-healthy check
                if (cpu_val is not None and cpu_val < 50 and
                    mem_val is not None and mem_val < 30 and
                    (disk_val is None or disk_val < 20) and
                    sat_count < 50 and pressure_count == 0):
                    correlations.append("All resource metrics are healthy and well within safe thresholds  -  **no correlated issues detected**, continue routine monitoring")
                
                if correlations:
                    llm_answer += "** Cross-Metric Analysis:**\n"
                    for _corr in correlations:
                        llm_answer += f"- {_corr}\n"
                    llm_answer += "\n"
                
                # -- Overall Assessment  -  weighted severity scoring --
                severity_score = 0
                severity_items = []
                if cpu_val and cpu_val > 80:
                    severity_score += 3
                    severity_items.append("CPU critically high")
                elif cpu_val and cpu_val > 60:
                    severity_score += 2
                    severity_items.append("CPU elevated")
                if sat_count > 500:
                    severity_score += 3
                    severity_items.append(f"{sat_count} CPU saturation events")
                elif sat_count > 100:
                    severity_score += 1
                    severity_items.append(f"{sat_count} CPU saturation events")
                if mem_val and mem_val > 80:
                    severity_score += 3
                    severity_items.append("Memory critically high")
                elif mem_val and mem_val > 60:
                    severity_score += 2
                    severity_items.append("Memory elevated")
                if pressure_count > 50:
                    severity_score += 2
                    severity_items.append(f"{pressure_count} memory pressure events")
                elif pressure_count > 0:
                    severity_score += 1
                    severity_items.append(f"{pressure_count} memory pressure events")
                if disk_val and disk_val > 70:
                    severity_score += 3
                    severity_items.append("Disk I/O saturated")
                elif disk_val and disk_val > 40:
                    severity_score += 1
                    severity_items.append("Disk I/O moderate")
                if peak_cpu and peak_cpu >= 95:
                    severity_score += 2
                    severity_items.append(f"Peak CPU {peak_cpu:.0f}%")
                if peak_mem and peak_mem >= 90:
                    severity_score += 2
                    severity_items.append(f"Peak Memory {peak_mem:.0f}%")
                
                if severity_score == 0:
                    health = "[OK] Healthy"
                    health_advice = "No immediate action required. Continue routine monitoring."
                elif severity_score <= 2:
                    health = "[WARN] Monitor"
                    health_advice = "Minor concerns detected. Keep an eye on the flagged metrics."
                elif severity_score <= 5:
                    health = "[WARN] Needs Attention"
                    health_advice = "Action recommended within the next maintenance window."
                else:
                    health = "[CRIT] Critical"
                    health_advice = "Immediate investigation required."
                
                llm_answer += f"\n**Overall Assessment: {health}**\n"
                if severity_items:
                    llm_answer += f"Flagged: {', '.join(severity_items)}\n"
                llm_answer += f"{health_advice}\n"
                
                # Add LLM-powered anomaly explanation if Vector DB found issues
                if _vi:
                    _mc = {'cpu_avg': cpu_val, 'mem_avg': mem_val, 'disk_avg': disk_val, 'sat_count': sat_count}
                    anomaly_explain = get_anomaly_explanation(_vi, server_target, request_id, metric_context=_mc)
                    if anomaly_explain:
                        anomaly_explain = re.sub(r'\n{2,}', '\n', anomaly_explain).strip()
                        llm_answer += f"\n\n**Anomaly Analysis:**\n{anomaly_explain}"
                
                # Add trend forecast with capacity projection
                if server_target in server_names:
                    trends = calculate_trend_forecast(server_target)
                    if trends:
                        # -- Capacity Projection --
                        projections = []
                        if 'cpu' in trends:
                            _t = trends['cpu']
                            if _t['direction'] == 'up' and _t.get('days_to_threshold'):
                                projections.append(f"CPU trending **up** at {_t['slope_per_day']:.2f}%/day  -  projected to reach {_t['threshold']}% in **{_t['days_to_threshold']} days**. Plan capacity upgrade or workload redistribution.")
                            elif _t['direction'] == 'up':
                                projections.append(f"CPU trending **up** at {_t['slope_per_day']:.2f}%/day  -  already above {_t['threshold']}% threshold. Immediate action needed.")
                            elif _t['direction'] == 'down':
                                projections.append(f"CPU trending **down** at {abs(_t['slope_per_day']):.2f}%/day  -  improving. Previous optimizations may be working.")
                        if 'memory' in trends:
                            _t = trends['memory']
                            if _t['direction'] == 'up' and _t.get('days_to_threshold'):
                                projections.append(f"Memory trending **up** at {_t['slope_per_day']:.2f}%/day - projected to reach {_t['threshold']}% in **{_t['days_to_threshold']} days**. Investigate top consumers with `ps aux --sort=-%mem | head -10`.")
                            elif _t['direction'] == 'up':
                                projections.append(f"Memory trending **up**  -  already above {_t['threshold']}% threshold. Investigate immediately.")
                            elif _t['direction'] == 'down':
                                projections.append(f"Memory trending **down** at {abs(_t['slope_per_day']):.2f}%/day  -  usage is decreasing.")
                        if 'disk' in trends:
                            _t = trends['disk']
                            if _t['direction'] == 'up' and _t.get('days_to_threshold'):
                                projections.append(f"Disk I/O trending **up** at {_t['slope_per_day']:.2f}%/day  -  projected to reach {_t['threshold']}% in **{_t['days_to_threshold']} days**. Review growing write patterns.")
                            elif _t['direction'] == 'up':
                                projections.append(f"Disk I/O trending **up**  -  already saturated. Immediate storage investigation needed.")
                        
                        if projections:
                            llm_answer += "\n** Capacity Projection:**\n"
                            for _proj in projections:
                                llm_answer += f"- {_proj}\n"
                            llm_answer += "\n"
                        
                        trend_text = format_trend_forecast(trends)
                        if trend_text:
                            llm_answer += f"\n{trend_text}"
                
                # Add AI Insight
                insight = get_ai_insight(llm_answer, 'recommendation', server_target, request_id)
                if insight:
                    llm_answer += f"\n\n**AI Insight:** {insight}"
                # Priority assessment (only when anomalies detected)
                priority = get_priority_assessment(llm_answer, server_target, request_id)
                if priority:
                    llm_answer += f"\n\n**Priority:** {priority}"
            
            elif question_intent == 'troubleshooting':
                llm_answer = f"**Troubleshooting Steps for {server_target}**\n\n"
                
                import re as _re
                steps = []
                
                # Extract actual values for context-aware troubleshooting
                cpu_match = _re.search(r'average cpu usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                cpu_val = float(cpu_match.group(1)) if cpu_match else None
                sat_match = _re.search(r'cpu saturation events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                sat_count = int(sat_match.group(1)) if sat_match else 0
                mem_match = _re.search(r'average memory usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                mem_val = float(mem_match.group(1)) if mem_match else None
                pressure_match = _re.search(r'memory pressure events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                pressure_count = int(pressure_match.group(1)) if pressure_match else 0
                disk_match = _re.search(r'average disk busy[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                disk_val = float(disk_match.group(1)) if disk_match else None
                
                if cpu_val is not None:
                    if cpu_val > 80:
                        steps.append(f"**Investigate CPU Overload (CRITICAL)** - CPU at {cpu_val:.1f}% avg with {sat_count} saturation events. Run `top -b -n 1 | head -20` to identify top consumers. Break down with `sar -u 1 10`: high %user = application logic; high %system = kernel/driver overhead; high %iowait = storage-bound (then check disk). Capture process tree with `ps auxf` to find parent/child relationships")
                    elif cpu_val > 60:
                        steps.append(f"**Check CPU Contention** - CPU at {cpu_val:.1f}% with {sat_count} saturation events. Run `sar -u 1 10` to decompose %user/%system/%iowait. Check run queue with `sar -q 1 10` - queue > 2x CPU cores indicates contention. Identify top consumers with `top -b -n 1 | head -20`")
                    elif sat_count > 100:
                        steps.append(f"**Diagnose CPU Burst Pattern** - CPU avg is healthy ({cpu_val:.1f}%) but {sat_count} saturation events indicate intermittent spikes to 100%. This is burst contention, not sustained load. Run `vmstat 1 10` during suspected burst window - look at 'r' (run queue) and 'cs' (context switches). Use `crontab -l` and `top -b -n 1` to identify processes active during spikes")
                    else:
                        steps.append(f"**Verify CPU** - CPU at {cpu_val:.1f}% ({sat_count} saturations). Within normal range  -  confirm with `sar -u 1 10`")
                
                if mem_val is not None:
                    if mem_val > 80:
                        steps.append(f"**Inspect Memory (CRITICAL)** - Memory at {mem_val:.1f}% with {pressure_count} pressure events. Run `free -h` to check total/used/available/swap. Identify top consumers: `ps aux --sort=-%mem | head -10`. Check per-process memory: `pmap -x <PID>`. Look for OOM kills: `dmesg | grep -i oom`")
                    elif mem_val > 60:
                        steps.append(f"**Monitor Memory Growth** - Memory at {mem_val:.1f}% with {pressure_count} pressure events. Run `free -h` and check if swap is being used. Track growth over time: `sar -r 1 10`. Use `smem -t -k` for per-process breakdown to identify which processes are growing")
                    elif pressure_count > 0:
                        steps.append(f"**Check Memory Pressure Events** - Memory avg healthy ({mem_val:.1f}%) but {pressure_count} pressure events detected. These may indicate brief spikes from cache evictions or large allocations. Check `dmesg | grep -i oom` and review cgroup memory limits if containerized")
                    else:
                        steps.append(f"**Verify Memory** - Memory at {mem_val:.1f}% with no pressure events. Healthy  -  no investigation needed")
                
                if disk_val is not None:
                    if disk_val > 70:
                        steps.append(f"**Analyze Disk I/O (CRITICAL)** - Disk busy at {disk_val:.1f}%. Storage subsystem is saturated. Run `iostat -x 1 5`  -  check %util, await, and avgqu-sz. Use `iotop -o -b -n 5` to find I/O-heavy processes. Check for: database full-table scans, large backup writes, excessive debug logging. Verify filesystem health with `df -h` and `df -i` (inode exhaustion)")
                    elif disk_val > 40:
                        steps.append(f"**Check Disk Activity** - Disk busy at {disk_val:.1f}%. Moderate I/O  -  run `iostat -x 1 5` and focus on await (latency). If await > 20ms on SSDs or > 50ms on HDDs, storage is struggling. Identify heavy writers with `iotop -o`")
                    else:
                        steps.append(f"**Verify Disk** - Disk busy at {disk_val:.1f}%. Quiet and stable  -  do not investigate disk unless %iowait in CPU breakdown is high")
                
                # Network troubleshooting
                rx_match = _re.search(r'average rx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                tx_match = _re.search(r'average tx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                if rx_match and tx_match:
                    rx_val = float(rx_match.group(1))
                    tx_val = float(tx_match.group(1))
                    total_net = rx_val + tx_val
                    if total_net > 500:
                        steps.append(f"**Investigate High Network Traffic** - Combined {total_net:.1f} KB/s (RX: {rx_val:.2f}, TX: {tx_val:.2f}). Run `iftop` or `nethogs` to identify traffic sources. Check for data replication, large transfers, or unexpected outbound connections with `ss -tunapl`")
                    elif total_net == 0:
                        steps.append("**Network Silent** - No traffic detected. Verify monitoring interfaces with `ip -s link`. Check if services are listening: `ss -tlnp`")
                    else:
                        steps.append(f"**Verify Network** - Throughput normal ({total_net:.1f} KB/s). Run `ss -tunapl` to confirm expected connections. Check for unusual outbound traffic patterns")
                elif 'network' in _ds.lower():
                    steps.append("**Review Network** - Run `ss -tunapl` to check active connections. Use `nethogs` to identify per-process bandwidth usage")
                
                steps.append("**Check System Logs** - Run `journalctl -xe --since '1 hour ago'` and `dmesg -T | tail -50` for hardware/kernel errors")
                steps.append("**Correlate with Time Windows** - Overlay issue timeline with scheduled task times, deployment timestamps, and config changes. Use `last` and `history` to check recent admin activity")
                
                if _vi and 'anomal' in _vi.lower():
                    steps.append("**Investigate Anomalies** - Vector DB detected deviations from normal patterns. Compare current vs baseline")
                
                if _vi and 'incident' in _vi.lower() and incident_matches:
                    for _im in incident_matches[:2]:
                        _inc = _im['incident']
                        _inc_server = _inc['metadata'].get('hostname', 'Unknown')
                        _inc_sim = _inc['similarity'] * 100
                        _inc_type = _inc['incident_type'].replace('_', ' ').title()
                        _inc_sol = _inc['solution']
                        steps.append(f"**Matched Incident: {_inc_type}** (ID: {_inc['incident_id']}, {_inc_sim:.0f}% match, originally on {_inc_server}) \u2014 Proven fix: {_inc_sol}")
                elif _vi and 'solution' in _vi.lower():
                    steps.append("**Apply Known Fixes** - Similar incidents found in knowledge base. Review past solutions")
                
                for i, step in enumerate(steps, 1):
                    llm_answer += f"{i}. {step}\n\n"
                
                # Add LLM-powered anomaly explanation if Vector DB found issues
                if _vi:
                    _mc = {'cpu_avg': cpu_val, 'mem_avg': mem_val, 'disk_avg': disk_val, 'sat_count': sat_count}
                    anomaly_explain = get_anomaly_explanation(_vi, server_target, request_id, metric_context=_mc)
                    if anomaly_explain:
                        anomaly_explain = re.sub(r'\n{2,}', '\n', anomaly_explain).strip()
                        llm_answer += f"\n\n**Anomaly Analysis:**\n{anomaly_explain}"
                
                # Add trend context
                if server_target in server_names:
                    trends = calculate_trend_forecast(server_target)
                    trend_text = format_trend_forecast(trends)
                    if trend_text:
                        llm_answer += f"\n{trend_text}"
                
                # Add AI Insight
                insight = get_ai_insight(llm_answer, 'troubleshooting', server_target, request_id)
                if insight:
                    llm_answer += f"\n\n**AI Insight:** {insight}"
                # Priority assessment (only when anomalies detected)
                priority = get_priority_assessment(llm_answer, server_target, request_id)
                if priority:
                    llm_answer += f"\n\n**Priority:** {priority}"
            
            elif question_intent == 'root_cause':
                llm_answer = f"**Root Cause Analysis - {server_target}**\n\n"
                
                import re as _re
                findings = []
                
                # Extract actual metric values
                cpu_match = _re.search(r'average cpu usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                cpu_val = float(cpu_match.group(1)) if cpu_match else None
                sat_match = _re.search(r'cpu saturation events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                sat_count = int(sat_match.group(1)) if sat_match else 0
                mem_match = _re.search(r'average memory usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                mem_val = float(mem_match.group(1)) if mem_match else None
                pressure_match = _re.search(r'memory pressure events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                pressure_count = int(pressure_match.group(1)) if pressure_match else 0
                disk_match = _re.search(r'average disk busy[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                disk_val = float(disk_match.group(1)) if disk_match else None

                # Prefer measured cross-metric drivers over generic speculation.
                timeline = intelligence_bundle.get('root_cause_timeline') or {}
                for driver in (timeline.get('drivers') or [])[:3]:
                    lead_text = (
                        f" {driver['lead_label']} leads by approximately {driver['lead_hours']} hour(s)."
                        if driver.get('lead_label') and driver.get('lead_hours') else ""
                    )
                    findings.append(
                        f"**Measured Cross-Metric Driver** - {driver['a_label']} and "
                        f"{driver['b_label']} are {driver['strength']} correlated "
                        f"(r={driver['r']}).{lead_text} This is a metric-level relationship, "
                        f"not proof of a specific process or application cause."
                    )
                
                if cpu_val and cpu_val > 80:
                    findings.append(f"**CPU Overload (PRIMARY)** - Avg: {cpu_val:.1f}%, {sat_count} saturation events. Sustained high CPU indicates workload exceeds processor capacity. Root cause is likely: (a) runaway or inefficient application processes, (b) insufficient CPU cores for concurrent workload, or (c) lack of load balancing. Decompose with `sar -u 1 10`  -  high %user = app logic, high %system = kernel overhead")
                elif cpu_val and cpu_val > 60:
                    findings.append(f"**CPU Contention** - Avg: {cpu_val:.1f}%, {sat_count} saturation events. Moderate but sustained CPU pressure. Identify specific processes dominating with `top -b -n 1`. Check whether peak-hour scheduling causes overlap of concurrent tasks")
                elif cpu_val and sat_count > 100:
                    findings.append(f"**CPU Burst Contention (PRIMARY)** - Avg: {cpu_val:.1f}% is healthy, but {sat_count} saturation events indicate frequent spikes to 100%. The cause is not identifiable from metric data alone - use `top -b -n 1`, `sar -q 1 10`, and `crontab -l` during spike windows to identify the processes responsible. This is a scheduling problem, not a capacity problem")
                
                if mem_val and mem_val > 80:
                    findings.append(f"**Memory Exhaustion** - Avg: {mem_val:.1f}%, {pressure_count} pressure events. Memory is near capacity, risking OOM kills. Identify top consumers with `ps aux --sort=-%mem | head -10` and `free -h`. Possible causes include under-provisioned RAM or too many concurrent processes")
                elif mem_val and mem_val > 60:
                    findings.append(f"**Memory Growth** - Avg: {mem_val:.1f}%, {pressure_count} pressure events. Not critical but trending upward. Root cause may be gradual memory accumulation in application processes. Track with `smem -t -k` over multiple days")
                elif mem_val and pressure_count > 0:
                    findings.append(f"**Memory Pressure Spikes** - Avg: {mem_val:.1f}% is healthy, but {pressure_count} pressure events suggest brief allocation spikes. Root cause: large temporary allocations (report generation, cache rebuilds) or cgroup memory limits. Check `dmesg | grep -i oom`")
                
                if disk_val and disk_val > 70:
                    findings.append(f"**Disk I/O Saturation** - Avg Busy: {disk_val:.1f}%. Storage is a bottleneck. Root cause: (a) database queries doing full-table scans, (b) large sequential writes from backups/exports, (c) excessive logging, or (d) storage hardware degradation. Check with `iostat -x 1 5` (focus on await and avgqu-sz)")
                elif disk_val and disk_val > 40:
                    findings.append(f"**Moderate Disk Activity** - Avg Busy: {disk_val:.1f}%. Not critical but worth monitoring. Root cause may be: log volume growth, periodic large writes, or database maintenance operations")
                
                # Network root cause
                rx_match = _re.search(r'average rx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                tx_match = _re.search(r'average tx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                if rx_match and tx_match:
                    rx_val = float(rx_match.group(1))
                    tx_val = float(tx_match.group(1))
                    total_net = rx_val + tx_val
                    if total_net > 500:
                        findings.append(f"**High Network Utilization** - Combined {total_net:.1f} KB/s. Root cause: data replication, large file transfers, API flooding, or backup traffic over network")
                    elif total_net == 0:
                        findings.append("**Network Silent** - No traffic detected. Root cause may be: misconfigured monitoring, disconnected interface, or firewall blocking")
                
                if _vi and 'anomal' in _vi.lower():
                    dev_match = _re.search(r'deviation[:\s]+(\d+\.?\d*)%', _vi)
                    if dev_match:
                        findings.append(f"**Anomaly Detected** - {dev_match.group(1)}% deviation from normal baseline patterns confirmed")
                    else:
                        findings.append("**Anomaly Detected** - Performance patterns deviating from established baseline")
                
                if _vi and 'incident' in _vi.lower() and incident_matches:
                    for _im in incident_matches[:2]:
                        _inc = _im['incident']
                        _inc_server = _inc['metadata'].get('hostname', 'Unknown')
                        _inc_sim = _inc['similarity'] * 100
                        _inc_type = _inc['incident_type'].replace('_', ' ').title()
                        _inc_sol = _inc['solution']
                        findings.append(f"**Matched Incident: {_inc_type}** (ID: {_inc['incident_id']}, {_inc_sim:.0f}% match, originally on {_inc_server}) \u2014 This suggests a recurring pattern. Proven fix: {_inc_sol}")
                elif _vi and 'incident' in _vi.lower():
                    findings.append("**Recurring Pattern** - Similar patterns found in past incidents, suggesting a recurring issue. Specific incident details unavailable")
                
                if not findings:
                    summary_parts = []
                    if cpu_val: summary_parts.append(f"CPU: {cpu_val:.1f}%")
                    if mem_val: summary_parts.append(f"Memory: {mem_val:.1f}%")
                    if disk_val: summary_parts.append(f"Disk: {disk_val:.1f}%")
                    metrics_str = ", ".join(summary_parts) if summary_parts else "within normal ranges"
                    findings.append(
                        f"**Cause Not Identifiable from Current Metrics** - Current metrics "
                        f"({metrics_str}) do not expose a strong metric-level driver. "
                        f"Process, application, deployment, and log data are not available, "
                        f"so a more specific cause cannot be established."
                    )
                
                for i, finding in enumerate(findings, 1):
                    llm_answer += f"{i}. {finding}\n\n"
                
                # Add LLM-powered anomaly explanation if Vector DB found issues
                if _vi:
                    _mc = {'cpu_avg': cpu_val, 'mem_avg': mem_val, 'disk_avg': disk_val, 'sat_count': sat_count}
                    anomaly_explain = get_anomaly_explanation(_vi, server_target, request_id, metric_context=_mc)
                    if anomaly_explain:
                        anomaly_explain = re.sub(r'\n{2,}', '\n', anomaly_explain).strip()
                        llm_answer += f"\n\n**Anomaly Analysis:**\n{anomaly_explain}"
                
                # Add trend context for root cause
                if server_target in server_names:
                    trends = calculate_trend_forecast(server_target)
                    trend_text = format_trend_forecast(trends)
                    if trend_text:
                        llm_answer += f"\n{trend_text}"
                
                # Add AI Insight
                insight = get_ai_insight(llm_answer, 'root_cause', server_target, request_id)
                if insight:
                    llm_answer += f"\n\n**AI Insight:** {insight}"
                # Priority assessment (only when anomalies detected)
                priority = get_priority_assessment(llm_answer, server_target, request_id)
                if priority:
                    llm_answer += f"\n\n**Priority:** {priority}"
            
            elif question_intent == 'compound':
                import re as _re
                # Data + recommendations combined
                llm_answer = f"**Performance Data:**\n\n{_ds}\n\n"
                llm_answer += "**Key Recommendations:**\n\n"
                
                c_recs = []
                cpu_match = _re.search(r'average cpu usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                cpu_val = float(cpu_match.group(1)) if cpu_match else None
                sat_match = _re.search(r'cpu saturation events[:\s]+(\d+)', _ds, _re.IGNORECASE)
                sat_count = int(sat_match.group(1)) if sat_match else 0
                mem_match = _re.search(r'average memory usage[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                mem_val = float(mem_match.group(1)) if mem_match else None
                disk_match = _re.search(r'average disk busy[:\s]+(\d+\.?\d*)%', _ds, _re.IGNORECASE)
                disk_val = float(disk_match.group(1)) if disk_match else None
                
                # CPU recommendations
                if cpu_val and cpu_val > 80:
                    c_recs.append(f"CPU critically high at {cpu_val:.1f}% with {sat_count} saturation events  -  identify top processes with `top` and consider load balancing")
                elif cpu_val and cpu_val > 60:
                    c_recs.append(f"CPU elevated at {cpu_val:.1f}% with {sat_count} saturation events  -  review peak-hour workloads and scheduled tasks")
                elif cpu_val and sat_count > 100:
                    c_recs.append(f"CPU avg healthy ({cpu_val:.1f}%) but {sat_count} saturation events indicate burst contention - identify processes active during spikes with `top` and `sar -q`")
                
                # Memory recommendations
                if mem_val and mem_val > 80:
                    c_recs.append(f"Memory critically high at {mem_val:.1f}% - identify top consumers with `ps aux --sort=-%mem` and consider adding RAM")
                elif mem_val and mem_val > 60:
                    c_recs.append(f"Memory elevated at {mem_val:.1f}%  -  monitor growth trend and set alert at 80%")
                
                # Disk recommendations
                if disk_val and disk_val > 70:
                    c_recs.append(f"Disk busy at {disk_val:.1f}%  -  investigate I/O-heavy processes with `iostat -x` and `iotop`")
                elif disk_val and disk_val > 40:
                    c_recs.append(f"Disk moderately active at {disk_val:.1f}%  -  review large file operations and log rotation")
                
                # Network recommendations
                rx_match = _re.search(r'average rx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                tx_match = _re.search(r'average tx rate[:\s]+([\d.]+)\s*KB/s', _ds, _re.IGNORECASE)
                if rx_match and tx_match:
                    rx_val = float(rx_match.group(1))
                    tx_val = float(tx_match.group(1))
                    total_net = rx_val + tx_val
                    if total_net > 500:
                        c_recs.append(f"High network throughput ({total_net:.1f} KB/s)  -  investigate traffic sources with `iftop` or `nethogs`")
                
                if not c_recs:
                    c_recs.append("All metrics within normal ranges  -  continue monitoring, no immediate action needed")
                c_recs.append("Set up threshold alerts: CPU > 80%, Memory > 80%, Disk > 70%")
                
                for i, rec in enumerate(c_recs, 1):
                    llm_answer += f"{i}. {rec}\n\n"
                
                # Add LLM-powered anomaly explanation if Vector DB found issues
                if _vi:
                    _mc = {'cpu_avg': cpu_val, 'mem_avg': mem_val, 'disk_avg': disk_val, 'sat_count': sat_count}
                    anomaly_explain = get_anomaly_explanation(_vi, server_target, request_id, metric_context=_mc)
                    if anomaly_explain:
                        anomaly_explain = re.sub(r'\n{2,}', '\n', anomaly_explain).strip()
                        llm_answer += f"\n\n**Anomaly Analysis:**\n{anomaly_explain}"
                
                # Add AI Insight
                insight = get_ai_insight(llm_answer, 'compound', server_target, request_id)
                if insight:
                    llm_answer += f"\n\n**AI Insight:** {insight}"
                # Priority assessment (only when anomalies detected)
                priority = get_priority_assessment(llm_answer, server_target, request_id)
                if priority:
                    llm_answer += f"\n\n**Priority:** {priority}"
            
            if not data_summary.strip() and not vector_insights:
                llm_answer = f"No performance data available for {server_target}. Please check the server name and try again."
        else:
            # Check if request was cancelled before calling LLM
            if is_request_cancelled(request_id):
                print(f"[CANCELLED] Request {request_id} cancelled before LLM call")
                return Response({'answer': 'Request cancelled by user.', 'cancelled': True})
            
            # Call Ollama Gemma LLM
            try:
                print(f"[LLM] Calling chat model via provider switch...")
                response = llm_client.chat(
                    model='gemma3:1b-it-q4_K_M',
                    messages=prompt_messages,
                    options={
                        'temperature': 0.1,
                        'num_predict': num_predict,
                        'num_ctx': 4096
                    }
                )
                
                llm_answer = response['message']['content']
                
                # Remove emojis and surrounding quotes
                from .services.llm_service import strip_emojis
                llm_answer = strip_emojis(llm_answer.strip())
                if llm_answer.startswith('"') and llm_answer.endswith('"'):
                    llm_answer = llm_answer[1:-1]
                
                print(f"[LLM] Successfully got response from Ollama")
                
            except Exception as ollama_error:
                print(f"[LLM] Ollama error: {ollama_error}")
                # Fallback response when Ollama fails
                llm_answer = f" AI Analysis temporarily unavailable. Here's the data I found:\n\n{data_summary}\n\nNote: Please ensure Ollama is running with: `ollama serve`"
        
        # Extract AI Insight and Priority from answer text as separate metadata
        _ai_insight_extracted = ''
        _priority_extracted = ''
        import re as _re_extract
        
        # Priority is appended LAST  -  grab everything from **Priority:** to end of string
        _priority_match = _re_extract.search(r'\n\n\*\*Priority:\*\*\s*(.*)', llm_answer, _re_extract.DOTALL)
        if _priority_match:
            _priority_extracted = _priority_match.group(1).strip()
            llm_answer = llm_answer[:_priority_match.start()].strip()
        
        # AI Insight  -  grab everything from **AI Insight:** to end (Priority already removed)
        _insight_match = _re_extract.search(r'\n\n\*\*AI Insight:\*\*\s*(.*)', llm_answer, _re_extract.DOTALL)
        if _insight_match:
            _ai_insight_extracted = _insight_match.group(1).strip()
            llm_answer = llm_answer[:_insight_match.start()].strip()
        
        # Prepare response data
        if question_intent == 'metric' and server_target in server_names:
            intelligence_bundle = operational_intelligence_service.attach_metric_interpretation(
                intelligence_bundle, server_target, metric_observations
            )
            llm_answer = operational_intelligence_service.enrich_metric_answer(
                llm_answer, intelligence_bundle
            )
        llm_answer = operational_intelligence_service.enrich_answer_with_business_context(
            llm_answer, intelligence_bundle
        )
        response_data = {
            'answer': llm_answer,
            'timestamp': datetime.now().isoformat(),
            'intent': question_intent
        }

        if intelligence_bundle:
            response_data['evidence_citations'] = intelligence_bundle.get('evidence_citations', [])
            response_data['recurring_patterns'] = intelligence_bundle.get('recurrence', [])
            response_data['historical_matches'] = intelligence_bundle.get('pattern_matches', [])
            response_data['historical_near_matches'] = intelligence_bundle.get('near_matches', [])
            response_data['time_aware_baselines'] = intelligence_bundle.get('time_aware_baselines', {})
            response_data['baseline_assessments'] = intelligence_bundle.get('baseline_assessments', [])
            response_data['metric_assessments'] = intelligence_bundle.get('metric_assessments', [])
            response_data['incident_episodes'] = intelligence_bundle.get('episodes', [])
            response_data['capacity_forecasts'] = intelligence_bundle.get('forecasts', [])
            response_data['root_cause_timeline'] = intelligence_bundle.get('root_cause_timeline')
            response_data['cross_server_patterns'] = intelligence_bundle.get('cross_server_patterns', [])
            response_data['recommendation_playbook'] = intelligence_bundle.get('playbook')
            response_data['business_context'] = intelligence_bundle.get('business_context')
            response_data['knowledge_graph_unavailable'] = bool(
                intelligence_bundle.get('knowledge_graph_unavailable')
            )
        
        # Add extracted AI Insight and Priority as separate metadata
        if _ai_insight_extracted:
            response_data['ai_insight'] = _ai_insight_extracted
        if _priority_extracted:
            response_data['priority_assessment'] = _priority_extracted
        
        # Include autocorrect info if question was modified
        if question != original_question:
            response_data['autocorrected'] = True
            response_data['original_question'] = original_question
            response_data['corrected_question'] = question
        
        # Include conversation memory resolution info
        if memory_resolved:
            response_data['resolved_from_memory'] = True
            response_data['original_question'] = memory_original
            response_data['resolved_question'] = question
        
        # -- Conversation Memory: store assistant response --
        if MEMORY_AVAILABLE and session_id:
            response_metadata = {
                'server': server_target,
                'metric': metric_target if metric_target else (metrics_requested[0] if metrics_requested else 'general'),
                'intent': question_intent,
            }
            # Store a truncated version of the answer in memory
            answer_for_memory = llm_answer[:500] if llm_answer else ""
            add_to_history(session_id, "assistant", answer_for_memory, metadata=response_metadata)
            print(f"[MEMORY] Stored response in session {session_id[:20]}... (intent={question_intent}, server={server_target})")
        
        # Deterministic follow-up suggestion (one per intent, no LLM call)
        follow_ups = get_follow_up_suggestion(question_intent, server_target)
        if follow_ups:
            response_data['follow_up_suggestions'] = follow_ups
        
        # DEBUG: Check values before graph generation
        print(f"[PRE-GRAPH CHECK] question_intent='{question_intent}', start_date_filter={start_date_filter}, end_date_filter={end_date_filter}, absolute_start={absolute_start_datetime}, absolute_end={absolute_end_datetime}")
        print(f"[PRE-GRAPH CHECK] Condition result: {question_intent == 'trend' and (start_date_filter and end_date_filter or absolute_start_datetime and absolute_end_datetime)}")
        
        # If trend query with date range OR absolute datetime range OR single date with time range, include time-series data for graphing
        if question_intent == 'trend' and (start_date_filter and end_date_filter or absolute_start_datetime and absolute_end_datetime or (date_filter and (start_hour is not None or end_hour is not None))):
            # Check if request was cancelled before graph generation
            if is_request_cancelled(request_id):
                print(f"[CANCELLED] Request {request_id} cancelled before graph generation")
                return Response({'answer': 'Request cancelled by user.', 'cancelled': True})
            
            print(f"[GRAPH GENERATION] Starting graph generation - question_intent={question_intent}, date_filter={date_filter}, start_date={start_date_filter}, end_date={end_date_filter}")
            graph_data = []
            print(f" [TREND] Generating graph data for server_target='{server_target}', metrics={metrics_requested}")
            
            # Determine the specific server for filtering
            specific_server = None
            if server_target and server_target not in ['all', 'comparison', 'general']:
                # If already in prod-server-NN form, use as-is. Otherwise pull digits and rebuild.
                if server_target.startswith('prod-server-'):
                    specific_server = server_target
                else:
                    digits = ''.join(filter(str.isdigit, server_target))
                    if digits:
                        specific_server = f'prod-server-{int(digits):02d}'
                    else:
                        specific_server = server_target
            
            print(f" [TREND] Specific server for graph: '{specific_server}'")
            
            # Memory trend data (hourly analytics for clean trend graphs)
            if 'memory' in metrics_requested or 'mem' in question_lower:
                print(f"[MEMORY TREND] Processing memory trend - metrics_requested contains memory: {'memory' in metrics_requested}, question_lower contains mem: {'mem' in question_lower}")
                # Use absolute datetime if available, otherwise date range
                mem_filter = {}
                if absolute_start_datetime and absolute_end_datetime:
                    mem_filter = {'time__gte': absolute_start_datetime, 'time__lte': absolute_end_datetime}
                    print(f"[MEMORY TREND] Using absolute datetime: {absolute_start_datetime} to {absolute_end_datetime}")
                elif date_filter and start_hour is not None and end_hour is not None:
                    # Single date with time range (e.g., "jan 5 from 10am to 2pm")
                    mem_filter = {
                        'time__gte': date_filter + timedelta(hours=start_hour),
                        'time__lt': date_filter + timedelta(hours=end_hour + 1)
                    }
                    print(f"[MEMORY TREND] Using single date with time range: {date_filter} from {start_hour}:00 to {end_hour}:00")
                elif start_date_filter and end_date_filter:
                    mem_filter = {'time__gte': start_date_filter, 'time__lte': end_date_filter}
                    print(f"[MEMORY TREND] Using date range: {start_date_filter} to {end_date_filter}")
                elif date_filter:
                    # Single date, full day
                    mem_filter = {
                        'time__gte': date_filter,
                        'time__lt': date_filter + timedelta(days=1)
                    }
                    print(f"[MEMORY TREND] Using single date (full day): {date_filter}")
                else:
                    print(f"[MEMORY TREND ERROR] No valid date filter available")
                    
                if specific_server:
                    mem_filter['hostname'] = specific_server
                    print(f"[MEMORY TREND] Filtering for server: {specific_server}")
                
                # Use analytics table for clean hourly data only if filter is valid
                analytics_data = []
                if mem_filter:
                    analytics_data = NmonMemoryAnalytics.objects.filter(**mem_filter).order_by('time')
                print(f" [ANALYTICS] Found {len(analytics_data)} hourly analytics data points")
                
                if analytics_data:
                    # Use hourly aggregated data (cleaner for trends)
                    graph_data.append({
                        'metric': 'memory',
                        'label': 'Memory Usage (%)',
                        'data': [
                            {
                                'time': item.time.isoformat(),
                                'value': float(item.avg_mem_used_pct),
                                'server': item.hostname
                            } for item in analytics_data
                        ]
                    })
                    print(f"[MEMORY ANALYTICS] Added hourly analytics data with {len(analytics_data)} points")
                else:
                    print(f"[MEMORY] No analytics data found")
            
            # CPU trend data (hourly analytics for clean trend graphs)
            if 'cpu' in metrics_requested:
                print(f"[CPU TREND] Processing CPU trend - metrics_requested contains cpu: {'cpu' in metrics_requested}")
                # Use absolute datetime if available, otherwise date range
                cpu_filter = {}
                if absolute_start_datetime and absolute_end_datetime:
                    cpu_filter = {'time__gte': absolute_start_datetime, 'time__lte': absolute_end_datetime}
                    print(f"[CPU TREND] Using absolute datetime: {absolute_start_datetime} to {absolute_end_datetime}")
                elif date_filter and start_hour is not None and end_hour is not None:
                    # Single date with time range (e.g., "jan 5 from 10am to 2pm")
                    cpu_filter = {
                        'time__gte': date_filter + timedelta(hours=start_hour),
                        'time__lt': date_filter + timedelta(hours=end_hour + 1)
                    }
                    print(f"[CPU TREND] Using single date with time range: {date_filter} from {start_hour}:00 to {end_hour}:00")
                elif start_date_filter and end_date_filter:
                    cpu_filter = {'time__gte': start_date_filter, 'time__lte': end_date_filter}
                    print(f"[CPU TREND] Using date range: {start_date_filter} to {end_date_filter}")
                elif date_filter:
                    # Single date, full day
                    cpu_filter = {
                        'time__gte': date_filter,
                        'time__lt': date_filter + timedelta(days=1)
                    }
                    print(f"[CPU TREND] Using single date (full day): {date_filter}")
                else:
                    print(f"[CPU TREND ERROR] No valid date filter available")
                    
                if specific_server:
                    cpu_filter['hostname'] = specific_server
                    print(f"[CPU TREND] Filtering for server: {specific_server}")
                
                # Use analytics table for clean hourly data only if filter is valid
                analytics_data = []
                if cpu_filter:
                    analytics_data = NmonCpuAnalytics.objects.filter(**cpu_filter).order_by('time')
                print(f" [ANALYTICS] Found {len(analytics_data)} hourly analytics data points")
                
                if analytics_data:
                    # Use hourly aggregated data (cleaner for trends)
                    graph_data.append({
                        'metric': 'cpu',
                        'label': 'CPU Usage (%)',
                        'data': [
                            {
                                'time': item.time.isoformat(),
                                'value': float(item.avg_user_pct + item.avg_sys_pct + item.avg_wait_pct),
                                'server': item.hostname
                            } for item in analytics_data
                        ]
                    })
                    print(f"[CPU ANALYTICS] Added hourly analytics data with {len(analytics_data)} points")
                else:
                    print(f"[CPU] No analytics data found")
            
            # Disk trend data (hourly analytics for clean trend graphs)
            if 'disk' in metrics_requested:
                print(f"[DISK TREND] Processing disk trend - metrics_requested contains disk: {'disk' in metrics_requested}")
                disk_filter = {}
                if absolute_start_datetime and absolute_end_datetime:
                    disk_filter = {'time__gte': absolute_start_datetime, 'time__lte': absolute_end_datetime}
                    print(f"[DISK TREND] Using absolute datetime: {absolute_start_datetime} to {absolute_end_datetime}")
                elif date_filter and start_hour is not None and end_hour is not None:
                    disk_filter = {
                        'time__gte': date_filter + timedelta(hours=start_hour),
                        'time__lt': date_filter + timedelta(hours=end_hour + 1)
                    }
                    print(f"[DISK TREND] Using single date with time range: {date_filter} from {start_hour}:00 to {end_hour}:00")
                elif start_date_filter and end_date_filter:
                    disk_filter = {'time__gte': start_date_filter, 'time__lte': end_date_filter}
                    print(f"[DISK TREND] Using date range: {start_date_filter} to {end_date_filter}")
                elif date_filter:
                    disk_filter = {
                        'time__gte': date_filter,
                        'time__lt': date_filter + timedelta(days=1)
                    }
                    print(f"[DISK TREND] Using single date (full day): {date_filter}")
                else:
                    print(f"[DISK TREND ERROR] No valid date filter available")
                    
                if specific_server:
                    disk_filter['hostname'] = specific_server
                    print(f"[DISK TREND] Filtering for server: {specific_server}")
                
                analytics_data = []
                if disk_filter:
                    analytics_data = NmonDiskAnalytics.objects.filter(**disk_filter).order_by('time')
                print(f" [DISK ANALYTICS] Found {len(analytics_data)} hourly analytics data points")
                
                if analytics_data:
                    # Dual-line graph: Disk Read (blue) and Disk Write (orange)
                    graph_data.append({
                        'metric': 'disk',
                        'label': 'Disk I/O (MB)',
                        'type': 'dual',  # Indicates dual-line graph
                        'series': [
                            {
                                'name': 'Disk Read',
                                'color': '#3b82f6',  # Blue
                                'data': [
                                    {
                                        'time': item.time.isoformat(),
                                        'value': float(item.total_read_mb),
                                        'server': item.hostname
                                    } for item in analytics_data
                                ]
                            },
                            {
                                'name': 'Disk Write',
                                'color': '#f97316',  # Orange
                                'data': [
                                    {
                                        'time': item.time.isoformat(),
                                        'value': float(item.total_write_mb),
                                        'server': item.hostname
                                    } for item in analytics_data
                                ]
                            }
                        ]
                    })
                    print(f"[DISK ANALYTICS] Added dual-line graph (Read/Write) with {len(analytics_data)} points")
                else:
                    print(f"[DISK] No analytics data found")
            
            # Network trend data (hourly analytics for clean trend graphs)
            if 'network' in metrics_requested or 'net' in question_lower:
                print(f"[NETWORK TREND] Processing network trend - metrics_requested contains network: {'network' in metrics_requested}")
                net_filter = {}
                if absolute_start_datetime and absolute_end_datetime:
                    net_filter = {'time__gte': absolute_start_datetime, 'time__lte': absolute_end_datetime}
                    print(f"[NETWORK TREND] Using absolute datetime: {absolute_start_datetime} to {absolute_end_datetime}")
                elif date_filter and start_hour is not None and end_hour is not None:
                    net_filter = {
                        'time__gte': date_filter + timedelta(hours=start_hour),
                        'time__lt': date_filter + timedelta(hours=end_hour + 1)
                    }
                    print(f"[NETWORK TREND] Using single date with time range: {date_filter} from {start_hour}:00 to {end_hour}:00")
                elif start_date_filter and end_date_filter:
                    net_filter = {'time__gte': start_date_filter, 'time__lte': end_date_filter}
                    print(f"[NETWORK TREND] Using date range: {start_date_filter} to {end_date_filter}")
                elif date_filter:
                    net_filter = {
                        'time__gte': date_filter,
                        'time__lt': date_filter + timedelta(days=1)
                    }
                    print(f"[NETWORK TREND] Using single date (full day): {date_filter}")
                else:
                    print(f"[NETWORK TREND ERROR] No valid date filter available")
                    
                if specific_server:
                    net_filter['hostname'] = specific_server
                    print(f"[NETWORK TREND] Filtering for server: {specific_server}")
                
                analytics_data = []
                if net_filter:
                    analytics_data = NmonNetworkAnalytics.objects.filter(**net_filter).order_by('time')
                print(f" [NETWORK ANALYTICS] Found {len(analytics_data)} hourly analytics data points")
                
                if analytics_data:
                    # Dual-line graph: Network Received (blue) and Network Sent (orange)
                    graph_data.append({
                        'metric': 'network',
                        'label': 'Network I/O (KB/s)',
                        'type': 'dual',  # Indicates dual-line graph
                        'series': [
                            {
                                'name': 'Data Received',
                                'color': '#3b82f6',  # Blue
                                'data': [
                                    {
                                        'time': item.time.isoformat(),
                                        'value': float(item.avg_rx_kbs),
                                        'server': item.hostname
                                    } for item in analytics_data
                                ]
                            },
                            {
                                'name': 'Data Sent',
                                'color': '#f97316',  # Orange
                                'data': [
                                    {
                                        'time': item.time.isoformat(),
                                        'value': float(item.avg_tx_kbs),
                                        'server': item.hostname
                                    } for item in analytics_data
                                ]
                            }
                        ]
                    })
                    print(f"[NETWORK ANALYTICS] Added dual-line graph (RX/TX) with {len(analytics_data)} points")
                else:
                    print(f"[NETWORK] No analytics data found")
                
            if graph_data:
                response_data['graph_data'] = graph_data
                response_data['is_trend'] = True
                print(f"[Graph Data] Added {len(graph_data)} metric(s) for graphing")
                for i, gd in enumerate(graph_data):
                    # Handle both single-line and dual-line graphs
                    if gd.get('type') == 'dual' and 'series' in gd:
                        total_points = sum(len(series['data']) for series in gd['series'])
                        print(f"    Metric {i+1}: {gd['metric']} (dual-line) with {total_points} data points across {len(gd['series'])} series")
                        for series in gd['series']:
                            print(f"      |-- {series['name']}: {len(series['data'])} points")
                    else:
                        print(f"    Metric {i+1}: {gd['metric']} with {len(gd.get('data', []))} data points")
                        if gd.get('data'):
                            print(f"    Sample data point: {gd['data'][0]}")
            else:
                print(f"[Graph Data] No graph data generated")
        
        print(f"[FINAL RESPONSE] response_data keys: {list(response_data.keys())}")
        if 'graph_data' in response_data:
            print(f"[FINAL RESPONSE] graph_data length: {len(response_data['graph_data'])}")
        else:
            print(f"[FINAL RESPONSE] No graph_data in response")
        
        # Cache the response for 5 minutes (300 seconds)
        cache.set(cache_key, response_data, timeout=300)
        print(f"[CACHE SET] Cached response for: {question[:50]}...")

        # -- Persist assistant response to PostgreSQL chat history --
        if session_id and request.user.is_authenticated:
            try:
                msg_meta = {
                    'intent': response_data.get('intent'),
                    'server': response_data.get('server'),
                    'metric': response_data.get('metric'),
                    'has_chart': bool(response_data.get('graph_data')),
                    'has_pdf': bool(response_data.get('pdf_url') or response_data.get('download_url')),
                    'evidence_citations': response_data.get('evidence_citations', []),
                    'recurring_patterns': response_data.get('recurring_patterns', []),
                    'recommendation_playbook': response_data.get('recommendation_playbook'),
                }
                saved_msg = persist_assistant_msg(
                    session_id=session_id,
                    user=request.user,
                    content=response_data.get('answer', '') or '',
                    metadata=msg_meta,
                )
                if saved_msg is not None:
                    response_data['message_id'] = saved_msg.id
            except Exception as _e:
                print(f"[chat_persistence] save_assistant_message failed: {_e}")

        return Response(response_data)
    
    except Exception as e:
        import traceback
        error_traceback = traceback.format_exc()
        print(f"[CHATBOT ERROR] {str(e)}")
        print(f"[TRACEBACK] {error_traceback}")
        return Response({
            'error': str(e),
            'answer': f'Sorry, I encountered an error: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ==================== Conversation Memory API Endpoints ====================

@csrf_exempt
@api_view(['POST'])
def chatbot_clear_memory(request):
    """Clear conversation history for a session."""
    try:
        data = json.loads(request.body)
        session_id = data.get('session_id', None)
        
        if not session_id:
            return Response({'error': 'session_id is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        if MEMORY_AVAILABLE:
            clear_history(session_id)
            print(f"[MEMORY] Cleared history for session {session_id[:20]}...")
            return Response({'status': 'cleared', 'session_id': session_id})
        else:
            return Response({'status': 'memory_not_available'})
    
    except Exception as e:
        print(f"[MEMORY ERROR] {str(e)}")
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def chatbot_session_summary(request):
    """Get summary of a conversation session."""
    try:
        data = json.loads(request.body)
        session_id = data.get('session_id', None)
        
        if not session_id:
            return Response({'error': 'session_id is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        if MEMORY_AVAILABLE:
            summary = get_session_summary(session_id)
            return Response(summary)
        else:
            return Response({'status': 'memory_not_available', 'message_count': 0})
    
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ==================== Persistent Chat History (PostgreSQL) ====================

@api_view(['GET'])
def chatbot_history_list(request):
    """List the current user's past chat sessions, with optional ?q=keyword search."""
    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=401)
    search = request.GET.get('q', '').strip() or None
    limit = int(request.GET.get('limit', 50))
    sessions = persist_list_sessions(user=request.user, limit=limit, search=search)
    return Response({'sessions': sessions, 'count': len(sessions)})


@api_view(['GET'])
def chatbot_history_get(request, session_id):
    """Get all messages for a session (current user's session only)."""
    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=401)
    messages = persist_get_messages(session_id=session_id, user=request.user)
    if not messages:
        return Response({'messages': [], 'count': 0})
    return Response({'messages': messages, 'count': len(messages)})


@csrf_exempt
@api_view(['POST', 'DELETE'])
def chatbot_history_delete(request, session_id):
    """Delete a session's messages."""
    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=401)
    deleted = persist_delete_session(session_id=session_id, user=request.user)
    return Response({'success': deleted})


@auth_login_required
def chatbot_history_export(request, session_id):
    """Export a chat session as PDF."""
    from .managed_models import ChatSession, ChatMessage
    from .services.chat_export_service import export_chat_to_pdf
    from django.http import FileResponse, JsonResponse
    import tempfile
    import os as _os

    try:
        session = ChatSession.objects.get(session_id=session_id, user=request.user)
    except ChatSession.DoesNotExist:
        return JsonResponse({'error': 'Session not found'}, status=404)

    messages = list(ChatMessage.objects.filter(session=session).order_by('created_at'))
    if not messages:
        return JsonResponse({'error': 'No messages in session'}, status=400)

    safe_title = ''.join(c if c.isalnum() or c in '-_ ' else '_' for c in (session.title or session.session_id))[:60].strip()
    filename = f'ServerSense_Chat_{safe_title or session.session_id}.pdf'

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')
    tmp.close()
    try:
        export_chat_to_pdf(tmp.name, session, messages, user=request.user)
        # Audit
        try:
            from .auth_pkg.audit import log_action
            log_action(request, 'export', 'chat', session.session_id, {'messages': len(messages)})
        except Exception:
            pass
        f = open(tmp.name, 'rb')
        resp = FileResponse(f, as_attachment=True, filename=filename, content_type='application/pdf')
        return resp
    except Exception as e:
        if _os.path.exists(tmp.name):
            _os.remove(tmp.name)
        return JsonResponse({'error': str(e)}, status=500)


# ==================== Bookmarks ====================

@api_view(['GET'])
def bookmarks_list(request):
    """List the current user's bookmarked responses."""
    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=401)

    from .managed_models import Bookmark
    q = (request.GET.get('q') or '').strip()
    qs = Bookmark.objects.filter(user=request.user).select_related('message', 'message__session').order_by('-created_at')
    if q:
        qs = qs.filter(message__content__icontains=q)
    items = []
    for b in qs[:200]:
        msg = b.message
        preview = (msg.content or '').strip().replace('\n', ' ')[:120]
        items.append({
            'id': b.id,
            'message_id': msg.id,
            'session_id': msg.session.session_id,
            'session_title': msg.session.title,
            'preview': preview,
            'note': b.note,
            'created_at': b.created_at.isoformat(),
        })
    return Response({'bookmarks': items, 'count': len(items)})


@csrf_exempt
@api_view(['POST'])
def bookmarks_toggle(request):
    """Toggle bookmark for a message_id. Body: {message_id: int, note?: str}"""
    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=401)
    from .managed_models import Bookmark, ChatMessage

    try:
        data = json.loads(request.body or b'{}')
    except Exception:
        data = {}
    message_id = data.get('message_id')
    note = (data.get('note') or '')[:255]

    if not message_id:
        return Response({'error': 'message_id required'}, status=400)

    try:
        msg = ChatMessage.objects.select_related('session').get(id=message_id)
    except ChatMessage.DoesNotExist:
        return Response({'error': 'Message not found'}, status=404)

    # User can only bookmark their own session messages
    if msg.session.user_id != request.user.id:
        return Response({'error': 'Forbidden'}, status=403)

    existing = Bookmark.objects.filter(user=request.user, message=msg).first()
    if existing:
        existing.delete()
        return Response({'bookmarked': False, 'message_id': message_id})

    Bookmark.objects.create(user=request.user, message=msg, note=note)
    return Response({'bookmarked': True, 'message_id': message_id})


@api_view(['GET'])
def bookmarks_check(request):
    """Check which message_ids in ?ids=1,2,3 are bookmarked."""
    if not request.user.is_authenticated:
        return Response({'bookmarked': []})
    from .managed_models import Bookmark

    raw = request.GET.get('ids', '')
    try:
        ids = [int(x) for x in raw.split(',') if x.strip().isdigit()]
    except Exception:
        ids = []
    if not ids:
        return Response({'bookmarked': []})
    found = list(Bookmark.objects.filter(user=request.user, message_id__in=ids).values_list('message_id', flat=True))
    return Response({'bookmarked': found})


# ==================== User Preferences (theme, sidebar) ====================

@api_view(['GET'])
def user_preferences_get(request):
    """Get current user's preferences (theme, etc.)."""
    if not request.user.is_authenticated:
        return Response({'theme': 'auto', 'sidebar_collapsed': False})

    from .managed_models import UserPreference
    pref, _ = UserPreference.objects.get_or_create(user=request.user)
    return Response({
        'theme': pref.theme,
        'sidebar_collapsed': pref.sidebar_collapsed,
    })


@csrf_exempt
@api_view(['POST'])
def user_preferences_update(request):
    """Update current user's preferences."""
    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=401)

    from .managed_models import UserPreference
    try:
        data = json.loads(request.body or b'{}')
    except Exception:
        data = {}

    pref, _ = UserPreference.objects.get_or_create(user=request.user)

    if 'theme' in data:
        if data['theme'] in ('auto', 'light', 'dark'):
            pref.theme = data['theme']
    if 'sidebar_collapsed' in data:
        pref.sidebar_collapsed = bool(data['sidebar_collapsed'])

    pref.save()
    return Response({
        'theme': pref.theme,
        'sidebar_collapsed': pref.sidebar_collapsed,
    })


# ==================== Capacity Planning ====================

@api_view(['GET'])
def capacity_report(request):
    """Capacity planning report for one server (?server=prod-server-01) or all servers."""
    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=401)

    from .services.capacity_service import build_capacity_report

    server = request.GET.get('server', '').strip()
    if server:
        report = build_capacity_report(server)
        if not report:
            return Response({'error': f'No trend data available for {server}'}, status=404)
        return Response(report)

    # All servers - pull dynamically from analytics so we always reflect what's loaded
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute('SELECT DISTINCT hostname FROM nmon_cpu_analytics ORDER BY hostname')
        servers = [row[0] for row in cur.fetchall()]
    if not servers:
        servers = [f'prod-server-{i:02d}' for i in range(1, 11)]
    reports = []
    for s in servers:
        r = build_capacity_report(s)
        if r:
            reports.append(r)
    return Response({'reports': reports, 'count': len(reports)})


@csrf_exempt
@api_view(['POST'])
def capacity_what_if(request):
    """What-if scenario: project current load multiplied by `multiplier`.

    Body: {"server": "prod-server-01", "multiplier": 1.5}
    """
    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=401)

    from .services.capacity_service import build_what_if

    try:
        data = json.loads(request.body or b'{}')
    except Exception:
        data = {}

    server = (data.get('server') or '').strip()
    try:
        multiplier = float(data.get('multiplier', 1.5))
    except (TypeError, ValueError):
        multiplier = 1.5

    if not server:
        return Response({'error': 'server is required'}, status=400)

    result = build_what_if(server, multiplier)
    if not result:
        return Response({'error': f'No trend data available for {server}'}, status=404)
    return Response(result)


# ==================== Anomaly Export ====================

@csrf_exempt
@auth_login_required
def anomaly_export_pdf(request):
    """Export anomaly analysis report as PDF.

    POST body: {
      "server": "prod-server-01",
      "anomalies": [{"timestamp":..., "metric":..., "value":..., "severity":..., "description":...}],
      "matched_incidents": [{"id":..., "type":..., "similarity":..., "description":...}],
      "baseline": {"cpu": {"avg":..., "stddev":...}}
    }
    """
    from .services.chat_export_service import export_anomalies_to_pdf
    from django.http import FileResponse, JsonResponse
    import tempfile
    import os as _os

    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    try:
        data = json.loads(request.body or b'{}')
    except Exception:
        data = {}

    server = (data.get('server') or 'Unknown').strip()
    anomalies = data.get('anomalies') or []
    matched = data.get('matched_incidents') or []
    baseline = data.get('baseline') or {}

    if not anomalies:
        return JsonResponse({'error': 'anomalies list is required'}, status=400)

    filename = f'ServerSense_Anomalies_{server}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.pdf'
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')
    tmp.close()
    try:
        export_anomalies_to_pdf(tmp.name, server, anomalies,
                                matched_incidents=matched, baseline=baseline,
                                user=request.user)
        try:
            from .auth_pkg.audit import log_action
            log_action(request, 'export', 'anomaly_report', server,
                       {'anomalies': len(anomalies), 'matched': len(matched)})
        except Exception:
            pass
        f = open(tmp.name, 'rb')
        return FileResponse(f, as_attachment=True, filename=filename, content_type='application/pdf')
    except Exception as e:
        if _os.path.exists(tmp.name):
            _os.remove(tmp.name)
        return JsonResponse({'error': str(e)}, status=500)


# ==================== Metric Comparison ====================

@api_view(['GET'])
def comparison_data(request):
    """Fetch metric data for two date ranges side-by-side.

    Query params:
      server, metric (cpu|memory|disk|network),
      start_a, end_a, start_b, end_b  (YYYY-MM-DD)
    """
    if not request.user.is_authenticated:
        return Response({'error': 'Authentication required'}, status=401)

    import psycopg2
    from psycopg2.extras import RealDictCursor

    server = (request.GET.get('server') or '').strip()
    metric = (request.GET.get('metric') or 'cpu').strip().lower()
    start_a = (request.GET.get('start_a') or '').strip()
    end_a = (request.GET.get('end_a') or '').strip()
    start_b = (request.GET.get('start_b') or '').strip()
    end_b = (request.GET.get('end_b') or '').strip()

    if not all([server, start_a, end_a, start_b, end_b]):
        return Response({'error': 'server, metric, start_a/end_a/start_b/end_b are required'}, status=400)

    metric_config = {
        'cpu': ('nmon_cpu_analytics', '(100 - avg_idle_pct)', 'avg_cpu_pct'),
        'memory': ('nmon_memory_analytics', 'avg_mem_used_pct', 'avg_mem_pct'),
        'disk': ('nmon_disk_analytics', 'avg_busy_pct', 'avg_disk_pct'),
        'network': ('nmon_network_analytics', '(avg_rx_kbs + avg_tx_kbs)', 'avg_net_kbs'),
    }
    if metric not in metric_config:
        return Response({'error': f'metric must be one of {list(metric_config.keys())}'}, status=400)

    table, expr, alias = metric_config[metric]

    def fetch_range(cursor, start, end):
        cursor.execute(f"""
            SELECT DATE(time) AS date, AVG({expr}) AS value
            FROM {table}
            WHERE hostname = %s AND time >= %s AND time <= %s
            GROUP BY DATE(time)
            ORDER BY DATE(time) ASC
        """, (server, start, end + ' 23:59:59'))
        return [{'date': str(r['date']), 'value': float(r['value']) if r['value'] is not None else 0}
                for r in cursor.fetchall()]

    try:
        conn = psycopg2.connect(
            dbname="nmon_db", user="MnsUser", password="NMON2026",
            host="localhost", port="5432"
        )
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        series_a = fetch_range(cursor, start_a, end_a)
        series_b = fetch_range(cursor, start_b, end_b)
        cursor.close()
        conn.close()
    except Exception as e:
        return Response({'error': str(e)}, status=500)

    def stats(s):
        if not s:
            return {'avg': None, 'min': None, 'max': None, 'points': 0}
        vals = [p['value'] for p in s]
        return {
            'avg': round(sum(vals) / len(vals), 2),
            'min': round(min(vals), 2),
            'max': round(max(vals), 2),
            'points': len(vals),
        }

    stats_a = stats(series_a)
    stats_b = stats(series_b)
    delta_avg = None
    if stats_a['avg'] is not None and stats_b['avg'] is not None:
        delta_avg = round(stats_b['avg'] - stats_a['avg'], 2)

    return Response({
        'server': server,
        'metric': metric,
        'range_a': {'start': start_a, 'end': end_a, 'series': series_a, 'stats': stats_a},
        'range_b': {'start': start_b, 'end': end_b, 'series': series_b, 'stats': stats_b},
        'delta_avg': delta_avg,
    })


@csrf_exempt
def chatbot_ask_stream(request):
    """
    Streaming chatbot endpoint - calls chatbot_ask normally to get the full response,
    then streams the answer text chunk-by-chunk via SSE for a smooth typing effect.
    Metadata (graphs, health widgets, follow-ups, downloads) sent as final SSE event.
    """
    if request.method != 'POST':
        from django.http import JsonResponse
        return JsonResponse({'error': 'POST method required'}, status=405)
    
    from django.http import StreamingHttpResponse
    import time
    from decimal import Decimal
    
    class DecimalEncoder(json.JSONEncoder):
        def default(self, obj):
            if isinstance(obj, Decimal):
                return float(obj)
            return super().default(obj)
    
    def _json(obj):
        return json.dumps(obj, cls=DecimalEncoder)
    
    def generate_stream():
        try:
            import hashlib
            from django.core.cache import cache
            
            body_data = json.loads(request.body.decode('utf-8') if isinstance(request.body, bytes) else request.body)
            question = body_data.get('question', '').strip()
            
            if not question:
                yield f"data: {_json({'error': 'Question is required', 'done': True})}\n\n"
                return
            
            print(f"[STREAM] Processing: {question}")

            # Detect trivial/casual messages (greetings, thanks, chit-chat) so we
            # don't show the full "querying metrics / scanning anomalies" pipeline
            # for something like "hi" — those steps don't actually run for it.
            _ql = question.lower().strip().strip('!.?,')
            _CASUAL = {
                'hi', 'hii', 'hello', 'helo', 'hey', 'yo', 'hola', 'howdy', 'sup',
                'thanks', 'thank you', 'thankyou', 'ty', 'thx', 'cheers',
                'ok', 'okay', 'k', 'kk', 'cool', 'nice', 'great', 'good',
                'bye', 'goodbye', 'see ya', 'help', 'test', 'ping',
                'good morning', 'good afternoon', 'good evening', 'good night',
            }
            is_casual_msg = _ql in _CASUAL or len(_ql) <= 2
            is_ticket_agent_msg = bool(_parse_ticket_agent_message(
                question, body_data.get('session_id'), request.user
            ))

            # -- Persist user question (safety net for cache-hit + chatbot_ask early returns) --
            try:
                if request.user.is_authenticated and body_data.get('session_id'):
                    persist_user_msg(
                        session_id=body_data['session_id'],
                        user=request.user,
                        content=question,
                        metadata={'persisted_by': 'stream'},
                    )
                    # Flag so chatbot_ask won't double-save
                    body_data['_user_msg_already_persisted'] = True
            except Exception as _e:
                print(f"[STREAM] user-msg persist failed: {_e}")

            # -- Stream-level cache: check BEFORE calling chatbot_ask --
            question_lower = question.lower().strip()
            stream_cache_key = (
                f"chatbot_response_{CHATBOT_CACHE_VERSION}_"
                f"{hashlib.md5(question_lower.encode()).hexdigest()}"
            )
            cached_response = None if is_ticket_agent_msg else cache.get(stream_cache_key)
            
            if cached_response:
                print(f"[STREAM CACHE HIT] Returning cached response for: {question[:50]}...")
                # Brief staged reveal instead of a blank wait.
                for _s in ["Recalling a recent answer…", "Formatting the response…"]:
                    yield f"data: {_json({'stage': _s, 'done': False})}\n\n"
                    time.sleep(0.5)
                response_data = cached_response
            else:
                print(f"[STREAM CACHE MISS] Calling chatbot_ask for: {question[:50]}...")

                import concurrent.futures
                from django.db import connection as _django_conn

                # Run the full pipeline in a worker thread so we can stream
                # high-level "what's happening" stage updates while it runs.
                def _do_ask():
                    try:
                        from django.test import RequestFactory
                        factory = RequestFactory()
                        fake_request = factory.post(
                            '/api/chatbot/ask/',
                            data=json.dumps(body_data),
                            content_type='application/json'
                        )
                        # Propagate authentication + session from the real request.
                        fake_request.user = request.user
                        if hasattr(request, 'session'):
                            fake_request.session = request.session
                        if hasattr(request, 'COOKIES'):
                            fake_request.COOKIES = request.COOKIES
                        fake_request.META['REMOTE_ADDR'] = request.META.get('REMOTE_ADDR', '')
                        fake_request.META['HTTP_USER_AGENT'] = request.META.get('HTTP_USER_AGENT', '')
                        # Bypass DRF SessionAuthentication CSRF check on this internal call.
                        fake_request._dont_enforce_csrf_checks = True

                        resp = chatbot_ask(fake_request)
                        if hasattr(resp, 'data'):
                            return resp.data
                        if hasattr(resp, 'content'):
                            try:
                                return json.loads(resp.content)
                            except (json.JSONDecodeError, TypeError):
                                return {}
                        return {}
                    finally:
                        # Release this worker thread's DB connection.
                        try:
                            _django_conn.close()
                        except Exception:
                            pass

                # High-level pipeline stages surfaced to the user while waiting.
                # Trivial messages (greetings/thanks) get a single neutral stage
                # instead of the full metrics pipeline they never actually run.
                if is_ticket_agent_msg:
                    stages = [
                        "Planning the governed investigation…",
                        "Collecting TimescaleDB, Qdrant, and Neo4j context…",
                        "Selecting a governed playbook…",
                        "Preparing the action proposal for approval…",
                    ]
                elif is_casual_msg:
                    stages = ["Thinking…"]
                else:
                    stages = [
                        "Understanding your question…",
                        "Detecting intent and target server…",
                        "Querying metrics from the time-series database…",
                        "Scanning for anomalies and matching patterns…",
                        "Searching similar past incidents…",
                        "Composing the answer with the AI model…",
                    ]
                _executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
                _future = _executor.submit(_do_ask)
                _si = 0
                response_data = None
                while True:
                    if _si < len(stages):
                        yield f"data: {_json({'stage': stages[_si], 'done': False})}\n\n"
                        _si += 1
                    try:
                        # Wait up to 0.8s for the pipeline; if not ready, advance a stage.
                        response_data = _future.result(timeout=0.8)
                        break
                    except concurrent.futures.TimeoutError:
                        continue
                _executor.shutdown(wait=False)
                if response_data is None:
                    response_data = {}

                # Diagnostic: show what we got back
                if not response_data or not response_data.get('answer'):
                    print(f"[STREAM] chatbot_ask returned no answer. "
                          f"keys={list(response_data.keys()) if response_data else 'EMPTY'} "
                          f"data_preview={str(response_data)[:300]}")

                # -- Stream-layer persistence safety net --
                # chatbot_ask has many early-return paths (intent rejection, errors, guardrails)
                # that skip its internal persist. Persist here if not already done.
                try:
                    if (request.user.is_authenticated and body_data.get('session_id')
                            and response_data.get('answer')
                            and not response_data.get('message_id')):
                        saved = persist_assistant_msg(
                            session_id=body_data['session_id'],
                            user=request.user,
                            content=response_data.get('answer', '') or '',
                            metadata={
                                'intent': response_data.get('intent'),
                                'server': response_data.get('server'),
                                'metric': response_data.get('metric'),
                                'has_chart': bool(response_data.get('graph_data')),
                                'agent_mode': response_data.get('agent_mode'),
                                'agent_run_id': response_data.get('agent_run_id'),
                                'agent_status': response_data.get('agent_status'),
                                'approval_required': response_data.get('approval_required'),
                                'proposed_action': response_data.get('proposed_action'),
                                'persisted_by': 'stream',
                            },
                        )
                        if saved is not None:
                            response_data['message_id'] = saved.id
                except Exception as _e:
                    print(f"[STREAM] safety-net persist failed: {_e}")

                # -- Cache the response at stream level (covers ALL chatbot_ask paths) --
                if not is_ticket_agent_msg and _is_cacheable_chatbot_response(response_data):
                    cache.set(stream_cache_key, response_data, timeout=21600)
                    print(f"[STREAM CACHE SET] Cached response for: {question[:50]}... (6 hour TTL)")
            
            # Extract the answer text and metadata
            answer = response_data.get('answer', '')
            metadata = {k: v for k, v in response_data.items() if k != 'answer'}
            
            if not answer:
                yield f"data: {_json({'token': 'No response generated.', 'done': False})}\n\n"
                yield f"data: {_json({'done': True, 'metadata': metadata})}\n\n"
                return
            
            # Stream the answer text in small chunks for smooth typing effect
            CHUNK_SIZE = 3  # characters per chunk  -  natural reading pace
            for i in range(0, len(answer), CHUNK_SIZE):
                chunk = answer[i:i + CHUNK_SIZE]
                yield f"data: {_json({'token': chunk, 'done': False})}\n\n"
                time.sleep(0.03)  # 30ms between chunks  -  relaxed typing speed
            
            # Send final event with metadata (graphs, follow-ups, health, downloads)
            yield f"data: {_json({'done': True, 'metadata': metadata})}\n\n"
            print(f"[STREAM] Complete ({len(answer)} chars streamed)")
                
        except Exception as e:
            print(f"[STREAM ERROR] {str(e)}")
            import traceback
            traceback.print_exc()
            yield f"data: {_json({'error': str(e), 'done': True})}\n\n"
    
    response = StreamingHttpResponse(generate_stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'
    response['Access-Control-Allow-Origin'] = '*'
    return response


@api_view(['POST'])
def chatbot_ask_langchain(request):
    """
    Enhanced chatbot endpoint using LangChain for advanced RAG and prompt chaining.
    Uses semantic search over incident knowledge base and structured prompts.
    """
    try:
        question = request.data.get('question', '').strip()
        
        if not question:
            return Response({'error': 'Question is required'}, status=400)
        
        if not LANGCHAIN_AVAILABLE:
            return Response({
                'error': 'LangChain service not available',
                'message': 'Use /api/chatbot/ask/ for standard chatbot'
            }, status=503)
        
        # Initialize LangChain service
        lc_service = NmonLangChainService()
        
        # Extract intent using LangChain prompts
        intent = lc_service.extract_intent(question)
        
        # Fetch TimescaleDB data (simplified for demo)
        timescale_data = "Sample metrics data from TimescaleDB"
        
        # Use LangChain RAG for enhanced analysis with incident retrieval
        response_text = lc_service.analyze_with_retrieval(
            question=question,
            timescale_data=timescale_data
        )
        
        return Response({
            'answer': response_text,
            'intent': intent,
            'method': 'langchain_rag',
            'timestamp': datetime.now().isoformat()
        })
    
    except Exception as e:
        return Response({
            'error': str(e),
            'answer': f'LangChain error: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)