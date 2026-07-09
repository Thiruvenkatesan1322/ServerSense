"""
Vector Database Service for ServerSense AI Performance Monitoring
Uses ChromaDB for intelligent pattern matching, anomaly detection, and root cause analysis.
Embedding Model: nomic-embed-text (768 dimensions, runs offline via Ollama)
"""
import chromadb
import numpy as np
from datetime import datetime, timedelta
from typing import List, Dict, Tuple, Optional
import json
import os
import ollama

# Disable ChromaDB telemetry for offline operation
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_TELEMETRY"] = "False"

# Embedding model configuration
EMBEDDING_MODEL = "nomic-embed-text"
EMBEDDING_DIMENSIONS = 768


class NmonVectorDB:
    """Service for managing performance patterns and incidents in ChromaDB."""
    
    def __init__(self, host: str = "localhost", port: int = 8000):
        """Initialize ChromaDB client with telemetry disabled."""
        self.client = chromadb.HttpClient(
            host=host, 
            port=port,
            settings=chromadb.Settings(anonymized_telemetry=False)
        )
        
        # Create collections
        self.performance_collection = self._get_or_create_collection("performance_patterns")
        self.incident_collection = self._get_or_create_collection("incident_knowledge")
        self.normal_patterns_collection = self._get_or_create_collection("normal_patterns")
        # Knowledge base for capacity insights & anomaly explanations (RAG enrichment)
        self.knowledge_collection = self._get_or_create_collection("knowledge_base")
        
    def _get_or_create_collection(self, name: str):
        """Get or create a ChromaDB collection with cosine distance."""
        return self.client.get_or_create_collection(
            name=name,
            metadata={"hnsw:space": "cosine"}
        )
    
    def _get_embedding(self, text: str) -> List[float]:
        """
        Generate embedding using nomic-embed-text via Ollama (offline).
        
        Args:
            text: Text description to embed
            
        Returns:
            768-dimensional embedding vector
        """
        response = ollama.embeddings(
            model=EMBEDDING_MODEL,
            prompt=text
        )
        return response['embedding']
    
    def _metrics_to_text(self, metrics: Dict, context: str = "") -> str:
        """
        Convert metrics dict to a rich text description for embedding.
        
        Args:
            metrics: Performance metrics dictionary
            context: Additional context (hostname, timestamp, etc.)
            
        Returns:
            Text description suitable for embedding
        """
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
        
        # Add severity context for better semantic matching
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
        
        # ── Cross-metric composite pattern descriptions ──
        # These semantic descriptions dramatically improve vector similarity matching
        # by capturing the *relationship* between metrics, not just individual values.
        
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
        """
        Create a vector embedding from performance metrics using nomic-embed-text.
        
        Args:
            metrics: Dict with keys: cpu, memory, disk_busy, network_rx, network_tx, etc.
            context: Optional context string (hostname, timestamp)
        
        Returns:
            768-dimensional embedding vector
        """
        text = self._metrics_to_text(metrics, context)
        return self._get_embedding(text)
    
    def store_performance_snapshot(
        self, 
        hostname: str, 
        timestamp: datetime,
        metrics: Dict,
        metadata: Optional[Dict] = None
    ):
        """
        Store a performance snapshot in the vector database.
        
        Args:
            hostname: Server hostname
            timestamp: Time of the snapshot
            metrics: Performance metrics dict
            metadata: Additional metadata (workload type, alerts, etc.)
        """
        embedding = self.create_performance_embedding(metrics, context=f"Performance snapshot for server {hostname} at {timestamp}")
        
        # Create document description
        doc = f"""Performance snapshot for {hostname} at {timestamp}
CPU: {metrics.get('cpu', 0):.1f}%
Memory: {metrics.get('memory', 0):.1f}%
Disk Busy: {metrics.get('disk_busy', 0):.1f}%
Network RX: {metrics.get('network_rx', 0):.1f} KB/s
Network TX: {metrics.get('network_tx', 0):.1f} KB/s"""
        
        # Prepare metadata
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
        
        # Store in ChromaDB
        doc_id = f"{hostname}_{timestamp.isoformat()}"
        
        self.performance_collection.add(
            embeddings=[embedding],
            documents=[doc],
            metadatas=[meta],
            ids=[doc_id]
        )
    
    def store_normal_pattern(
        self,
        hostname: str,
        pattern_name: str,
        metrics: Dict,
        description: str
    ):
        """
        Store a known "normal" performance pattern.
        
        Args:
            hostname: Server hostname
            pattern_name: Name of the pattern (e.g., "weekday_peak", "weekend_quiet")
            metrics: Average metrics for this pattern
            description: Human-readable description
        """
        embedding = self.create_performance_embedding(metrics, context=f"Normal baseline pattern '{pattern_name}' for server {hostname}. {description}")
        
        doc = f"""Normal pattern '{pattern_name}' for {hostname}
{description}

Typical metrics:
CPU: {metrics.get('cpu', 0):.1f}%
Memory: {metrics.get('memory', 0):.1f}%
Disk Busy: {metrics.get('disk_busy', 0):.1f}%
Network RX: {metrics.get('network_rx', 0):.1f} KB/s"""
        
        meta = {
            "hostname": hostname,
            "pattern_name": pattern_name,
            "pattern_type": "normal",
            **{k: float(v) for k, v in metrics.items()}
        }
        
        doc_id = f"normal_{hostname}_{pattern_name}"
        
        self.normal_patterns_collection.add(
            embeddings=[embedding],
            documents=[doc],
            metadatas=[meta],
            ids=[doc_id]
        )
    
    def store_incident(
        self,
        incident_id: str,
        hostname: str,
        incident_type: str,
        description: str,
        symptoms_metrics: Dict,
        solution: str,
        occurred_at: datetime
    ):
        """
        Store a known incident pattern for future reference.
        
        Args:
            incident_id: Unique incident identifier
            hostname: Server where incident occurred
            incident_type: Type of incident (e.g., "memory_leak", "cpu_spike")
            description: Detailed description
            symptoms_metrics: Metrics when incident occurred
            solution: How it was resolved
            occurred_at: When it happened
        """
        embedding = self.create_performance_embedding(symptoms_metrics, context=f"Incident: {incident_type} on server {hostname}. {description}. Solution: {solution}")
        
        doc = f"""INCIDENT: {incident_type} on {hostname}
Occurred: {occurred_at}

Description: {description}

Symptoms:
CPU: {symptoms_metrics.get('cpu', 0):.1f}%
Memory: {symptoms_metrics.get('memory', 0):.1f}%
Disk: {symptoms_metrics.get('disk_busy', 0):.1f}%
Network RX: {symptoms_metrics.get('network_rx', 0):.1f} KB/s

Solution: {solution}"""
        
        meta = {
            "incident_id": incident_id,
            "hostname": hostname,
            "incident_type": incident_type,
            "occurred_at": occurred_at.isoformat(),
            "solution": solution,
            **{k: float(v) for k, v in symptoms_metrics.items()}
        }
        
        self.incident_collection.add(
            embeddings=[embedding],
            documents=[doc],
            metadatas=[meta],
            ids=[incident_id]
        )
    
    def find_similar_patterns(
        self,
        current_metrics: Dict,
        hostname: Optional[str] = None,
        n_results: int = 5
    ) -> List[Dict]:
        """
        Find historical patterns similar to current metrics.
        
        Args:
            current_metrics: Current performance metrics
            hostname: Filter by hostname (optional)
            n_results: Number of results to return
        
        Returns:
            List of similar patterns with metadata
        """
        embedding = self.create_performance_embedding(current_metrics, context=f"Current metrics for server {hostname or 'unknown'}")
        
        where_filter = {"hostname": hostname} if hostname else None
        
        results = self.performance_collection.query(
            query_embeddings=[embedding],
            n_results=n_results,
            where=where_filter
        )
        
        similar_patterns = []
        for i in range(len(results['ids'][0])):
            similar_patterns.append({
                "id": results['ids'][0][i],
                "similarity": 1 - results['distances'][0][i],  # Convert distance to similarity
                "document": results['documents'][0][i],
                "metadata": results['metadatas'][0][i]
            })
        
        return similar_patterns
    
    def detect_anomaly(
        self,
        hostname: str,
        current_metrics: Dict,
        threshold: float = 0.7
    ) -> Tuple[bool, float, Optional[Dict]]:
        """
        Detect if current metrics are anomalous compared to normal patterns.
        
        Args:
            hostname: Server hostname
            current_metrics: Current performance metrics
            threshold: Similarity threshold (below this = anomaly)
        
        Returns:
            Tuple of (is_anomaly, similarity_score, closest_normal_pattern)
        """
        embedding = self.create_performance_embedding(current_metrics, context=f"Current metrics for server {hostname} - checking for anomalies")
        results = self.normal_patterns_collection.query(
            query_embeddings=[embedding],
            n_results=1,
            where={"hostname": hostname}
        )
        
        if not results['ids'][0]:
            # No normal patterns stored yet
            return False, 1.0, None
        
        similarity = 1 - results['distances'][0][0]
        is_anomaly = similarity < threshold
        
        closest_pattern = {
            "pattern_name": results['metadatas'][0][0].get('pattern_name'),
            "similarity": similarity,
            "document": results['documents'][0][0],
            "metadata": results['metadatas'][0][0]
        }
        
        return is_anomaly, similarity, closest_pattern
    
    def find_similar_incidents(
        self,
        current_metrics: Dict,
        hostname: Optional[str] = None,
        n_results: int = 3
    ) -> List[Dict]:
        """
        Find past incidents with similar symptoms.
        
        Args:
            current_metrics: Current performance metrics
            hostname: Filter by hostname (optional)
            n_results: Number of results to return
        
        Returns:
            List of similar incidents with solutions
        """
        embedding = self.create_performance_embedding(current_metrics, context=f"Current metrics for server {hostname or 'unknown'} - finding similar past incidents")
        
        where_filter = {"hostname": hostname} if hostname else None
        
        results = self.incident_collection.query(
            query_embeddings=[embedding],
            n_results=n_results,
            where=where_filter
        )
        
        similar_incidents = []
        for i in range(len(results['ids'][0])):
            similar_incidents.append({
                "incident_id": results['ids'][0][i],
                "similarity": 1 - results['distances'][0][i],
                "incident_type": results['metadatas'][0][i].get('incident_type'),
                "solution": results['metadatas'][0][i].get('solution'),
                "document": results['documents'][0][i],
                "metadata": results['metadatas'][0][i]
            })
        
        return similar_incidents
    
    def store_knowledge(
        self,
        doc_id: str,
        title: str,
        content: str,
        category: str,
        hostname: str = "",
        extra_meta: Optional[Dict] = None
    ):
        """
        Store a free-text knowledge document (capacity insight, anomaly
        explanation, best practice) for RAG retrieval.
        """
        text = f"{title}\n{content}"
        embedding = self._get_embedding(text)
        meta = {"title": title, "category": category, "hostname": hostname}
        if extra_meta:
            meta.update({k: v for k, v in extra_meta.items() if v is not None})
        self.knowledge_collection.add(
            embeddings=[embedding],
            documents=[content],
            metadatas=[meta],
            ids=[doc_id]
        )
    
    def search_knowledge(self, query: str, n_results: int = 3) -> List[Dict]:
        """Semantic search over the knowledge base collection."""
        if self.knowledge_collection.count() == 0:
            return []
        query_embedding = self._get_embedding(query)
        results = self.knowledge_collection.query(
            query_embeddings=[query_embedding],
            n_results=min(n_results, self.knowledge_collection.count())
        )
        matches = []
        for i in range(len(results['ids'][0])):
            matches.append({
                "id": results['ids'][0][i],
                "relevance": 1 - results['distances'][0][i],
                "document": results['documents'][0][i],
                "metadata": results['metadatas'][0][i],
            })
        return matches
    
    def semantic_search(
        self,
        query: str,
        collection_name: str = "performance_patterns",
        n_results: int = 5
    ) -> List[Dict]:
        """
        Perform semantic search using natural language query.
        
        Args:
            query: Natural language query
            collection_name: Which collection to search
            n_results: Number of results
        
        Returns:
            List of matching documents
        """
        collection_map = {
            "performance_patterns": self.performance_collection,
            "incidents": self.incident_collection,
            "normal_patterns": self.normal_patterns_collection,
            "knowledge_base": self.knowledge_collection
        }
        
        collection = collection_map.get(collection_name, self.performance_collection)
        
        # Use nomic-embed-text for semantic search
        query_embedding = self._get_embedding(query)
        
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results
        )
        
        matches = []
        for i in range(len(results['ids'][0])):
            matches.append({
                "id": results['ids'][0][i],
                "relevance": 1 - results['distances'][0][i],
                "document": results['documents'][0][i],
                "metadata": results['metadatas'][0][i]
            })
        
        return matches
    
    def get_collection_stats(self) -> Dict:
        """Get statistics about stored data."""
        return {
            "performance_snapshots": self.performance_collection.count(),
            "normal_patterns": self.normal_patterns_collection.count(),
            "incidents": self.incident_collection.count(),
            "knowledge_base": self.knowledge_collection.count(),
            "last_updated": datetime.now().isoformat()
        }


if __name__ == "__main__":
    # Test the service
    print("Initializing ServerSense AI Vector DB Service...")
    vector_db = NmonVectorDB()
    
    print(f"Collection stats: {vector_db.get_collection_stats()}")
    print("Vector DB Service ready!")
