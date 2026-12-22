from __future__ import annotations

from django.urls import path

from apps.library.views import LibraryDocDetailView, LibraryDocListView, LibrarySearchView

app_name = "library"

urlpatterns = [
    path("library/search", LibrarySearchView.as_view(), name="search"),
    path("library/docs", LibraryDocListView.as_view(), name="doc-list"),
    path("library/docs/<slug:slug>", LibraryDocDetailView.as_view(), name="doc-detail"),
]
