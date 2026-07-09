"""
Real-time Anomaly Detection Service
Monitors current server performance and detects anomalies using Vector DB
"""
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, timedelta
from vector_db_service import NmonVectorDB
import time
from typing import Dict, List


class AnomalyDetector:
    """Real-time anomaly detection using vector similarity."""
    
    def __init__(self, vector_db: NmonVectorDB):
        """Initialize anomaly detector."""
        self.vector_db = vector_db
        self.anomaly_threshold = 0.70  # Similarity below this = anomaly
        self.incident_similarity_threshold = 0.75  # Match incidents above this
    
    def get_current_metrics(self, cursor, hostname: str) -> Dict:
        """
        Fetch latest performance metrics for a server.
        
        Args:
            cursor: Database cursor
            hostname: Server hostname
        
        Returns:
            Dict of current metrics
        """
        # Get latest CPU metrics
        cursor.execute("""
            SELECT 
                avg_user_pct + avg_sys_pct as cpu,
                avg_wait_pct as cpu_wait,
                avg_idle_pct
            FROM nmon_cpu_analytics
            WHERE hostname = %s
            ORDER BY time DESC
            LIMIT 1
        """, (hostname,))
        cpu_row = cursor.fetchone() or {}
        
        # Get latest memory metrics
        cursor.execute("""
            SELECT 
                avg_mem_used_pct as memory,
                avg_swap_used_pct as swap_used
            FROM nmon_memory_analytics
            WHERE hostname = %s
            ORDER BY time DESC
            LIMIT 1
        """, (hostname,))
        mem_row = cursor.fetchone() or {}
        
        # Get latest disk metrics
        cursor.execute("""
            SELECT 
                AVG(avg_busy_pct) as disk_busy,
                SUM(total_read_mb) as disk_read,
                SUM(total_write_mb) as disk_write
            FROM nmon_disk_analytics
            WHERE hostname = %s
            AND time >= NOW() - INTERVAL '1 hour'
            GROUP BY hostname
        """, (hostname,))
        disk_row = cursor.fetchone() or {}
        
        # Get latest network metrics
        cursor.execute("""
            SELECT 
                AVG(avg_rx_kbs) as network_rx,
                AVG(avg_tx_kbs) as network_tx
            FROM nmon_network_analytics
            WHERE hostname = %s
            AND time >= NOW() - INTERVAL '1 hour'
            GROUP BY hostname
        """, (hostname,))
        net_row = cursor.fetchone() or {}
        
        metrics = {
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
        
        return metrics
    
    def analyze_server(self, cursor, hostname: str) -> Dict:
        """
        Perform comprehensive anomaly analysis for a server.
        
        Args:
            cursor: Database cursor
            hostname: Server hostname
        
        Returns:
            Dict containing analysis results
        """
        print(f"\n{'='*80}")
        print(f"Analyzing {hostname}")
        print(f"{'='*80}")
        
        # Get current metrics
        current_metrics = self.get_current_metrics(cursor, hostname)
        
        print(f"\nCurrent Metrics:")
        print(f"  CPU: {current_metrics['cpu']:.1f}%")
        print(f"  Memory: {current_metrics['memory']:.1f}%")
        print(f"  Disk Busy: {current_metrics['disk_busy']:.1f}%")
        print(f"  Network RX: {current_metrics['network_rx']:.1f} KB/s")
        print(f"  Network TX: {current_metrics['network_tx']:.1f} KB/s")
        
        # 1. Anomaly Detection
        print(f"\n1. ANOMALY DETECTION")
        print(f"   {'-'*76}")
        
        is_anomaly, similarity, normal_pattern = self.vector_db.detect_anomaly(
            hostname=hostname,
            current_metrics=current_metrics,
            threshold=self.anomaly_threshold
        )
        
        if is_anomaly:
            print(f"   ⚠️  ANOMALY DETECTED!")
            print(f"   Similarity to normal patterns: {similarity*100:.1f}%")
            print(f"   Threshold: {self.anomaly_threshold*100:.1f}%")
            if normal_pattern:
                print(f"   Closest normal pattern: {normal_pattern['pattern_name']}")
        else:
            print(f"   ✅ No anomaly detected")
            print(f"   Similarity to normal patterns: {similarity*100:.1f}%")
            if normal_pattern:
                print(f"   Matches pattern: {normal_pattern['pattern_name']}")
        
        # 2. Find Similar Historical Patterns
        print(f"\n2. SIMILAR HISTORICAL PATTERNS")
        print(f"   {'-'*76}")
        
        similar_patterns = self.vector_db.find_similar_patterns(
            current_metrics=current_metrics,
            hostname=hostname,
            n_results=3
        )
        
        if similar_patterns:
            for i, pattern in enumerate(similar_patterns, 1):
                print(f"\n   Match #{i} (Similarity: {pattern['similarity']*100:.1f}%)")
                print(f"   Time: {pattern['metadata'].get('timestamp', 'Unknown')}")
                print(f"   Workload: {pattern['metadata'].get('workload_type', 'Unknown')}")
                print(f"   Metrics: CPU={pattern['metadata'].get('cpu', 0):.1f}%, "
                      f"Mem={pattern['metadata'].get('memory', 0):.1f}%, "
                      f"Disk={pattern['metadata'].get('disk_busy', 0):.1f}%")
        else:
            print(f"   No similar patterns found")
        
        # 3. Check for Similar Incidents
        print(f"\n3. SIMILAR PAST INCIDENTS")
        print(f"   {'-'*76}")
        
        similar_incidents = self.vector_db.find_similar_incidents(
            current_metrics=current_metrics,
            hostname=None,  # Search across all servers
            n_results=3
        )
        
        matched_incidents = [inc for inc in similar_incidents 
                           if inc['similarity'] >= self.incident_similarity_threshold]
        
        if matched_incidents:
            print(f"   ⚠️  Found {len(matched_incidents)} similar incident(s)!")
            for i, incident in enumerate(matched_incidents, 1):
                print(f"\n   Incident #{i} (Similarity: {incident['similarity']*100:.1f}%)")
                print(f"   Type: {incident['incident_type']}")
                print(f"   Server: {incident['metadata'].get('hostname')}")
                print(f"   Occurred: {incident['metadata'].get('occurred_at')}")
                print(f"   Solution: {incident['solution']}")
        else:
            print(f"   ✅ No similar incidents found")
        
        # 4. Recommendations
        print(f"\n4. RECOMMENDATIONS")
        print(f"   {'-'*76}")
        
        recommendations = self._generate_recommendations(
            current_metrics=current_metrics,
            is_anomaly=is_anomaly,
            similar_incidents=matched_incidents
        )
        
        for rec in recommendations:
            print(f"   • {rec}")
        
        # Return analysis results
        return {
            "hostname": hostname,
            "timestamp": datetime.now().isoformat(),
            "current_metrics": current_metrics,
            "is_anomaly": is_anomaly,
            "anomaly_score": similarity,
            "normal_pattern": normal_pattern['pattern_name'] if normal_pattern else None,
            "similar_patterns": similar_patterns,
            "similar_incidents": matched_incidents,
            "recommendations": recommendations
        }
    
    def _generate_recommendations(
        self,
        current_metrics: Dict,
        is_anomaly: bool,
        similar_incidents: List[Dict]
    ) -> List[str]:
        """Generate actionable recommendations."""
        recommendations = []
        
        # Incident-based recommendations
        if similar_incidents:
            for incident in similar_incidents[:2]:  # Top 2 matches
                recommendations.append(
                    f"Similar to '{incident['incident_type']}': {incident['solution']}"
                )
        
        # Metric-based recommendations
        if current_metrics['cpu'] > 80:
            recommendations.append("High CPU usage (>80%) - Investigate top processes, consider scaling")
        
        if current_metrics['memory'] > 85:
            recommendations.append("High memory usage (>85%) - Check for memory leaks, restart services if needed")
        
        if current_metrics['disk_busy'] > 70:
            recommendations.append("High disk I/O (>70%) - Review disk-intensive processes, add indexes if database")
        
        if current_metrics['network_rx'] > 5000 or current_metrics['network_tx'] > 5000:
            recommendations.append("High network traffic - Check for unusual network activity, possible DDoS")
        
        if current_metrics['cpu_wait'] > 20:
            recommendations.append("High CPU wait time (>20%) - Disk I/O bottleneck likely, optimize disk operations")
        
        if current_metrics['swap_used'] > 50:
            recommendations.append("High swap usage (>50%) - Memory shortage, consider adding RAM")
        
        # Anomaly-based recommendations
        if is_anomaly and not similar_incidents:
            recommendations.append("Unusual performance pattern detected - Monitor closely for next 30 minutes")
            recommendations.append("Consider capturing detailed diagnostics (logs, stack traces, network captures)")
        
        if not recommendations:
            recommendations.append("System metrics within normal ranges - No action required")
        
        return recommendations
    
    def analyze_all_servers(self, servers: List[str]) -> List[Dict]:
        """Analyze all servers and return results."""
        conn = psycopg2.connect(
            dbname="nmon_db",
            user="MnsUser",
            password="NMON2026",
            host="localhost",
            port="5432"
        )
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        
        results = []
        for hostname in servers:
            try:
                result = self.analyze_server(cursor, hostname)
                results.append(result)
            except Exception as e:
                print(f"Error analyzing {hostname}: {e}")
        
        cursor.close()
        conn.close()
        
        return results


def main():
    """Main execution function."""
    print("=" * 80)
    print("SERVERSENSE AI REAL-TIME ANOMALY DETECTION")
    print("=" * 80)
    print(f"Started at: {datetime.now()}")
    
    # Initialize Vector DB
    print("\nInitializing Vector Database...")
    vector_db = NmonVectorDB()
    
    # Check if vector DB is populated
    stats = vector_db.get_collection_stats()
    if stats['normal_patterns'] == 0:
        print("\n⚠️  Warning: Vector DB is empty!")
        print("Please run 'python populate_vector_db.py' first to populate the database.")
        return
    
    print(f"✓ Vector DB loaded:")
    print(f"  Normal Patterns: {stats['normal_patterns']}")
    print(f"  Historical Snapshots: {stats['performance_snapshots']}")
    print(f"  Known Incidents: {stats['incidents']}")
    
    # Initialize detector
    detector = AnomalyDetector(vector_db)
    
    # Analyze all servers
    servers = ["Sampleserver1", "Sampleserver2", "Sampleserver3"]
    results = detector.analyze_all_servers(servers)
    
    # Summary
    print(f"\n{'='*80}")
    print("ANALYSIS SUMMARY")
    print(f"{'='*80}")
    
    anomalies_found = sum(1 for r in results if r['is_anomaly'])
    incidents_matched = sum(1 for r in results if r['similar_incidents'])
    
    print(f"\nServers Analyzed: {len(results)}")
    print(f"Anomalies Detected: {anomalies_found}")
    print(f"Servers with Similar Past Incidents: {incidents_matched}")
    
    if anomalies_found > 0:
        print(f"\n⚠️  ACTION REQUIRED on {anomalies_found} server(s)")
        for r in results:
            if r['is_anomaly']:
                print(f"   • {r['hostname']}: Anomaly score {r['anomaly_score']*100:.1f}%")
    else:
        print(f"\n✅ All servers operating normally")
    
    print(f"\n{'='*80}")
    print(f"Analysis completed at: {datetime.now()}")
    print(f"{'='*80}")


if __name__ == "__main__":
    main()
