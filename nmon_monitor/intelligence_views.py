"""DRF endpoints for ServerSense operational intelligence capabilities."""
from datetime import datetime

from django.db.models import Count
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .managed_models import ChatMessage, OperatorFeedback
from .services import operational_intelligence_service as intelligence


def _require_user(request):
    if not request.user or not request.user.is_authenticated:
        return Response({'error': 'Authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)
    return None


def _date(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        raise ValueError(f'Invalid ISO date/time: {value}')


def _query(request):
    return request.data if request.method == 'POST' else request.query_params


@api_view(['POST'])
def recurring_patterns(request):
    query = str(request.data.get('query', '')).strip()
    if not query:
        return Response({'error': 'query is required'}, status=400)
    return Response(intelligence.find_recurring_patterns(
        query, request.data.get('hostname'), int(request.data.get('n_results', 20))
    ))


@api_view(['GET'])
def time_aware_baselines(request):
    hostname = request.query_params.get('hostname')
    metric = request.query_params.get('metric', 'cpu')
    if not hostname:
        return Response({'error': 'hostname is required'}, status=400)
    try:
        result = intelligence.get_time_aware_baselines(
            hostname, metric, _date(request.query_params.get('start')),
            _date(request.query_params.get('end'))
        )
    except ValueError as exc:
        return Response({'error': str(exc)}, status=400)
    return Response(result)


@api_view(['GET'])
def incident_episodes(request):
    hostname = request.query_params.get('hostname')
    if not hostname:
        return Response({'error': 'hostname is required'}, status=400)
    metrics = request.query_params.getlist('metric') or None
    return Response({
        'hostname': hostname,
        'episodes': intelligence.get_incident_episodes(
            hostname, metrics, _date(request.query_params.get('start')),
            _date(request.query_params.get('end'))
        ),
    })


@api_view(['GET'])
def root_cause_timeline(request):
    hostname = request.query_params.get('hostname')
    if not hostname:
        return Response({'error': 'hostname is required'}, status=400)
    return Response(intelligence.build_root_cause_timeline(
        hostname, _date(request.query_params.get('start')),
        _date(request.query_params.get('end'))
    ))


@api_view(['GET'])
def capacity_forecast(request):
    hostname = request.query_params.get('hostname')
    if not hostname:
        return Response({'error': 'hostname is required'}, status=400)
    metrics = request.query_params.getlist('metric') or None
    horizon = int(request.query_params.get('horizon_hours', 720))
    return Response({
        'hostname': hostname,
        'forecasts': intelligence.build_capacity_forecasts(hostname, metrics, horizon),
    })


@api_view(['POST'])
def cross_server_patterns(request):
    query = str(request.data.get('query', '')).strip()
    if not query:
        return Response({'error': 'query is required'}, status=400)
    return Response(intelligence.compare_patterns_across_servers(
        query, int(request.data.get('n_results', 50))
    ))


@api_view(['POST'])
def historical_search(request):
    query = str(request.data.get('query', '')).strip()
    if not query:
        return Response({'error': 'query is required'}, status=400)
    return Response(intelligence.historical_pattern_search(
        query, request.data.get('hostname'), int(request.data.get('n_results', 10))
    ))


@api_view(['GET'])
def playbook(request):
    incident_type = request.query_params.get('incident_type', 'general')
    confidence = request.query_params.get('confidence')
    return Response(intelligence.select_playbook(
        incident_type, float(confidence) if confidence is not None else None
    ))


@api_view(['GET'])
def platform_health(request):
    return Response(intelligence.get_platform_health())


@api_view(['POST'])
def operator_feedback(request):
    auth_error = _require_user(request)
    if auth_error:
        return auth_error
    rating = request.data.get('rating')
    valid = {choice[0] for choice in OperatorFeedback.RATING_CHOICES}
    if rating not in valid:
        return Response({'error': 'Invalid rating', 'valid_ratings': sorted(valid)}, status=400)
    message = None
    if request.data.get('message_id'):
        try:
            message = ChatMessage.objects.get(
                id=request.data['message_id'], session__user=request.user
            )
        except ChatMessage.DoesNotExist:
            return Response({'error': 'Message not found'}, status=404)
    feedback = OperatorFeedback.objects.create(
        user=request.user,
        message=message,
        rating=rating,
        comment=str(request.data.get('comment', ''))[:500],
        context=request.data.get('context') or {},
    )
    return Response({'id': feedback.id, 'rating': feedback.rating, 'created_at': feedback.created_at.isoformat()}, status=201)


@api_view(['GET'])
def feedback_summary(request):
    auth_error = _require_user(request)
    if auth_error:
        return auth_error
    rows = OperatorFeedback.objects.values('rating').annotate(count=Count('id')).order_by('rating')
    return Response({'total': sum(row['count'] for row in rows), 'ratings': list(rows)})