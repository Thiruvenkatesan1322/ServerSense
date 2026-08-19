"""
Vector Database Service for ServerSense AI Performance Monitoring.

Backend-agnostic: pattern matching, anomaly detection, root-cause retrieval and
time-series pattern recall run against whichever vector store the master mode
switch selects (Qdrant in 'new' mode, ChromaDB in 'old' mode) using whichever
embedding provider is active (GitHub text-embedding-3-small in 'new' mode,
Ollama nomic-embed-text in 'old' mode).

See config.SERVERSENSE_MODE. Embeddings and the vector store are reached through
embedding_service and vector_store so this module never talks to a specific
backend directly.
"""
import statistics
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import config
import embedding_service
from vector_store import get_vector_store

# Collection names (shared across both backends).
PERF_COLLECTION = "performance_patterns"
INCIDENT_COLLECTION = "incident_knowledge"
NORMAL_COLLECTION = "normal_patterns"
KNOWLEDGE_COLLECTION = "knowledge_base"
TIMESERIES_COLLECTION = "timeseries_patterns"

# Metrics we summarise for time-series windows.
_TS_METRICS = ("cpu", "memory", "disk_busy", "network_rx", "network_tx",
               "swap_used", "cpu_wait")
_TS_UNITS = {
    "cpu": "%", "memory": "%", "disk_busy": "%", "swap_used": "%",
    "cpu_wait": "%", "network_rx": " KB/s", "network_tx": " KB/s",
}
_TS_LABELS = {
    "cpu": "CPU", "memory": "memory", "disk_busy": "disk busy",
    "network_rx": "network RX", "network_tx": "network TX",
    "swap_used": "swap", "cpu_wait": "CPU I/O wait",
}


def time_of_day_segment(hour: int) -> str:
    """Map an hour (0-23) to a coarse time-of-day segment label."""
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    return "night"


