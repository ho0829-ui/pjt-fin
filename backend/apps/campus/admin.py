from __future__ import annotations

from django.contrib import admin

from apps.campus.models import Building


@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):
    list_display = ("id", "slug", "name", "kind", "status", "map_slot", "sort_order")
    list_filter = ("kind", "status")
    search_fields = ("slug", "name")
    ordering = ("sort_order", "slug")
