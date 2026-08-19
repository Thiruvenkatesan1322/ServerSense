from datetime import datetime
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from nmon_monitor.managed_models import ChatMessage, ChatSession, OperatorFeedback
from nmon_monitor.views import (
    _format_metric_scope_header,
    _is_cacheable_chatbot_response,
)
from guardrails import check_input


class IntelligenceApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_absolute_datetime_scope_wins_over_stale_single_date_label(self):
        common = {
            'date_str': 'June 10, 2026',
            'date_range_str': 'June 10 to 18, 2026',
            'time_range_str': '4pm on Jun 10 to 6am on Jun 18',
            'absolute_start_datetime': datetime(2026, 6, 10, 16),
            'absolute_end_datetime': datetime(2026, 6, 18, 6, 59, 59),
        }

        headers = [
            _format_metric_scope_header(metric, 'prod-server-07', **common)
            for metric in ('CPU', 'Memory', 'Disk', 'Network')
        ]

        self.assertTrue(all(
            header.endswith('(4pm on Jun 10 to 6am on Jun 18)')
            for header in headers
        ))
        self.assertTrue(all('on June 10, 2026' not in header for header in headers))

    def test_transient_or_unsupported_answers_are_not_cached(self):
        self.assertFalse(_is_cacheable_chatbot_response({
            'answer': 'Unsupported', 'intent': 'unsupported'
        }))
        self.assertFalse(_is_cacheable_chatbot_response({
            'answer': 'Try later', 'intent': 'temporarily_unavailable'
        }))
        self.assertTrue(_is_cacheable_chatbot_response({
            'answer': 'Trend ready', 'intent': 'trend'
        }))

    def test_knowledge_graph_questions_pass_domain_guardrails(self):
        questions = (
            'What are the RTO and RPO for Orders?',
            'Show the dependency path for Payments.',
            'Which incidents affected Order processing?',
        )
        for question in questions:
            with self.subTest(question=question):
                allowed, detail = check_input(question)
                self.assertTrue(allowed, detail)

    @patch('nmon_monitor.views.KnowledgeGraphQuestionService')
    @patch('nmon_monitor.views.intent_rules_service.classify_semantic_intent')
    @patch('nmon_monitor.views.get_available_data')
    def test_chatbot_returns_knowledge_graph_answer_and_evidence(
        self, available_data, classify_semantic_intent, graph_service
    ):
        available_data.return_value = {
            'servers': ['prod-server-07'],
            'start_date': None,
            'end_date': None,
            'total_records': 0,
        }
        classify_semantic_intent.return_value = {
            'intent': 'knowledge_graph',
            'confidence': 0.99,
            'supported': True,
            'source': 'semantic_llm',
        }
        graph_service.return_value.answer.return_value = {
            'answer': '**Knowledge Graph Answer**\n- **Team:** Database Team',
            'query_type': 'ownership',
            'entities': {'server': 'prod-server-07'},
            'evidence': [{
                'source': 'neo4j',
                'query_type': 'ownership',
                'hostname': 'prod-server-07',
                'summary': 'team: Database Team',
            }],
            'rows': [{'team': 'Database Team'}],
        }

        response = self.client.post('/api/chatbot/ask/', {
            'question': 'Who owns prod-server-07?'
        }, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['intent'], 'knowledge_graph')
        self.assertEqual(response.data['knowledge_graph']['query_type'], 'ownership')
        self.assertEqual(response.data['evidence_citations'][0]['source'], 'neo4j')
        self.assertIn('Database Team', response.data['answer'])

    @patch('nmon_monitor.intelligence_views.intelligence.historical_pattern_search')
    def test_historical_search_contract(self, search):
        search.return_value = {
            'query': 'afternoon cpu spike', 'hostname': None,
            'matches': [], 'recurrence': [], 'citations': [],
        }

        response = self.client.post(
            '/api/intelligence/search/', {'query': 'afternoon cpu spike'}, format='json'
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['query'], 'afternoon cpu spike')
        search.assert_called_once()

    def test_historical_search_requires_query(self):
        response = self.client.post('/api/intelligence/search/', {}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_playbook_contract(self):
        response = self.client.get('/api/intelligence/playbook/?incident_type=cpu_spike&confidence=0.82')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['incident_type'], 'cpu_spike')
        self.assertTrue(response.data['approval_required'])

    def test_feedback_requires_authentication(self):
        response = self.client.post(
            '/api/intelligence/feedback/', {'rating': 'helpful'}, format='json'
        )
        self.assertEqual(response.status_code, 401)

    def test_authenticated_feedback_is_persisted(self):
        user = User.objects.create_user('operator', password='secret')
        session = ChatSession.objects.create(session_id='feedback-session', user=user)
        message = ChatMessage.objects.create(
            session=session, role=ChatMessage.ROLE_ASSISTANT, content='Evidence-backed answer'
        )
        self.client.force_authenticate(user=user)

        response = self.client.post('/api/intelligence/feedback/', {
            'message_id': message.id,
            'rating': 'resolution_worked',
            'context': {'incident_type': 'cpu_spike'},
        }, format='json')

        self.assertEqual(response.status_code, 201)
        feedback = OperatorFeedback.objects.get(id=response.data['id'])
        self.assertEqual(feedback.message_id, message.id)
        self.assertEqual(feedback.context['incident_type'], 'cpu_spike')

    @patch('nmon_monitor.views.llm_client.chat')
    @patch('nmon_monitor.views.intent_rules_service.classify_semantic_intent')
    @patch('nmon_monitor.views.get_available_data')
    def test_chatbot_rejects_unsupported_capability_before_answer_generation(
        self, available_data, classify_semantic_intent, chat
    ):
        available_data.return_value = {
            'servers': ['prod-server-01'],
            'start_date': None,
            'end_date': None,
            'total_records': 0,
        }
        classify_semantic_intent.return_value = {
            'intent': 'unsupported',
            'confidence': 0.99,
            'supported': False,
            'source': 'semantic_model',
        }

        response = self.client.post(
            '/api/chatbot/ask/',
            {'question': 'Which process is using the most CPU on prod-server-01?'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['intent'], 'unsupported')
        self.assertIn('not available', response.data['answer'])
        self.assertIn('will not infer or invent', response.data['answer'])
        chat.assert_not_called()

    @patch('nmon_monitor.views.intent_rules_service.classify_semantic_intent')
    @patch('nmon_monitor.views.get_available_data')
    def test_chatbot_reports_temporary_llm_unavailability_truthfully(
        self, available_data, classify_semantic_intent
    ):
        available_data.return_value = {
            'servers': ['prod-server-07'],
            'start_date': None,
            'end_date': None,
            'total_records': 0,
        }
        classify_semantic_intent.return_value = {
            'intent': 'unsupported',
            'confidence': 0.0,
            'supported': False,
            'source': 'semantic_llm_unavailable',
        }

        response = self.client.post(
            '/api/chatbot/ask/',
            {'question': 'What is the CPU of prod-server-07 on June 16?'},
            format='json',
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['intent'], 'temporarily_unavailable')
        self.assertIn('temporarily waiting', response.data['answer'])
        self.assertNotIn('not available in ServerSense', response.data['answer'])