class NmonVectorDB:
    """Service for managing performance patterns and incidents in a vector DB."""

    def __init__(self, host: Optional[str] = None, port: Optional[int] = None):
        """
        Initialise against the active vector store.

        ``host``/``port`` are accepted for backwards compatibility with the old
        ChromaDB signature but are ignored — connection settings now come from
        config (CHROMA_* / QDRANT_*).
        """
        self.store = get_vector_store()
        for name in (PERF_COLLECTION, INCIDENT_COLLECTION, NORMAL_COLLECTION,
                     KNOWLEDGE_COLLECTION, TIMESERIES_COLLECTION):
            self.store.ensure_collection(name)

    # ───────────────────── embeddings ─────────────────────
    def _get_embedding(self, text: str) -> List[float]:
        """Generate an embedding via the active provider."""
        return embedding_service.get_embedding(text)

    def reset_collection(self, name: str):
        """Drop and recreate a collection (used by demo/seed scripts)."""
        return self.store.reset_collection(name)

    def _metrics_to_text(self, metrics: Dict, context: str = "") -> str:
        """Convert a single-point metrics dict to a rich text description."""
        parts = []
        if context:
            parts.append(context)

        cpu = metrics.get('cpu', 0)
        memory = metrics.get('memory', 0)
        disk_busy = metrics.get('disk_busy', 0)
        network_rx = metrics.get('network_rx', 0)
        network_tx = metrics.get('network_tx', 0)
        swap = metrics.get('swap_used', 0)
        cpu_wait = metrics.get('cpu_wait', 0)

        parts.append(f"CPU usage: {cpu:.1f}%")
        parts.append(f"Memory usage: {memory:.1f}%")
        parts.append(f"Disk busy: {disk_busy:.1f}%")
        parts.append(f"Network RX: {network_rx:.1f} KB/s, TX: {network_tx:.1f} KB/s")

        if metrics.get('disk_read', 0) > 0 or metrics.get('disk_write', 0) > 0:
            parts.append(f"Disk read: {metrics.get('disk_read', 0):.1f} KB/s, write: {metrics.get('disk_write', 0):.1f} KB/s")
        if swap > 0:
            parts.append(f"Swap used: {swap:.1f}%")
        if cpu_wait > 0:
            parts.append(f"CPU I/O wait: {cpu_wait:.1f}%")

        # Severity context for better semantic matching.
        if cpu > 90:
            parts.append("Critical CPU load - server is overloaded")
        elif cpu > 70:
            parts.append("High CPU usage - approaching capacity")

        if memory > 90:
            parts.append("Critical memory pressure - risk of OOM")
        elif memory > 75:
            parts.append("High memory usage - consider optimization")

        if disk_busy > 80:
            parts.append("Disk I/O bottleneck detected")

        if swap > 50:
            parts.append("Heavy swap usage - system is paging to disk")
        elif swap > 20:
            parts.append("Moderate swap usage - memory under pressure")

        if cpu_wait > 30:
            parts.append("Severe I/O wait - processes blocked on disk")
        elif cpu_wait > 15:
            parts.append("Elevated I/O wait - disk latency affecting performance")

        # Cross-metric composite descriptions capture relationships between
        # metrics, dramatically improving vector similarity matching.
        if cpu > 70 and memory < 50 and disk_busy < 40:
            parts.append("CPU spike with normal memory and disk — likely compute-bound single-process issue")
        elif cpu > 70 and cpu_wait > 20:
            parts.append("CPU spike with high I/O wait — likely disk bottleneck causing CPU wait")
        elif cpu > 70 and swap > 30:
            parts.append("High CPU with high swap — memory pressure causing paging overhead")
        elif cpu > 70 and network_rx > 2000:
            parts.append("High CPU with heavy network receive — network processing overhead")

        if memory > 75 and swap > 30:
            parts.append("High memory with active swapping — system running out of physical RAM")
        if memory > 80 and cpu < 30:
            parts.append("High memory with low CPU — passive memory accumulation or leak")

        if cpu_wait > 15 and cpu < 40:
            parts.append("Low CPU with high I/O wait — disk-bound workload, not compute-bound")
        if cpu_wait > 20 and disk_busy > 60:
            parts.append("High I/O wait with busy disk — storage subsystem is the bottleneck")

        if disk_busy > 60 and metrics.get('disk_write', 0) > 5000 and cpu < 50:
            parts.append("Heavy disk writes with moderate CPU — write-heavy batch operation")
        if disk_busy > 60 and metrics.get('disk_read', 0) > 5000 and cpu < 50:
            parts.append("Heavy disk reads with moderate CPU — sequential read workload")

        if network_tx > 2000 and cpu < 50 and disk_busy < 40:
            parts.append("High network transmit with low CPU and disk — data transfer or backup egress")
        if network_rx > 2000 and network_tx > 2000:
            parts.append("High bidirectional network traffic — possible replication or sync activity")

        if swap > 40 and memory > 85:
            parts.append("Swap thrashing with near-full memory — system critically low on RAM")

        return ". ".join(parts)

    def create_performance_embedding(self, metrics: Dict, context: str = "") -> List[float]:
        """Create a vector embedding from single-point performance metrics."""
        text = self._metrics_to_text(metrics, context)
        return self._get_embedding(text)

    # ───────────────────── snapshot storage ─────────────────────
    def store_performance_snapshot(self, hostname: str, timestamp: datetime,
                                   metrics: Dict, metadata: Optional[Dict] = None):
        """Store a single performance snapshot in the vector database."""
        embedding = self.create_performance_embedding(
            metrics, context=f"Performance snapshot for server {hostname} at {timestamp}")

        doc = (
            f"Performance snapshot for {hostname} at {timestamp}\n"
            f"CPU: {metrics.get('cpu', 0):.1f}%\n"
            f"Memory: {metrics.get('memory', 0):.1f}%\n"
            f"Disk Busy: {metrics.get('disk_busy', 0):.1f}%\n"
            f"Network RX: {metrics.get('network_rx', 0):.1f} KB/s\n"
            f"Network TX: {metrics.get('network_tx', 0):.1f} KB/s"
        )

        meta = {
            "hostname": hostname,
            "timestamp": timestamp.isoformat(),
            "cpu": float(metrics.get('cpu', 0)),
            "memory": float(metrics.get('memory', 0)),
            "disk_busy": float(metrics.get('disk_busy', 0)),
            "network_rx": float(metrics.get('network_rx', 0)),
            "network_tx": float(metrics.get('network_tx', 0)),
        }
        if metadata:
            meta.update(metadata)

        doc_id = f"{hostname}_{timestamp.isoformat()}"
        self.store.upsert(PERF_COLLECTION, [doc_id], [embedding], [doc], [meta])

    def store_normal_pattern(self, hostname: str, pattern_name: str,
                             metrics: Dict, description: str):
        """Store a known 'normal' performance baseline pattern."""
        embedding = self.create_performance_embedding(
            metrics,
            context=f"Normal baseline pattern '{pattern_name}' for server {hostname}. {description}")

        doc = (
            f"Normal pattern '{pattern_name}' for {hostname}\n{description}\n\n"
            f"Typical metrics:\nCPU: {metrics.get('cpu', 0):.1f}%\n"
            f"Memory: {metrics.get('memory', 0):.1f}%\n"
            f"Disk Busy: {metrics.get('disk_busy', 0):.1f}%\n"
            f"Network RX: {metrics.get('network_rx', 0):.1f} KB/s"
        )
        meta = {
            "hostname": hostname,
            "pattern_name": pattern_name,
            "pattern_type": "normal",
            **{k: float(v) for k, v in metrics.items()},
        }
        doc_id = f"normal_{hostname}_{pattern_name}"
        self.store.upsert(NORMAL_COLLECTION, [doc_id], [embedding], [doc], [meta])

    def store_incident(self, incident_id: str, hostname: str, incident_type: str,
                       description: str, symptoms_metrics: Dict, solution: str,
                       occurred_at: datetime):
        """Store a known incident pattern for future reference."""
        embedding = self.create_performance_embedding(
            symptoms_metrics,
            context=f"Incident: {incident_type} on server {hostname}. {description}. Solution: {solution}")

        doc = (
            f"INCIDENT: {incident_type} on {hostname}\nOccurred: {occurred_at}\n\n"
            f"Description: {description}\n\nSymptoms:\n"
            f"CPU: {symptoms_metrics.get('cpu', 0):.1f}%\n"
            f"Memory: {symptoms_metrics.get('memory', 0):.1f}%\n"
            f"Disk: {symptoms_metrics.get('disk_busy', 0):.1f}%\n"
            f"Network RX: {symptoms_metrics.get('network_rx', 0):.1f} KB/s\n\n"
            f"Solution: {solution}"
        )
        meta = {
            "incident_id": incident_id,
            "hostname": hostname,
            "incident_type": incident_type,
            "occurred_at": occurred_at.isoformat(),
            "solution": solution,
            **{k: float(v) for k, v in symptoms_metrics.items()},
        }
        self.store.upsert(INCIDENT_COLLECTION, [incident_id], [embedding], [doc], [meta])

    # ───────────────────── retrieval ─────────────────────
    def find_similar_patterns(self, current_metrics: Dict,
                              hostname: Optional[str] = None,
                              n_results: int = 5) -> List[Dict]:
        """Find historical snapshots similar to the current metrics."""
        embedding = self.create_performance_embedding(
            current_metrics, context=f"Current metrics for server {hostname or 'unknown'}")
        where = {"hostname": hostname} if hostname else None
        results = self.store.query(PERF_COLLECTION, embedding, n_results, where)
        return [{
            "id": r["id"],
            "similarity": r["similarity"],
            "document": r["document"],
            "metadata": r["metadata"],
        } for r in results]

    def detect_anomaly(self, hostname: str, current_metrics: Dict,
                       threshold: float = 0.7) -> Tuple[bool, float, Optional[Dict]]:
        """Detect whether current metrics are anomalous vs stored normal patterns."""
        embedding = self.create_performance_embedding(
            current_metrics,
            context=f"Current metrics for server {hostname} - checking for anomalies")
        results = self.store.query(
            NORMAL_COLLECTION, embedding, 1, {"hostname": hostname})

        if not results:
            return False, 1.0, None

        top = results[0]
        similarity = top["similarity"]
        is_anomaly = similarity < threshold
        closest_pattern = {
            "pattern_name": top["metadata"].get("pattern_name"),
            "similarity": similarity,
            "document": top["document"],
            "metadata": top["metadata"],
        }
        return is_anomaly, similarity, closest_pattern

    def find_similar_incidents(self, current_metrics: Dict,
                               hostname: Optional[str] = None,
                               n_results: int = 3) -> List[Dict]:
        """Find past incidents with similar symptoms."""
        embedding = self.create_performance_embedding(
            current_metrics,
            context=f"Current metrics for server {hostname or 'unknown'} - finding similar past incidents")
        where = {"hostname": hostname} if hostname else None
        results = self.store.query(INCIDENT_COLLECTION, embedding, n_results, where)
        return [{
            "incident_id": r["id"],
            "similarity": r["similarity"],
            "incident_type": r["metadata"].get("incident_type"),
            "solution": r["metadata"].get("solution"),
            "document": r["document"],
            "metadata": r["metadata"],
        } for r in results]

    # ───────────────────── knowledge base ─────────────────────
    def store_knowledge(self, doc_id: str, title: str, content: str, category: str,
                        hostname: str = "", extra_meta: Optional[Dict] = None):
        """Store a free-text knowledge document for RAG retrieval."""
        text = f"{title}\n{content}"
        embedding = self._get_embedding(text)
        meta = {"title": title, "category": category, "hostname": hostname}
        if extra_meta:
            meta.update({k: v for k, v in extra_meta.items() if v is not None})
        self.store.upsert(KNOWLEDGE_COLLECTION, [doc_id], [embedding], [content], [meta])

    def search_knowledge(self, query: str, n_results: int = 3) -> List[Dict]:
        """Semantic search over the knowledge base collection."""
        if self.store.count(KNOWLEDGE_COLLECTION) == 0:
            return []
        query_embedding = self._get_embedding(query)
        results = self.store.query(KNOWLEDGE_COLLECTION, query_embedding, n_results)
        return [{
            "id": r["id"],
            "relevance": r["similarity"],
            "document": r["document"],
            "metadata": r["metadata"],
        } for r in results]

    def semantic_search(self, query: str,
                        collection_name: str = "performance_patterns",
                        n_results: int = 5) -> List[Dict]:
        """Perform semantic search using a natural-language query."""
        valid = {PERF_COLLECTION, INCIDENT_COLLECTION, NORMAL_COLLECTION,
                 KNOWLEDGE_COLLECTION, TIMESERIES_COLLECTION, "incidents"}
        collection = collection_name if collection_name in valid else PERF_COLLECTION
        if collection == "incidents":
            collection = INCIDENT_COLLECTION
        query_embedding = self._get_embedding(query)
        results = self.store.query(collection, query_embedding, n_results)
        return [{
            "id": r["id"],
            "relevance": r["similarity"],
            "document": r["document"],
            "metadata": r["metadata"],
        } for r in results]

    # ═══════════════════ time-series pattern logic ═══════════════════
    #
    # Instead of embedding only single-point snapshots, we summarise WINDOWS of
    # per-minute data (hourly, time-of-day segments, whole days, …) into a rich
    # temporal description capturing the *shape* over time — averages, peaks,
    # when the peak happened, trend direction, volatility and spikes — plus the
    # time-of-day and day-of-week. This lets the system recall "the afternoon
    # spike is happening again" by matching the shape + timing, not just values.

    def _summarize_series(self, series: List[Dict]) -> Dict:
        """
        Reduce a list of per-point metric dicts into per-metric statistics and
        shape descriptors used for both the embedding text and metadata.
        """
        summary: Dict = {"count": len(series)}
        if not series:
            return summary

        timestamps = [p.get("timestamp") for p in series]

        for metric in _TS_METRICS:
            values = [float(p.get(metric, 0) or 0) for p in series]
            if not any(values):
                continue
            avg = statistics.mean(values)
            mx = max(values)
            mn = min(values)
            std = statistics.pstdev(values) if len(values) > 1 else 0.0

            peak_idx = values.index(mx)
            peak_ts = timestamps[peak_idx] if peak_idx < len(timestamps) else None

            # Trend: compare first third vs last third of the window.
            third = max(1, len(values) // 3)
            first_avg = statistics.mean(values[:third])
            last_avg = statistics.mean(values[-third:])
            if last_avg > first_avg * 1.15 and (last_avg - first_avg) > 2:
                trend = "rising"
            elif last_avg < first_avg * 0.85 and (first_avg - last_avg) > 2:
                trend = "falling"
            else:
                trend = "stable"

            # Spike: a clear transient peak well above the window mean.
            spike = mx > (avg + 2 * std) and mx > max(avg * 1.4, 5)

            summary[metric] = {
                "avg": round(avg, 1),
                "max": round(mx, 1),
                "min": round(mn, 1),
                "std": round(std, 1),
                "trend": trend,
                "spike": bool(spike),
                "peak_ts": peak_ts.isoformat() if hasattr(peak_ts, "isoformat") else None,
                "peak_hour": peak_ts.hour if hasattr(peak_ts, "hour") else None,
            }
        return summary

    def _describe_timeseries_window(self, hostname: str, window_type: str,
                                    start: datetime, end: datetime,
                                    summary: Dict) -> str:
        """Build a natural-language description of a time-series window."""
        seg = "full day" if window_type == "daily" else time_of_day_segment(start.hour)
        dow = start.strftime("%A")
        parts = [
            f"Time-series {window_type} pattern for server {hostname} on {dow} "
            f"{seg} ({start.strftime('%Y-%m-%d %H:%M')} to {end.strftime('%H:%M')}), "
            f"{summary.get('count', 0)} samples."
        ]

        for metric in _TS_METRICS:
            s = summary.get(metric)
            if not s:
                continue
            label = _TS_LABELS[metric]
            unit = _TS_UNITS[metric]
            desc = (f"{label} averaged {s['avg']}{unit} "
                    f"(min {s['min']}{unit}, peak {s['max']}{unit}), {s['trend']} trend")
            if s["spike"]:
                if s.get("peak_hour") is not None:
                    peak_seg = time_of_day_segment(s["peak_hour"])
                    desc += (f", with a spike peaking in the {peak_seg} "
                             f"around {s['peak_hour']:02d}:00")
                else:
                    desc += ", with a transient spike"
            parts.append(desc)

        # Composite temporal narrative — the phrasing users actually ask about.
        cpu = summary.get("cpu")
        if cpu and cpu["spike"]:
            parts.append(
                f"Recurring {seg} {_TS_LABELS['cpu']} spike pattern — "
                f"same shape may repeat at this time of day")
        mem = summary.get("memory")
        if mem and mem["trend"] == "rising":
            parts.append("Memory steadily climbing over the window — possible slow leak or accumulation")
        dbz = summary.get("disk_busy")
        if dbz and dbz["spike"]:
            parts.append(f"Disk I/O spike during the {seg} — batch or backup activity likely")

        return ". ".join(parts)

    def store_timeseries_window(self, hostname: str, window_type: str,
                                start: datetime, end: datetime,
                                series: List[Dict],
                                metadata: Optional[Dict] = None) -> Optional[str]:
        """
        Summarise a window of per-point metrics into a temporal pattern and store
        it in the timeseries_patterns collection.

        Args:
            hostname: Server hostname.
            window_type: 'hourly', 'segment', 'daily', 'snapshot', … (free-form).
            start/end: Window bounds.
            series: List of per-point dicts with metric keys + 'timestamp'.
            metadata: Extra metadata to attach.

        Returns:
            The stored point id, or None if the window was empty.
        """
        prepared = self.prepare_timeseries_point(
            hostname, window_type, start, end, series, metadata)
        if prepared is None:
            return None
        doc_id, text, meta = prepared
        embedding = self._get_embedding(text)
        self.store.upsert(TIMESERIES_COLLECTION, [doc_id], [embedding], [text], [meta])
        return doc_id

    def prepare_timeseries_point(self, hostname: str, window_type: str,
                                 start: datetime, end: datetime,
                                 series: List[Dict],
                                 metadata: Optional[Dict] = None):
        """
        Build (doc_id, description_text, metadata) for a time-series window WITHOUT
        embedding it. Used by batch seeding to embed many windows in one call.

        Returns None if the window is empty.
        """
        if not series:
            return None
        summary = self._summarize_series(series)
        text = self._describe_timeseries_window(hostname, window_type, start, end, summary)

        meta = {
            "hostname": hostname,
            "window_type": window_type,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "hour": start.hour,
            "day_of_week": start.strftime("%A"),
            "tod_segment": "full_day" if window_type == "daily" else time_of_day_segment(start.hour),
            "sample_count": summary.get("count", 0),
        }
        for metric in _TS_METRICS:
            s = summary.get(metric)
            if not s:
                continue
            meta[f"{metric}_avg"] = s["avg"]
            meta[f"{metric}_max"] = s["max"]
            meta[f"{metric}_trend"] = s["trend"]
            meta[f"{metric}_spike"] = s["spike"]
        if metadata:
            meta.update(metadata)

        doc_id = f"ts_{window_type}_{hostname}_{start.isoformat()}"
        return doc_id, text, meta

    def store_timeseries_batch(self, points: List[tuple], batch_size: int = 64) -> int:
        """
        Batch-embed and store many prepared time-series points.

        Args:
            points: list of (doc_id, text, meta) tuples from prepare_timeseries_point.
            batch_size: number of texts to embed per provider call.

        Returns:
            Count of points stored.
        """
        stored = 0
        for i in range(0, len(points), batch_size):
            chunk = points[i:i + batch_size]
            ids = [p[0] for p in chunk]
            texts = [p[1] for p in chunk]
            metas = [p[2] for p in chunk]
            try:
                embeddings = embedding_service.get_embeddings(texts)
                self.store.upsert(TIMESERIES_COLLECTION, ids, embeddings, texts, metas)
                stored += len(chunk)
            except Exception as exc:  # noqa: BLE001
                print(f"[TS BATCH] chunk {i}-{i + len(chunk)} failed, skipping: {exc}")
        return stored


    def find_similar_timeseries(self, description: Optional[str] = None,
                                series: Optional[List[Dict]] = None,
                                hostname: Optional[str] = None,
                                window_type: Optional[str] = None,
                                filters: Optional[Dict] = None,
                                n_results: int = 5) -> List[Dict]:
        """
        Find historical time-series windows whose temporal shape/timing matches
        either a natural-language ``description`` or a live ``series`` window.
        """
        if description:
            query_text = description
        elif series:
            summary = self._summarize_series(series)
            start = series[0].get("timestamp") or datetime.now()
            end = series[-1].get("timestamp") or start
            query_text = self._describe_timeseries_window(
                hostname or "unknown", window_type or "window", start, end, summary)
        else:
            return []

        embedding = self._get_embedding(query_text)
        where = {}
        if hostname:
            where["hostname"] = hostname
        if window_type:
            where["window_type"] = window_type
        if filters:
            where.update(filters)
        results = self.store.query(
            TIMESERIES_COLLECTION, embedding, n_results, where or None)
        return [{
            "id": r["id"],
            "similarity": r["similarity"],
            "document": r["document"],
            "metadata": r["metadata"],
        } for r in results]

    # ───────────────────── stats ─────────────────────
    def get_collection_stats(self) -> Dict:
        """Get statistics about stored data."""
        return {
            "performance_snapshots": self.store.count(PERF_COLLECTION),
            "normal_patterns": self.store.count(NORMAL_COLLECTION),
            "incidents": self.store.count(INCIDENT_COLLECTION),
            "knowledge_base": self.store.count(KNOWLEDGE_COLLECTION),
            "timeseries_patterns": self.store.count(TIMESERIES_COLLECTION),
            "backend": config.VECTOR_DB,
            "embed_provider": config.EMBED_PROVIDER,
            "embedding_dim": config.EMBEDDING_DIM,
            "last_updated": datetime.now().isoformat(),
        }


if __name__ == "__main__":
    print("Initializing ServerSense AI Vector DB Service...")
    print(f"Mode={config.SERVERSENSE_MODE} vector_db={config.VECTOR_DB} "
          f"embed={config.EMBED_PROVIDER} dim={config.EMBEDDING_DIM}")
    vector_db = NmonVectorDB()
    print(f"Collection stats: {vector_db.get_collection_stats()}")
    print("Vector DB Service ready!")
