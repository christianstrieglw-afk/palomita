from django.contrib import admin

from .models import Producto, Venta, VentaItem


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "precio", "emoji", "negocio", "activo")
    list_filter = ("negocio", "activo")


class ItemInline(admin.TabularInline):
    model = VentaItem
    extra = 0


@admin.register(Venta)
class VentaAdmin(admin.ModelAdmin):
    list_display = ("folio", "negocio", "total", "metodo", "estado", "creado", "pagado_en")
    list_filter = ("estado", "metodo", "negocio")
    inlines = [ItemInline]
