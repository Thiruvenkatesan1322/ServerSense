"""
Django admin configuration for NMON models.
"""
from django.contrib import admin
from .models import (
    NmonCpu, NmonMemory, NmonDisk, NmonNetwork,
    NmonCpuAnalytics, NmonMemoryAnalytics, NmonDiskAnalytics, NmonNetworkAnalytics,
    NmonDailySummary, NmonCapacityInsights
)


@admin.register(NmonCpu)
class NmonCpuAdmin(admin.ModelAdmin):
    list_display = ('time', 'hostname', 'cpu_id', 'user_pct', 'sys_pct', 'wait_pct', 'idle_pct')
    list_filter = ('hostname', 'cpu_id')
    search_fields = ('hostname',)
    ordering = ('-time',)


@admin.register(NmonMemory)
class NmonMemoryAdmin(admin.ModelAdmin):
    list_display = ('time', 'hostname', 'memtotal', 'memfree', 'cached')
    list_filter = ('hostname',)
    search_fields = ('hostname',)
    ordering = ('-time',)


@admin.register(NmonDisk)
class NmonDiskAdmin(admin.ModelAdmin):
    list_display = ('time', 'hostname', 'disk_name', 'busy_pct', 'read_kbs', 'write_kbs')
    list_filter = ('hostname', 'disk_name')
    search_fields = ('hostname', 'disk_name')
    ordering = ('-time',)


@admin.register(NmonNetwork)
class NmonNetworkAdmin(admin.ModelAdmin):
    list_display = ('time', 'hostname', 'interface', 'read_kbs', 'write_kbs')
    list_filter = ('hostname', 'interface')
    search_fields = ('hostname', 'interface')
    ordering = ('-time',)


@admin.register(NmonCpuAnalytics)
class NmonCpuAnalyticsAdmin(admin.ModelAdmin):
    list_display = ('time', 'hostname', 'avg_user_pct', 'avg_sys_pct', 'cpu_saturation_events')
    list_filter = ('hostname',)
    ordering = ('-time',)


@admin.register(NmonMemoryAnalytics)
class NmonMemoryAnalyticsAdmin(admin.ModelAdmin):
    list_display = ('time', 'hostname', 'avg_mem_used_pct', 'memory_pressure_events')
    list_filter = ('hostname',)
    ordering = ('-time',)


@admin.register(NmonDiskAnalytics)
class NmonDiskAnalyticsAdmin(admin.ModelAdmin):
    list_display = ('time', 'hostname', 'disk_name', 'avg_busy_pct', 'total_read_mb', 'total_write_mb')
    list_filter = ('hostname', 'disk_name')
    ordering = ('-time',)


@admin.register(NmonNetworkAnalytics)
class NmonNetworkAnalyticsAdmin(admin.ModelAdmin):
    list_display = ('time', 'hostname', 'interface', 'total_rx_mb', 'total_tx_mb')
    list_filter = ('hostname', 'interface')
    ordering = ('-time',)


@admin.register(NmonDailySummary)
class NmonDailySummaryAdmin(admin.ModelAdmin):
    list_display = ('date', 'hostname', 'avg_cpu_utilization', 'avg_memory_used_pct', 'utilization_category')
    list_filter = ('hostname', 'utilization_category')
    ordering = ('-date',)


@admin.register(NmonCapacityInsights)
class NmonCapacityInsightsAdmin(admin.ModelAdmin):
    list_display = ('hostname', 'metric_type', 'current_avg', 'current_peak', 'recommendation')
    list_filter = ('metric_type',)
