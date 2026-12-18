from django.urls import path

from apps.assistant.views import AdminAiCheckView, AdminContentSyncView, MyAiUsageView

app_name = "assistant"

urlpatterns = [
    path("me/ai-usage", MyAiUsageView.as_view(), name="me-ai-usage"),
    path("admin/ai/check", AdminAiCheckView.as_view(), name="admin-ai-check"),
    path("admin/content/sync", AdminContentSyncView.as_view(), name="admin-content-sync"),
]
