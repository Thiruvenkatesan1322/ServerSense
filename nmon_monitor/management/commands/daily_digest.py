"""
Management command: generate an executive daily digest for the fleet.

Usage:
    python manage.py daily_digest
    python manage.py daily_digest --days 1 --out temp_exports

Combines the statistical anomaly detector, the seasonality-aware forecaster
and the LLM to produce a concise, executive-level summary of fleet health,
notable anomalies and capacity risks. Writes a Markdown file and prints it.
"""
import os
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db.models import Avg, Max

from nmon_monitor.models import (
    NmonDailySummary, NmonCpuAnalytics, NmonMemoryAnalytics,
)
from nmon_monitor.services import statistical_anomaly_service as anomaly_svc
from nmon_monitor.services import forecast_service

import config
import llm_client

try:
    import ollama
    _OLLAMA_OK = True
except Exception:
    _OLLAMA_OK = False

# Cloud providers do not require a local Ollama installation.
_LLM_OK = config.LLM_PROVIDER in {'github', 'groq'} or (
    config.LLM_PROVIDER == 'local' and _OLLAMA_OK
)

LLM_MODEL = "gemma3:1b-it-q4_K_M"


class Command(BaseCommand):
    help = "Generate an executive daily digest of fleet health, anomalies and capacity risks."

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=1,
                            help='Lookback window in days for anomaly scan (default 1).')
        parser.add_argument('--out', type=str, default='temp_exports',
                            help='Output directory for the digest file.')
        parser.add_argument('--no-llm', action='store_true',
                            help='Skip the LLM narrative (stats only).')

    def handle(self, *args, **opts):
        days = opts['days']
        out_dir = opts['out']
        use_llm = (not opts['no_llm']) and _LLM_OK

        end = timezone.now()
        start = end - timedelta(days=days)

        hostnames = list(
            NmonCpuAnalytics.objects.order_by('hostname')
            .values_list('hostname', flat=True).distinct()
        )
        hostnames.sort()
        if not hostnames:
            self.stdout.write(self.style.WARNING("No servers found."))
            return

        self.stdout.write(f"Scanning {len(hostnames)} servers over last {days} day(s)...")

        fleet_rows = []
        all_anomalies = []
        capacity_risks = []

        for host in hostnames:
            # Recent averages
            cpu_agg = NmonCpuAnalytics.objects.filter(
                hostname=host, time__gte=start
            ).aggregate(
                cpu=Avg('avg_user_pct'), syspct=Avg('avg_sys_pct'),
                wait=Avg('avg_wait_pct'),
            )
            mem_agg = NmonMemoryAnalytics.objects.filter(
                hostname=host, time__gte=start
            ).aggregate(mem=Avg('avg_mem_used_pct'), peak=Max('max_mem_used_pct'))

            cpu_avg = float((cpu_agg['cpu'] or 0) + (cpu_agg['syspct'] or 0) + (cpu_agg['wait'] or 0))
            mem_avg = float(mem_agg['mem'] or 0)
            mem_peak = float(mem_agg['peak'] or 0)

            # Anomalies (statistical)
            results = anomaly_svc.detect_server_anomalies(
                host, metrics=['cpu', 'memory', 'disk'], start_date=start, end_date=end
            )
            host_anom = 0
            for metric, res in results.items():
                for a in res['anomalies']:
                    host_anom += 1
                    all_anomalies.append((host, metric, a))

            # Capacity forecast (cpu + memory + disk)
            for metric in ('cpu', 'memory', 'disk'):
                fc = forecast_service.forecast_metric(host, metric, horizon_hours=24 * 14)
                if fc and fc['eta_text'] and fc['hours_to_threshold'] and fc['hours_to_threshold'] <= 24 * 30:
                    capacity_risks.append((host, metric, fc))

            fleet_rows.append({
                'host': host, 'cpu': cpu_avg, 'mem': mem_avg,
                'mem_peak': mem_peak, 'anomalies': host_anom,
            })

        digest_md = self._render_markdown(
            start, end, fleet_rows, all_anomalies, capacity_risks
        )

        if use_llm:
            narrative = self._llm_narrative(fleet_rows, all_anomalies, capacity_risks)
            if narrative:
                digest_md = f"## Executive Summary\n\n{narrative}\n\n---\n\n" + digest_md

        os.makedirs(out_dir, exist_ok=True)
        fname = f"daily_digest_{end.strftime('%Y%m%d')}.md"
        fpath = os.path.join(out_dir, fname)
        with open(fpath, 'w', encoding='utf-8') as fh:
            fh.write(digest_md)

        self.stdout.write("\n" + digest_md + "\n")
        self.stdout.write(self.style.SUCCESS(f"Digest written to {fpath}"))

    # ------------------------------------------------------------------
    def _render_markdown(self, start, end, fleet_rows, all_anomalies, capacity_risks):
        lines = [
            f"# Fleet Daily Digest",
            f"_Window: {start.strftime('%Y-%m-%d %H:%M')} -> {end.strftime('%Y-%m-%d %H:%M')}_\n",
            "## Fleet Snapshot\n",
            "| Server | Avg CPU% | Avg Mem% | Peak Mem% | Anomalies |",
            "|--------|---------:|---------:|----------:|----------:|",
        ]
        for r in sorted(fleet_rows, key=lambda x: x['cpu'], reverse=True):
            lines.append(
                f"| {r['host']} | {r['cpu']:.1f} | {r['mem']:.1f} | "
                f"{r['mem_peak']:.1f} | {r['anomalies']} |"
            )

        lines.append("\n## Notable Anomalies\n")
        if all_anomalies:
            ranked = sorted(all_anomalies, key=lambda t: abs(t[2]['z']), reverse=True)[:12]
            for host, metric, a in ranked:
                ts = a['time'].strftime('%b %d %H:%M') if hasattr(a['time'], 'strftime') else str(a['time'])
                lines.append(
                    f"- **{host}** {metric}: {a['value']} at {ts} "
                    f"({a['direction']}, {a['z']}sigma, {a['severity']})"
                )
        else:
            lines.append("- None flagged in the window.")

        lines.append("\n## Capacity Risks (next 30 days)\n")
        if capacity_risks:
            for host, metric, fc in sorted(capacity_risks, key=lambda t: t[2]['hours_to_threshold']):
                lines.append(
                    f"- **{host}** {metric}: trending {fc['direction']} "
                    f"({fc['slope_per_day']:+}/day), projected to hit "
                    f"{fc['threshold']}{fc['unit']} in {fc['eta_text']}"
                )
        else:
            lines.append("- No metrics projected to breach thresholds within 30 days.")

        return "\n".join(lines)

    def _llm_narrative(self, fleet_rows, all_anomalies, capacity_risks):
        try:
            busiest = sorted(fleet_rows, key=lambda x: x['cpu'], reverse=True)[:3]
            anom_txt = "; ".join(
                f"{h} {m} {a['direction']} {a['z']}sigma" for h, m, a in
                sorted(all_anomalies, key=lambda t: abs(t[2]['z']), reverse=True)[:5]
            ) or "none"
            risk_txt = "; ".join(
                f"{h} {m} in {fc['eta_text']}" for h, m, fc in capacity_risks[:5]
            ) or "none"
            busy_txt = ", ".join(f"{r['host']} ({r['cpu']:.0f}% CPU)" for r in busiest)

            prompt = (
                "You are an SRE writing a 3-4 sentence executive daily digest for a "
                "server fleet. Be concise, factual, no markdown headers, no emojis.\n\n"
                f"Busiest servers: {busy_txt}\n"
                f"Top anomalies: {anom_txt}\n"
                f"Capacity risks: {risk_txt}\n\n"
                "Write the summary:"
            )
            resp = llm_client.chat(
                model=LLM_MODEL,
                messages=[{'role': 'user', 'content': prompt}],
                options={'temperature': 0.3},
            )
            return resp['message']['content'].strip()
        except Exception as exc:
            self.stdout.write(self.style.WARNING(f"LLM narrative skipped: {exc}"))
            return None
