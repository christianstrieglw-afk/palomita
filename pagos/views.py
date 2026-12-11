import json
import logging
import re
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from standardwebhooks.webhooks import Webhook, WebhookVerificationError

from . import firma
from .models import Cobro, CuentaBancaria, EventoWebhook, Negocio
from .pey import Pey, PeyError

log = logging.getLogger("pagos")
RE_CLABE = re.compile(r"^\d{18}$")
RE_TEL = re.compile(r"^\d{10}$")


def _error_pey(exc: PeyError):
    return Response(
        {"error": str(exc), "tipo": exc.tipo, "requestId": exc.request_id},
        status=status.HTTP_503_SERVICE_UNAVAILABLE if exc.status in (None, 503) else status.HTTP_400_BAD_REQUEST,
    )


# ---------- Vendedor (requiere sesión) ----------

@api_view(["POST"])
def registrar_cuenta(request):
    """Registra la CLABE del vendedor en Pey. Body: negocio, alias, titular, clabe, tipo."""
    d = request.data
    negocio = get_object_or_404(Negocio, slug=d.get("negocio"), dueno=request.user)
    clabe = str(d.get("clabe", "")).strip()
    if not RE_CLABE.match(clabe):
        return Response({"error": "La CLABE debe tener 18 dígitos"}, status=400)
    tipo = d.get("tipo", "PERSON")
    try:
        r = Pey().registrar_cuenta(d.get("alias", negocio.nombre), d.get("titular", ""), clabe, tipo)
    except PeyError as exc:
        return _error_pey(exc)
    cuenta = CuentaBancaria.objects.create(
        negocio=negocio, alias=d.get("alias", negocio.nombre), titular=d.get("titular", ""),
        clabe=clabe, tipo=tipo, pey_id=r["id"], estado=r.get("codiStatus", "PENDING"),
    )
    return Response({"id": cuenta.id, "estado": cuenta.get_estado_display()}, status=201)


@api_view(["POST"])
def crear_cobro(request):
    """El vendedor escribe el monto y obtiene la URL firmada para su QR. Body: negocio, monto, concepto."""
    negocio = get_object_or_404(Negocio, slug=request.data.get("negocio"), dueno=request.user)
    try:
        monto = Decimal(str(request.data.get("monto"))).quantize(Decimal("0.01"))
        if monto <= 0 or monto > 1_000_000:
            raise InvalidOperation
    except (InvalidOperation, TypeError):
        return Response({"error": "Monto inválido"}, status=400)
    cuenta = negocio.cuentas.filter(estado=CuentaBancaria.Estado.ACTIVA, principal=True).first()
    if not cuenta:
        return Response({"error": "Tu cuenta todavía no está lista para cobrar"}, status=409)
    cobro = Cobro.objects.create(
        negocio=negocio, cuenta=cuenta, monto=monto, concepto=request.data.get("concepto", "")[:140],
    )
    return Response({"id": str(cobro.id), "monto": str(monto), "qr_url": firma.url_qr(cobro)}, status=201)


@api_view(["GET"])
def estado_cobro(request, cobro_id):
    cobro = get_object_or_404(Cobro, id=cobro_id, negocio__dueno=request.user)
    return Response({"id": str(cobro.id), "estado": cobro.estado, "monto": str(cobro.monto)})


# ---------- Cliente (público) ----------

class PagoThrottle(AnonRateThrottle):
    rate = "20/min"


