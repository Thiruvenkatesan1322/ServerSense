"""
Django REST Framework serializers for NMON data.
"""
from rest_framework import serializers
from .models import (
    NmonCpu, NmonMemory, NmonDisk, NmonNetwork,
    NmonCpuAnalytics, NmonMemoryAnalytics, NmonDiskAnalytics, NmonNetworkAnalytics,
    NmonDailySummary, NmonCapacityInsights
)


class NmonCpuSerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonCpu
        fields = '__all__'


class NmonMemorySerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonMemory
        fields = '__all__'


class NmonDiskSerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonDisk
        fields = '__all__'


class NmonNetworkSerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonNetwork
        fields = '__all__'


class NmonCpuAnalyticsSerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonCpuAnalytics
        fields = '__all__'


class NmonMemoryAnalyticsSerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonMemoryAnalytics
        fields = '__all__'


class NmonDiskAnalyticsSerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonDiskAnalytics
        fields = '__all__'


class NmonNetworkAnalyticsSerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonNetworkAnalytics
        fields = '__all__'


class NmonDailySummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonDailySummary
        fields = '__all__'


class NmonCapacityInsightsSerializer(serializers.ModelSerializer):
    class Meta:
        model = NmonCapacityInsights
        fields = '__all__'
