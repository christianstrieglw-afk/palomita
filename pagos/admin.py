from django.contrib import admin

from .models import Cobro, CuentaBancaria, EventoWebhook, Negocio


@admin.register(Negocio)
class NegocioAdmin(admin.ModelAdmin):
    list_display = ("nombre", "slug", "dueno", "verificado", "creado")
    list_editable = ("verificado",)
    prepopulated_fields = {"slug": ("nombre",)}


@admin.register(CuentaBancaria)
class CuentaAdmin(admin.ModelAdmin):
    list_display = ("alias", "negocio", "clabe_oculta", "estado", "pey_id")
    list_filter = ("estado",)


@admin.register(Cobro)
class CobroAdmin(admin.ModelAdmin):
    list_display = ("negocio", "monto", "concepto", "estado", "creado", "pagado_en")
    list_filter = ("estado", "negocio")


@admin.register(EventoWebhook)
class EventoAdmin(admin.ModelAdmin):
    list_display = ("tipo", "webhook_id", "procesado", "recibido")
    readonly_fields = ("payload",)