@api_view(["GET"])
@permission_classes([AllowAny])
def verificar_qr(request, cobro_id):
    """Lo llama la app del cliente al escanear. Responde si el QR es auténtico."""
    cobro = Cobro.objects.select_related("negocio").filter(id=cobro_id).first()
    if not cobro or not firma.verificar(cobro, request.GET.get("s", "")):
        log.warning("QR inválido o alterado: %s", cobro_id)
        return Response({"valido": False, "alerta": "⚠️ Este QR no es auténtico. No pagues."}, status=200)
    return Response({
        "valido": True,
        "negocio": cobro.negocio.nombre,
        "verificado": cobro.negocio.verificado,
        "monto": str(cobro.monto),
        "concepto": cobro.concepto,
        "pagado": cobro.estado == Cobro.Estado.PAGADO,
    })


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PagoThrottle])
def pagar(request, cobro_id):
    """El cliente toca 'Pagar': le mandamos el cobro CoDi a su celular. Body: s (firma), telefono."""
    cobro = get_object_or_404(Cobro.objects.select_related("cuenta", "negocio"), id=cobro_id)
    if not firma.verificar(cobro, request.data.get("s", "")):
        return Response({"error": "QR no auténtico"}, status=403)
    if cobro.estado == Cobro.Estado.PAGADO:
        return Response({"error": "Este cobro ya fue pagado"}, status=409)
    tel = re.sub(r"\D", "", str(request.data.get("telefono", "")))[-10:]
    if not RE_TEL.match(tel):
        return Response({"error": "Escribe tu celular a 10 dígitos"}, status=400)
    try:
        r = Pey().cobrar_a_celular(
            cobro.monto, tel, concepto=cobro.concepto or cobro.negocio.nombre,
            cuenta_id=cobro.cuenta.pey_id, metadata={"cobro_id": str(cobro.id)},
        )
    except PeyError as exc:
        cobro.estado = Cobro.Estado.FALLIDO
        cobro.save(update_fields=["estado"])
        return _error_pey(exc)
    cobro.telefono_cliente = tel
    cobro.pey_transaction_id = r.get("transactionId", "")
    cobro.pey_codi_id = r.get("codiId", "")
    cobro.estado = Cobro.Estado.ENVIADO
    cobro.save()
    return Response({"ok": True, "mensaje": "Revisa tu celular: te llegó el cobro de tu banco 📲"})


# ---------- Webhook de Pey ----------

def _buscar_cobro(data):
    meta = data.get("metadata") or {}
    ext = meta.get("externalMetadata") or {}
    cobro_id = meta.get("cobro_id") or ext.get("cobro_id")
    if cobro_id:
        return Cobro.objects.filter(id=cobro_id).first()
    for campo, valor in (("pey_transaction_id", data.get("transactionId")), ("pey_codi_id", data.get("codiId"))):
        if valor:
            c = Cobro.objects.filter(**{campo: valor}).first()
            if c:
                return c
    return None


@csrf_exempt
@require_POST
def webhook_pey(request):
    """Un solo endpoint para todos los eventos (Pey permite un webhook por API key)."""
    cuerpo = request.body.decode()
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        Webhook(settings.PEY_WEBHOOK_SECRET).verify(cuerpo, headers)
    except (WebhookVerificationError, Exception) as exc:  # firma inválida o secreto mal configurado
        log.warning("Webhook rechazado: %s", exc)
        return HttpResponse(status=401)

    payload = json.loads(cuerpo)
    tipo = payload.get("type", "")
    data = payload.get("data", payload)
    try:
        with transaction.atomic():
            evento = EventoWebhook.objects.create(webhook_id=headers.get("webhook-id", ""), tipo=tipo, payload=payload)
    except IntegrityError:
        return HttpResponse(status=200)  # duplicado: ya lo procesamos

    if "payment_received" in tipo or tipo.endswith(".paid"):
        from pos.servicios import buscar_venta, confirmar_pago  # ventas del punto de venta
        venta = buscar_venta(data)
        if venta:
            confirmar_pago(venta, data.get("amount", 0), data.get("transactionId", ""))
        cobro = None if venta else _buscar_cobro(data)
        if cobro and cobro.estado != Cobro.Estado.PAGADO:
            cobro.estado = Cobro.Estado.PAGADO
            cobro.pagado_en = timezone.now()
            cobro.save(update_fields=["estado", "pagado_en"])
            log.info("💰 Pago recibido: %s $%s", cobro.negocio, cobro.monto)
            # TODO semana 2: avisar en tiempo real (voz en celular, vibración en reloj)
    elif tipo.startswith("bank_account") or "bank-account" in tipo or "bankAccount" in tipo:
        pey_id = data.get("id") or data.get("bankAccountId")
        nuevo = data.get("codiStatus")
        if pey_id and nuevo:
            CuentaBancaria.objects.filter(pey_id=pey_id).update(estado=nuevo, error=data.get("errorMessage", "") or "")

    evento.procesado = True
    evento.save(update_fields=["procesado"])
    return HttpResponse(status=200)


def salud(request):
    return JsonResponse({"ok": True})
