from datetime import datetime, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase

from nmon_monitor.services import operational_intelligence_service as service
from nmon_monitor.services import statistical_anomaly_service
from vector_db_service import NmonVectorDB


class OperationalIntelligenceAlgorithmsTests(SimpleTestCase):
    def _business_context(self):
        return {
            "hostname": "prod-server-07",
            "team": "Database Team",
            "owners": ["Database Team Owner"],
            "admins": ["Database Team Admin"],
            "workload": "Payment Database",
            "affected_workloads": ["Payment Database", "Payment API"],
            "direct_business_services": [{
                "id": "payments",
                "name": "Payments",
            }],
            "business_services": [{
                "id": "payments",
                "name": "Payments",
                "criticality": "critical",
                "customer_impact": "Customers may be unable to complete payments.",
                "rto_minutes": 30,
                "rpo_minutes": 5,
            }],
            "evidence": {
                "source": "neo4j",
                "hostname": "prod-server-07",
                "summary": "Payment Database supports Payments.",
            },
        }

    @patch.object(statistical_anomaly_service, "_fetch_series")
    def test_statistical_anomaly_detection_skips_warmup_window(self, fetch_series):
        start = datetime(2026, 6, 1)
        fetch_series.return_value = [
            (start + timedelta(hours=hour), 10 + hour * 0.5)
            for hour in range(30)
        ]

        result = statistical_anomaly_service.detect_metric_anomalies(
            "prod-server-01", "disk", window=24
        )

        self.assertTrue(all(
            item["time"] >= start + timedelta(hours=24)
            for item in result["anomalies"]
        ))

    def test_simple_metric_question_does_not_use_temporal_retrieval_or_playbook(self):
        class VectorDbMustNotBeCalled:
            def find_similar_timeseries(self, *args, **kwargs):
                raise AssertionError("simple metric query must not call vector search")

        result = service.build_chat_intelligence_bundle(
            "Show CPU performance for prod-server-02 on June 13.",
            "prod-server-02",
            "metric",
            ["cpu"],
            vector_db=VectorDbMustNotBeCalled(),
        )

        self.assertEqual(result, {})
        self.assertFalse(service.should_use_temporal_retrieval(
            "Show CPU performance for prod-server-02 on June 13.", "metric"
        ))
        self.assertFalse(service.should_use_playbook(
            "Show CPU performance for prod-server-02 on June 13.", "metric"
        ))

    @patch.object(service, "get_server_business_context")
    def test_rising_trend_adds_potential_business_impact(self, graph_context):
        graph_context.return_value = self._business_context()

        bundle = service.attach_business_context(
            {"forecasts": [{"metric": "memory", "direction": "increasing"}]},
            "prod-server-07",
            "trend",
        )
        answer = service.enrich_answer_with_business_context(
            "Memory is increasing.", bundle
        )

        self.assertEqual(
            bundle["business_context"]["impact_basis"], "potential_risk"
        )
        self.assertIn("Potential business impact", answer)
        self.assertIn("Payment Database", answer)
        self.assertIn("Database Team", answer)
        self.assertIn("RTO 30 min", answer)
        self.assertEqual(bundle["evidence_citations"][-1]["source"], "neo4j")

    @patch.object(service, "get_server_business_context")
    def test_measured_episode_uses_incident_exposure_boundary(self, graph_context):
        graph_context.return_value = self._business_context()

        bundle = service.attach_business_context(
            {"episodes": [{"metric": "memory", "severity": "high"}]},
            "prod-server-07",
            "alerts",
        )
        answer = service.enrich_answer_with_business_context(
            "A memory anomaly was observed.", bundle
        )

        self.assertEqual(
            bundle["business_context"]["impact_basis"],
            "measured_technical_incident",
        )
        self.assertIn("Measured technical incident exposure", answer)
        self.assertIn("not confirmed customer impact", answer)

    def test_metric_assessments_are_concise_and_threshold_based(self):
        assessments = service.assess_metric_observations({
            "cpu": {"average": 35, "peak": 55, "events": 0},
            "disk": {"average": 76, "peak": 96, "events": 12},
            "network": {"average": 1200, "peak": 1200, "events": 3},
        })
        by_metric = {item["metric"]: item for item in assessments}

        self.assertEqual(by_metric["cpu"]["severity"], "normal")
        self.assertIn("not indicated", by_metric["cpu"]["impact"])
        self.assertEqual(by_metric["disk"]["severity"], "high")
        self.assertIn("I/O wait", by_metric["disk"]["impact"])
        self.assertEqual(by_metric["network"]["severity"], "elevated")
        self.assertIn("latency", by_metric["network"]["impact"])

    @patch.object(service, "get_server_business_context")
    def test_high_metric_adds_only_compact_mapped_exposure(self, graph_context):
        graph_context.return_value = self._business_context()

        bundle = service.attach_metric_interpretation(
            {},
            "prod-server-07",
            {"cpu": {"average": 86, "peak": 98, "events": 4}},
        )
        answer = service.enrich_metric_answer("CPU metrics.", bundle)
        full_context = service.format_business_context(bundle)

        self.assertIn("Metric Interpretation", answer)
        self.assertIn("CPU — high", answer)
        self.assertIn("Mapped exposure", answer)
        self.assertIn("potential exposure, not confirmed business impact", answer)
        self.assertEqual(
            bundle["business_context"]["display_mode"], "compact_metric"
        )
        self.assertEqual(full_context, "")

    @patch.object(service, "get_server_business_context")
    def test_normal_metric_does_not_query_neo4j(self, graph_context):
        bundle = service.attach_metric_interpretation(
            {},
            "prod-server-07",
            {"cpu": {"average": 25, "peak": 50, "events": 0}},
        )

        graph_context.assert_not_called()
        self.assertNotIn("business_context", bundle)
        self.assertEqual(bundle["metric_assessments"][0]["severity"], "normal")

    @patch.object(
        service,
        "get_server_business_context",
        side_effect=RuntimeError("Neo4j unavailable"),
    )
    def test_graph_outage_does_not_break_metric_intelligence(self, _context):
        bundle = {"forecasts": [{"metric": "memory"}]}

        result = service.attach_business_context(
            bundle, "prod-server-07", "forecast"
        )

        self.assertIs(result, bundle)
        self.assertNotIn("business_context", result)
        self.assertIn("Neo4j unavailable", result["knowledge_graph_unavailable"])

    def test_compound_question_uses_governed_playbook(self):
        result = service.build_chat_intelligence_bundle(
            "Show CPU performance for prod-server-02 and recommend what I should do.",
            "prod-server-02",
            "compound",
            ["cpu"],
            vector_db=object(),
        )

        self.assertEqual(result["playbook"]["incident_type"], "cpu_spike")
        self.assertTrue(result["playbook"]["approval_required"])

    def test_daily_timeseries_point_is_labeled_full_day_not_night(self):
        vector_db = object.__new__(NmonVectorDB)
        start = datetime(2026, 6, 13, 0, 0)
        series = [
            {"timestamp": start + timedelta(hours=hour), "cpu": 20 + hour}
            for hour in range(24)
        ]

        _doc_id, text, metadata = vector_db.prepare_timeseries_point(
            "prod-server-02", "daily", start, start + timedelta(hours=23), series
        )

        self.assertEqual(metadata["tod_segment"], "full_day")
        self.assertIn("full day", text)
        self.assertNotIn("Tuesday night", text)

    def test_range_only_baseline_question_returns_reference_range(self):
        question = "What is the normal range for disk on prod-server-09 at night?"
        self.assertEqual(service.requested_time_segment(question), "night")
        self.assertIsNone(service.requested_percentage(question))

        baseline = {
            "unit": "%",
            "overall": {"count": 10, "mean": 20, "std": 4},
            "segment": {"night": {"count": 5, "mean": 18, "p95": 25, "min": 10, "max": 31}},
            "weekday": {},
        }
        assessment = {
            "metric": "disk", "segment": "night", "observed": None,
            "unit": "%", "mean": 18, "p95": 25, "count": 5,
            "classification": "reference_range",
            "statement": "The expected night range is 10–25%; average 18% and observed maximum 31%.",
        }
        answer = service.format_baseline_answer(
            "prod-server-09",
            {"time_aware_baselines": {"disk": baseline}, "baseline_assessments": [assessment]},
        )
        self.assertIn("Expected range", answer)
        self.assertIn("night", answer)

    def test_peak_baseline_question_returns_direct_abnormal_verdict(self):
        question = "Is the CPU spike in the morning for prod-server-06 normal or abnormal?"
        self.assertTrue(service.requested_peak_baseline_verdict(question))

        answer = service.format_baseline_answer("prod-server-06", {
            "baseline_assessments": [{
                "metric": "cpu", "segment": "morning", "observed": 56.71,
                "unit": "%", "mean": 19.21, "p95": 27.44, "count": 210,
                "classification": "above_expected_range",
                "statement": (
                    "The observed peak of 56.7% is above the morning p95 of 27.44% "
                    "and is abnormal for this time segment."
                ),
            }],
        })

        self.assertIn("No - abnormal", answer)
        self.assertIn("56.7%", answer)
        self.assertIn("27.44%", answer)

    def test_time_aware_baselines_group_hour_weekday_and_segment(self):
        rows = [
            {"time": datetime(2026, 6, 1, 14), "value": 40},
            {"time": datetime(2026, 6, 8, 14), "value": 60},
            {"time": datetime(2026, 6, 1, 2), "value": 10},
        ]

        result = service.calculate_time_aware_baselines(rows)

        self.assertEqual(result["hour"]["14"]["mean"], 50.0)
        self.assertEqual(result["weekday"]["Monday"]["count"], 3)
        self.assertEqual(result["segment"]["afternoon"]["p95"], 60.0)
        self.assertEqual(result["segment"]["night"]["mean"], 10.0)

    def test_anomaly_points_are_clustered_into_episodes(self):
        start = datetime(2026, 6, 13, 14)
        result = {
            "metric": "cpu",
            "label": "CPU utilisation",
            "unit": "%",
            "anomalies": [
                {"time": start, "value": 84, "z": 3.4, "baseline": 42, "direction": "spike", "severity": "moderate"},
                {"time": start + timedelta(hours=1), "value": 96, "z": 5.2, "baseline": 43, "direction": "spike", "severity": "critical"},
                {"time": start + timedelta(hours=5), "value": 89, "z": 4.1, "baseline": 45, "direction": "spike", "severity": "high"},
            ],
        }

        episodes = service.cluster_anomaly_episodes(result, max_gap_hours=2)

        self.assertEqual(len(episodes), 2)
        self.assertEqual(episodes[0]["samples"], 2)
        self.assertEqual(episodes[0]["severity"], "critical")
        self.assertEqual(episodes[0]["peak_value"], 96)
        self.assertEqual(episodes[0]["duration_minutes"], 60)

    def test_recurrence_aggregates_matching_temporal_windows(self):
        matches = []
        for day in (6, 13, 20):
            matches.append({
                "similarity": 0.72,
                "document": "Saturday afternoon CPU spike",
                "metadata": {
                    "hostname": "prod-server-02",
                    "window_type": "segment",
                    "tod_segment": "afternoon",
                    "day_of_week": "Saturday",
                    "start": f"2026-06-{day:02d}T12:00:00",
                    "cpu_spike": True,
                    "cpu_max": 92,
                },
            })

        recurrence = service.analyze_pattern_recurrence(matches)

        self.assertEqual(recurrence[0]["frequency"], 3)
        self.assertEqual(recurrence[0]["severity"], "critical")
        self.assertEqual(recurrence[0]["spike_metrics"], ["cpu"])
        self.assertEqual(recurrence[0]["time_segment"], "afternoon")

    def test_network_recurrence_uses_rx_tx_spike_metadata(self):
        matches = [{
            "similarity": 0.81,
            "document": "Network saturation window",
            "metadata": {
                "hostname": "prod-server-06",
                "window_type": "segment",
                "tod_segment": "afternoon",
                "day_of_week": "Wednesday",
                "start": "2026-06-03T12:00:00",
                "network_rx_spike": True,
                "network_tx_spike": True,
                "network_rx_max": 42000,
                "network_tx_max": 38000,
            },
        }]

        recurrence = service.analyze_pattern_recurrence(matches)

        self.assertEqual(recurrence[0]["spike_metrics"], ["network"])
        self.assertEqual(recurrence[0]["max_values"]["network"], 80000)
        self.assertEqual(recurrence[0]["severity"], "critical")

    def test_citations_and_playbook_are_structured(self):
        match = {
            "similarity": 0.821,
            "document": "CPU spike with normal disk and network.",
            "metadata": {
                "hostname": "prod-server-02",
                "start": "2026-06-13T12:00:00",
                "end": "2026-06-13T16:00:00",
                "window_type": "segment",
                "tod_segment": "afternoon",
            },
        }

        citations = service.build_evidence_citations("prod-server-02", [match])
        playbook = service.select_playbook("cpu_spike", 0.821)

        self.assertEqual(citations[0]["source"], "timeseries_patterns")
        self.assertEqual(citations[0]["similarity"], 0.821)
        self.assertTrue(playbook["approval_required"])
        self.assertEqual(playbook["incident_type"], "cpu_spike")
        self.assertIn("verify", playbook)

    def test_negative_alert_without_evidence_does_not_return_playbook(self):
        class EmptyVectorDb:
            def find_similar_timeseries(self, *args, **kwargs):
                return []

        with patch.object(service, "get_incident_episodes", return_value=[]), patch.object(
            service, "get_time_aware_baselines",
            return_value={
                "hostname": "prod-server-10", "metric": "disk", "unit": "%",
                "overall": {"count": 720, "mean": 23.8, "std": 8.9},
                "hour": {}, "weekday": {}, "segment": {},
            },
        ):
            bundle = service.build_chat_intelligence_bundle(
                "Did prod-server-10 experience disk saturation?",
                "prod-server-10", "alerts", ["disk"], vector_db=EmptyVectorDb(),
            )

        self.assertNotIn("playbook", bundle)

    def test_recurrence_intent_triggers_retrieval_without_pattern_word(self):
        class RecordingVectorDb:
            called = False

            def find_similar_timeseries(self, *args, **kwargs):
                self.called = True
                return [{
                    "similarity": 0.8,
                    "document": "Nightly disk spike",
                    "metadata": {
                        "hostname": "prod-server-09",
                        "window_type": "segment",
                        "tod_segment": "night",
                        "day_of_week": "Sunday",
                        "start": "2026-06-07T00:00:00",
                        "end": "2026-06-07T04:50:00",
                        "disk_busy_spike": True,
                        "disk_busy_max": 95,
                    },
                }]

        vector_db = RecordingVectorDb()
        bundle = service.build_chat_intelligence_bundle(
            "How often did prod-server-09 have nightly disk spikes?",
            "prod-server-09", "recurrence", ["disk"], vector_db=vector_db,
        )

        self.assertTrue(vector_db.called)
        self.assertTrue(bundle["recurrence"])
        self.assertEqual(bundle["recurrence"][0]["time_segment"], "night")

    def test_historical_search_filters_stable_cpu_and_rising_memory(self):
        question = "Find stable CPU with increasing memory on prod server 4"
        constraints = service.temporal_match_constraints(question)
        matches = [
            {"metadata": {"cpu_trend": "stable", "memory_trend": "rising"}},
            {"metadata": {"cpu_trend": "rising", "memory_trend": "rising"}},
            {"metadata": {"cpu_trend": "stable", "memory_trend": "stable"}},
        ]

        filtered = service.filter_temporal_matches(matches, constraints)

        self.assertEqual(
            constraints,
            {"cpu_trend": "stable", "memory_trend": "rising"},
        )
        self.assertEqual(len(filtered), 1)

    def test_historical_search_no_match_explains_constraints_and_nearest(self):
        answer = service.format_historical_search_answer(
            "prod-server-04",
            {
                "pattern_matches": [],
                "search_constraints": {
                    "cpu_trend": "stable", "memory_trend": "rising"
                },
                "near_matches": [{
                    "similarity": 0.75,
                    "metadata": {
                        "start": "2026-06-01T05:00:00",
                        "end": "2026-06-01T11:50:00",
                        "cpu_trend": "rising",
                        "memory_trend": "rising",
                    },
                }],
            },
        )
        self.assertIn("No exact historical windows", answer)
        self.assertIn("cpu=stable", answer)
        self.assertIn("memory=rising", answer)
        self.assertIn("Closest available windows", answer)

    def test_root_cause_answer_leads_with_requested_metric_pair(self):
        bundle = {
            "root_cause_timeline": {
                "drivers": [
                    {
                        "a": "cpu", "a_label": "CPU utilisation",
                        "b": "memory", "b_label": "Memory used",
                        "r": 0.77, "strength": "strong",
                        "lead_label": None, "lead_hours": 0,
                    },
                    {
                        "a": "cpu_wait", "a_label": "CPU I/O wait",
                        "b": "disk", "b_label": "Disk busy",
                        "r": 0.31, "strength": "weak",
                        "lead_label": "Disk busy", "lead_hours": 1,
                    },
                ],
                "episodes": [],
            },
        }

        disk_answer = service.format_root_cause_answer(
            "prod-server-09", bundle, ["cpu", "disk"],
            "Did disk pressure lead CPU wait on prod-server-09?",
        )
        together_answer = service.format_root_cause_answer(
            "prod-server-07", bundle, ["cpu", "memory"],
            "Are CPU and memory increasing together on prod-server-07?",
        )

        self.assertIn("**Direct verdict:** No", disk_answer)
        self.assertIn("Disk busy leads by approximately 1 hour", disk_answer)
        self.assertIn("**Direct verdict:** Yes", together_answer)
        self.assertIn("CPU utilisation and Memory used", together_answer)
