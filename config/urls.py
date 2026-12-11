from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("pagos.urls")),
    path("", include("pos.urls")),
]
