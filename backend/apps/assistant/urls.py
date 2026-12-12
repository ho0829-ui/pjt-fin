from django.urls import path

from apps.assistant.views import AdminAiCheckView, MyAiUsageView

app_name = "assistant"

urlpatterns = [
    path("me/ai-usage", MyAiUsageView.as_view(), name="me-ai-usage"),
    path("admin/ai/check", AdminAiCheckView.as_view(), name="admin-ai-check"),
]
