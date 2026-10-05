"""
Django models for NMON Performance Monitoring.
These models map to the existing PostgreSQL + TimescaleDB tables.
"""
from django.db import models


class NmonCpu(models.Model):
    """CPU metrics data."""
    time = models.DateTimeField(primary_key=True)
    hostname = models.CharField(max_length=255)
    cpu_id = models.CharField(max_length=50)
    user_pct = models.DecimalField(max_digits=5, decimal_places=2)
    sys_pct = models.DecimalField(max_digits=5, decimal_places=2)
    wait_pct = models.DecimalField(max_digits=5, decimal_places=2)
    idle_pct = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        db_table = 'nmon_cpu'
        managed = False  # Don't let Django manage this table
        ordering = ['-time']

    def __str__(self):
        return f"{self.hostname} - {self.cpu_id} at {self.time}"


class NmonMemory(models.Model):
    """Memory metrics data."""
    time = models.DateTimeField(primary_key=True)
    hostname = models.CharField(max_length=255)
    memtotal = models.DecimalField(max_digits=12, decimal_places=2)
    memfree = models.DecimalField(max_digits=12, decimal_places=2)
    cached = models.DecimalField(max_digits=12, decimal_places=2)
    swaptotal = models.DecimalField(max_digits=12, decimal_places=2)
    swapfree = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = 'nmon_memory'
        managed = False
        ordering = ['-time']

    def __str__(self):
        return f"{self.hostname} at {self.time}"


class NmonDisk(models.Model):
    """Disk I/O metrics data."""
    time = models.DateTimeField(primary_key=True)
    hostname = models.CharField(max_length=255)
    disk_name = models.CharField(max_length=50)
    busy_pct = models.DecimalField(max_digits=5, decimal_places=2)
    read_kbs = models.DecimalField(max_digits=12, decimal_places=2)
    write_kbs = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = 'nmon_disk'
        managed = False
        ordering = ['-time']

    def __str__(self):
        return f"{self.hostname} - {self.disk_name} at {self.time}"


class NmonNetwork(models.Model):
    """Network metrics data."""
    time = models.DateTimeField(primary_key=True)
    hostname = models.CharField(max_length=255)
    interface = models.CharField(max_length=50)
    read_kbs = models.DecimalField(max_digits=12, decimal_places=2)
    write_kbs = models.DecimalField(max_digits=12, decimal_places=2)
    read_packets = models.IntegerField()
    write_packets = models.IntegerField()

    class Meta:
        db_table = 'nmon_network'
        managed = False
        ordering = ['-time']

    def __str__(self):
        return f"{self.hostname} - {self.interface} at {self.time}"


class NmonCpuAnalytics(models.Model):
    """Hourly CPU analytics."""
    time = models.DateTimeField(primary_key=True)
    hostname = models.CharField(max_length=255)
    avg_user_pct = models.DecimalField(max_digits=5, decimal_places=2)
    avg_sys_pct = models.DecimalField(max_digits=5, decimal_places=2)
    avg_wait_pct = models.DecimalField(max_digits=5, decimal_places=2)
    avg_idle_pct = models.DecimalField(max_digits=5, decimal_places=2)
    cpu_saturation_events = models.IntegerField()
    high_wait_events = models.IntegerField()

    class Meta:
        db_table = 'nmon_cpu_analytics'
        managed = False
        ordering = ['-time']

    def __str__(self):
        return f"{self.hostname} CPU Analytics at {self.time}"


class NmonMemoryAnalytics(models.Model):
    """Hourly memory analytics."""
    time = models.DateTimeField(primary_key=True)
    hostname = models.CharField(max_length=255)
    avg_mem_used_pct = models.DecimalField(max_digits=5, decimal_places=2)
    max_mem_used_pct = models.DecimalField(max_digits=5, decimal_places=2)
    avg_mem_free_mb = models.DecimalField(max_digits=12, decimal_places=2)
    avg_swap_used_pct = models.DecimalField(max_digits=5, decimal_places=2)
    memory_pressure_events = models.IntegerField()
    swap_activity_events = models.IntegerField()

    class Meta:
        db_table = 'nmon_memory_analytics'
        managed = False
        ordering = ['-time']

    def __str__(self):
        return f"{self.hostname} Memory Analytics at {self.time}"


