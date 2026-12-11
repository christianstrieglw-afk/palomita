from django.urls import path

from . import views

urlpatterns = [
    # Vendedor
    path("api/cuentas/", views.registrar_cuenta),
    path("api/cobros/", views.crear_cobro),
    path("api/cobros/<uuid:cobro_id>/", views.estado_cobro),
    # Cliente
    path("api/verificar/<uuid:cobro_id>/", views.verificar_qr),
    path("api/pagar/<uuid:cobro_id>/", views.pagar),
    # Pey
    path("webhooks/pey/", views.webhook_pey),
    path("salud/", views.salud),
]
