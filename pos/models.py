import uuid
from decimal import Decimal

from django.db import models, transaction
from django.db.models import Max

from pagos.models import CuentaBancaria, Negocio


class Producto(models.Model):
    negocio = models.ForeignKey(Negocio, on_delete=models.CASCADE, related_name="productos")
    nombre = models.CharField(max_length=60)
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    emoji = models.CharField(max_length=8, blank=True, default="🛒")
    activo = models.BooleanField(default=True)
    orden = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["orden", "nombre"]

    def __str__(self):
        return f"{self.emoji} {self.nombre} ${self.precio}"


class Venta(models.Model):
    class Metodo(models.TextChoices):
        CODI_QR = "CODI_QR", "CoDi QR"
        CODI_CEL = "CODI_CEL", "CoDi al celular"
        EFECTIVO = "EFECTIVO", "Efectivo"

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Esperando pago"
        PAGADA = "PAGADA", "Pagada"
        CANCELADA = "CANCELADA", "Cancelada"
        SOSPECHOSA = "SOSPECHOSA", "Revisar"  # Pey avisó pero la doble verificación no cuadró

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    negocio = models.ForeignKey(Negocio, on_delete=models.CASCADE, related_name="ventas")
    folio = models.PositiveIntegerField()
    total = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    metodo = models.CharField(max_length=10, choices=Metodo.choices)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    cuenta = models.ForeignKey(CuentaBancaria, null=True, blank=True, on_delete=models.PROTECT)
    telefono_cliente = models.CharField(max_length=10, blank=True)
    # Datos de Pey
    pey_qr_id = models.CharField(max_length=40, blank=True, db_index=True)
    pey_qr_string = models.TextField(blank=True)
    pey_transaction_id = models.CharField(max_length=40, blank=True, db_index=True)
    nota = models.CharField(max_length=200, blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    pagado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado"]
        constraints = [models.UniqueConstraint(fields=["negocio", "folio"], name="folio_unico_por_negocio")]

    def __str__(self):
        return f"#{self.folio} {self.negocio} ${self.total} [{self.estado}]"

    @classmethod
    def siguiente_folio(cls, negocio):
        with transaction.atomic():
            ultimo = cls.objects.select_for_update().filter(negocio=negocio).aggregate(m=Max("folio"))["m"]
            return (ultimo or 0) + 1


class VentaItem(models.Model):
    venta = models.ForeignKey(Venta, on_delete=models.CASCADE, related_name="items")
    producto = models.ForeignKey(Producto, null=True, blank=True, on_delete=models.SET_NULL)
    nombre = models.CharField(max_length=60)  # copia: si cambian el producto, el ticket no cambia
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    cantidad = models.PositiveIntegerField(default=1)

    @property
    def subtotal(self):
        return self.precio * self.cantidad
