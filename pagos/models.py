import uuid

from django.conf import settings
from django.db import models


class Negocio(models.Model):
    """Un negocio o persona que cobra (Don Pepe, la vendedora de Facebook, etc.)."""

    dueno = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="negocios")
    nombre = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    verificado = models.BooleanField(default=False, help_text="Revisado por nosotros: muestra la palomita ✅")
    creado = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nombre


class CuentaBancaria(models.Model):
    """Cuenta donde cae el dinero. Se registra en Pey (POST /bank-account)."""

    class Tipo(models.TextChoices):
        PERSONA = "PERSON", "Persona"
        NEGOCIO = "BUSINESS", "Negocio"

    class Estado(models.TextChoices):
        PENDIENTE = "PENDING", "En activación"
        ACTIVA = "ACTIVE", "Lista para cobrar"
        ERROR = "ERROR", "Con error"

    negocio = models.ForeignKey(Negocio, on_delete=models.CASCADE, related_name="cuentas")
    alias = models.CharField(max_length=255)
    titular = models.CharField(max_length=255)
    clabe = models.CharField(max_length=18)
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.PERSONA)
    pey_id = models.CharField(max_length=40, blank=True, db_index=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    error = models.TextField(blank=True)
    principal = models.BooleanField(default=True)
    creado = models.DateTimeField(auto_now_add=True)

    def clabe_oculta(self):
        return f"•••• {self.clabe[-4:]}"

    def __str__(self):
        return f"{self.alias} ({self.clabe_oculta()})"


class Cobro(models.Model):
    """Un cobro que genera el vendedor. Se muestra como QR firmado por nosotros."""

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ENVIADO = "ENVIADO", "Cobro enviado al cliente"
        PAGADO = "PAGADO", "Pagado"
        FALLIDO = "FALLIDO", "Falló"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    negocio = models.ForeignKey(Negocio, on_delete=models.CASCADE, related_name="cobros")
    cuenta = models.ForeignKey(CuentaBancaria, on_delete=models.PROTECT, related_name="cobros")
    monto = models.DecimalField(max_digits=10, decimal_places=2)
    concepto = models.CharField(max_length=140, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    telefono_cliente = models.CharField(max_length=10, blank=True)
    # Datos que regresa Pey
    pey_transaction_id = models.CharField(max_length=40, blank=True, db_index=True)
    pey_codi_id = models.CharField(max_length=40, blank=True, db_index=True)
    creado = models.DateTimeField(auto_now_add=True)
    pagado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado"]

    def __str__(self):
        return f"{self.negocio} ${self.monto} [{self.estado}]"


class EventoWebhook(models.Model):
    """Bitácora de webhooks de Pey. webhook_id único = no procesamos dos veces el mismo aviso."""

    webhook_id = models.CharField(max_length=100, unique=True)
    tipo = models.CharField(max_length=80, blank=True)
    payload = models.JSONField()
    procesado = models.BooleanField(default=False)
    recibido = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.tipo} {self.webhook_id}"
