from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.app, name="app"),
    path("entrar/", auth_views.LoginView.as_view(template_name="pos/entrar.html"), name="entrar"),
    path("salir/", auth_views.LogoutView.as_view(), name="salir"),
    path("manifest.json", views.manifest),
    path("sw.js", views.service_worker),
    path("api/pos/negocio/", views.negocio),
    path("api/pos/cuenta/", views.cuenta),
    path("api/pos/productos/", views.productos),
    path("api/pos/productos/<int:pk>/", views.producto),
    path("api/pos/ventas/", views.ventas),
    path("api/pos/ventas/<uuid:pk>/", views.venta),
    path("api/pos/ventas/<uuid:pk>/qr.svg", views.venta_qr),
    path("api/pos/ventas/<uuid:pk>/cancelar/", views.cancelar),
    path("api/pos/ventas/<uuid:pk>/simular-pago/", views.simular_pago),
    path("api/pos/corte/", views.corte),
    path("api/pos/voz/", views.voz),
    path("api/pos/ventas/<uuid:pk>/whatsapp/", views.ticket_whatsapp),
    path("t/<uuid:pk>/", views.ticket_publico, name="ticket"),
]
