from __future__ import annotations

from importlib import import_module

from django.conf import settings
from django.db.migrations.loader import MigrationLoader
from django.urls import URLPattern, URLResolver


def test_vector_or_trgm_migrations_depend_on_common_extensions() -> None:
    loader = MigrationLoader(None, ignore_no_migrations=True)
    ext = ("common", "0001_enable_pg_extensions")
    assert ext in loader.disk_migrations
    for key, migration in loader.disk_migrations.items():
        ops_repr = repr(migration.operations)
        if (
            "VectorField" in ops_repr or "gin_trgm_ops" in ops_repr or "Trigram" in ops_repr
        ) and key != ext:
            assert ext in loader.graph.forwards_plan(key), (
                f"Migration {key} uses pgvector/pg_trgm without depending on {ext}"
            )


def test_project_apps_single_source_of_truth_and_no_duplicate_routes() -> None:
    for app_name in settings.PROJECT_APPS:
        assert f"apps.{app_name}" in settings.INSTALLED_APPS
        urls_mod = import_module(f"apps.{app_name}.urls")
        assert getattr(urls_mod, "app_name", None) == app_name
        routing_mod = import_module(f"apps.{app_name}.routing")
        assert hasattr(routing_mod, "websocket_urlpatterns")

    seen_routes: dict[str, str] = {}
    for app_name in settings.PROJECT_APPS:
        urls_mod = import_module(f"apps.{app_name}.urls")
        for entry in getattr(urls_mod, "urlpatterns", []):
            if isinstance(entry, (URLPattern, URLResolver)):
                route = str(entry.pattern)
                assert route not in seen_routes, (
                    f"Duplicate API route '{route}' in "
                    f"apps.{app_name} and apps.{seen_routes[route]}"
                )
                seen_routes[route] = app_name
