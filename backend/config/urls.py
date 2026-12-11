from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.common.views import api_not_found_view

urlpatterns = [
    path("django-admin/", admin.site.urls),
]

if settings.API_DOCS_ENABLED:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="api-schema"),
        path("api/docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
    ]

urlpatterns += [
    path("api/v1/", include(f"apps.{app_name}.urls")) for app_name in settings.PROJECT_APPS
]
urlpatterns += [
    re_path(r"^api(?:/.*)?$", api_not_found_view),
]

handler400 = "apps.common.views.handler400"
handler403 = "apps.common.views.handler403"
handler404 = "apps.common.views.handler404"
handler500 = "apps.common.views.handler500"