class NmonDiskAnalytics(models.Model):
    """Hourly disk analytics."""
    time = models.DateTimeField(primary_key=True)
    hostname = models.CharField(max_length=255)
    disk_name = models.CharField(max_length=50)
    avg_busy_pct = models.DecimalField(max_digits=5, decimal_places=2)
    max_busy_pct = models.DecimalField(max_digits=5, decimal_places=2)
    total_read_mb = models.DecimalField(max_digits=12, decimal_places=2)
    total_write_mb = models.DecimalField(max_digits=12, decimal_places=2)
    high_utilization_events = models.IntegerField()

    class Meta:
        db_table = 'nmon_disk_analytics'
        managed = False
        ordering = ['-time']

    def __str__(self):
        return f"{self.hostname} - {self.disk_name} Disk Analytics at {self.time}"


class NmonNetworkAnalytics(models.Model):
    """Hourly network analytics."""
    time = models.DateTimeField(primary_key=True)
    hostname = models.CharField(max_length=255)
    interface = models.CharField(max_length=50)
    total_rx_mb = models.DecimalField(max_digits=12, decimal_places=2)
    total_tx_mb = models.DecimalField(max_digits=12, decimal_places=2)
    avg_rx_kbs = models.DecimalField(max_digits=12, decimal_places=2)
    avg_tx_kbs = models.DecimalField(max_digits=12, decimal_places=2)
    traffic_spike_events = models.IntegerField()

    class Meta:
        db_table = 'nmon_network_analytics'
        managed = False
        ordering = ['-time']

    def __str__(self):
        return f"{self.hostname} - {self.interface} Network Analytics at {self.time}"


class NmonDailySummary(models.Model):
    """Daily performance summary."""
    date = models.DateField(primary_key=True)
    hostname = models.CharField(max_length=255)
    avg_cpu_utilization = models.DecimalField(max_digits=5, decimal_places=2)
    peak_cpu_utilization = models.DecimalField(max_digits=5, decimal_places=2)
    avg_memory_used_pct = models.DecimalField(max_digits=5, decimal_places=2)
    total_disk_read_gb = models.DecimalField(max_digits=12, decimal_places=2)
    total_disk_write_gb = models.DecimalField(max_digits=12, decimal_places=2)
    total_network_rx_gb = models.DecimalField(max_digits=12, decimal_places=2)
    total_network_tx_gb = models.DecimalField(max_digits=12, decimal_places=2)
    cpu_saturation_count = models.IntegerField()
    memory_pressure_count = models.IntegerField()
    utilization_category = models.CharField(max_length=50)

    class Meta:
        db_table = 'nmon_daily_summary'
        managed = False
        ordering = ['-date']

    def __str__(self):
        return f"{self.hostname} Daily Summary for {self.date}"


class NmonCapacityInsights(models.Model):
    """Capacity planning insights."""
    hostname = models.CharField(max_length=255, primary_key=True)
    metric_type = models.CharField(max_length=50)
    current_avg = models.DecimalField(max_digits=5, decimal_places=2)
    current_peak = models.DecimalField(max_digits=5, decimal_places=2)
    projected_90day = models.DecimalField(max_digits=5, decimal_places=2)
    recommendation = models.TextField()

    class Meta:
        db_table = 'nmon_capacity_insights'
        managed = False

    def __str__(self):
        return f"{self.hostname} - {self.metric_type} Capacity Insights"


# ────────────────────────────────────────────────────────────────────
# Managed models (auth, audit, chat history, bookmarks, preferences)
# Defined in managed_models.py and re-exported here for migrations.
# ────────────────────────────────────────────────────────────────────
from .managed_models import (  # noqa: E402,F401
    UserProfile,
    AuditLog,
    APIKey,
    ChatSession,
    ChatMessage,
    Bookmark,
    OperatorFeedback,
    TicketAgentRun,
    DemoCpuTicket,
    CpuTicketPoller,
    AgentPerformanceSnapshot,
    AgentPolicyProposal,
    AgentPolicyVersion,
    UserPreference,
)
