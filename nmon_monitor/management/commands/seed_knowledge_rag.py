"""
Management command: seed the ChromaDB knowledge_base collection for RAG.

Embeds:
  * Capacity-planning insights (from nmon_capacity_insights), and
  * Notable statistical anomaly explanations (from the anomaly detector),
so the chatbot can retrieve them as grounded context for recommendation,
capacity and root-cause questions.

Usage:
    python manage.py seed_knowledge_rag
    python manage.py seed_knowledge_rag --days 14
"""
import os
import sys
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from nmon_monitor.models import NmonCapacityInsights, NmonCpuAnalytics
from nmon_monitor.services import statistical_anomaly_service as anomaly_svc

# vector_db_service lives at project root
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))))


class Command(BaseCommand):
    help = "Embed capacity insights and anomaly explanations into the ChromaDB knowledge base."

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=14,
                            help='Lookback window for anomaly explanations (default 14).')

    def handle(self, *args, **opts):
        try:
            from vector_db_service import NmonVectorDB
        except Exception as exc:
            self.stderr.write(self.style.ERROR(f"Vector DB unavailable: {exc}"))
            return

        vdb = NmonVectorDB()
        days = opts['days']
        end = timezone.now()
        start = end - timedelta(days=days)

        cap_count = self._seed_capacity(vdb)
        anom_count = self._seed_anomalies(vdb, start, end)

        stats = vdb.get_collection_stats()
        self.stdout.write(self.style.SUCCESS(
            f"Seeded {cap_count} capacity insights + {anom_count} anomaly explanations. "
            f"knowledge_base total = {stats.get('knowledge_base')}"
        ))

    def _seed_capacity(self, vdb):
        count = 0
        for ins in NmonCapacityInsights.objects.all():
            title = f"Capacity insight: {ins.hostname} {ins.metric_type}"
            content = (
                f"Server {ins.hostname} {ins.metric_type}: current average "
                f"{float(ins.current_avg):.1f}%, peak {float(ins.current_peak):.1f}%, "
                f"projected 90-day {float(ins.projected_90day):.1f}%. "
                f"Recommendation: {ins.recommendation}"
            )
            vdb.store_knowledge(
                doc_id=f"cap_{ins.hostname}_{ins.metric_type}",
                title=title, content=content, category="capacity",
                hostname=ins.hostname,
                extra_meta={
                    "metric_type": ins.metric_type,
                    "projected_90day": float(ins.projected_90day),
                },
            )
            count += 1
        return count

    def _seed_anomalies(self, vdb, start, end):
        hostnames = list(
            NmonCpuAnalytics.objects.order_by('hostname')
            .values_list('hostname', flat=True).distinct()
        )
        count = 0
        for host in hostnames:
            results = anomaly_svc.detect_server_anomalies(
                host, metrics=['cpu', 'memory', 'disk', 'network'],
                start_date=start, end_date=end
            )
            for metric, res in results.items():
                # store only the single most extreme anomaly per metric/server
                if not res['anomalies']:
                    continue
                top = max(res['anomalies'], key=lambda a: abs(a['z']))
                ts = top['time']
                ts_txt = ts.strftime('%Y-%m-%d %H:%M') if hasattr(ts, 'strftime') else str(ts)
                title = f"Anomaly: {host} {res['label']}"
                content = (
                    f"On {ts_txt}, {host} {res['label']} showed a {top['direction']} to "
                    f"{top['value']}{res['unit']} ({top['z']} sigma vs ~{top['baseline']}{res['unit']} "
                    f"baseline, severity {top['severity']}). Detected via "
                    f"{', '.join(top['methods'])}. Typical baseline is "
                    f"{res['baseline_mean']}{res['unit']} +/- {res['baseline_std']}{res['unit']}."
                )
                vdb.store_knowledge(
                    doc_id=f"anom_{host}_{metric}_{ts_txt.replace(' ', '_').replace(':', '')}",
                    title=title, content=content, category="anomaly",
                    hostname=host,
                    extra_meta={"metric": metric, "severity": top['severity']},
                )
                count += 1
        return count
