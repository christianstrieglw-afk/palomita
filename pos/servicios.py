"""Lógica del punto de venta: crear ventas, cobrar y confirmar pagos."""
import logging
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from pagos.models import CuentaBancaria
from pagos.pey import PeyError, cliente_pey

from .models import Producto, Venta, VentaItem

log = logging.getLogger("pagos")


class ErrorVenta(Exception):
    pass


def crear_venta(negocio, items, metodo, telefono=""):
    """items = [{"producto": id, "cantidad": n}] o [{"nombre": "Varios", "precio": "25"}] para monto libre."""
    if not items:
        raise ErrorVenta("Agrega al menos un producto")
    if metodo not in Venta.Metodo.values:
        raise ErrorVenta("Forma de pago no válida")

    cuenta = None
    if metodo != Venta.Metodo.EFECTIVO:
        cuenta = negocio.cuentas.filter(estado=CuentaBancaria.Estado.ACTIVA, principal=True).first()
        if not cuenta:
            raise ErrorVenta("Tu cuenta todavía no está lista para cobrar con CoDi")
        if metodo == Venta.Metodo.CODI_CEL and (not telefono.isdigit() or len(telefono) != 10):
            raise ErrorVenta("Escribe el celular del cliente a 10 dígitos")

    with transaction.atomic():
        venta = Venta.objects.create(
            negocio=negocio, folio=Venta.siguiente_folio(negocio), metodo=metodo,
            cuenta=cuenta, telefono_cliente=telefono,
        )
        total = Decimal("0")
        for it in items:
            cantidad = max(1, int(it.get("cantidad", 1)))
            if it.get("producto"):
                p = Producto.objects.filter(id=it["producto"], negocio=negocio, activo=True).first()
                if not p:
                    raise ErrorVenta("Producto no encontrado")
                nombre, precio, prod = p.nombre, p.precio, p
            else:
                nombre, prod = (it.get("nombre") or "Varios")[:60], None
                precio = Decimal(str(it.get("precio", "0"))).quantize(Decimal("0.01"))
            if precio <= 0:
                raise ErrorVenta("Precio inválido")
            VentaItem.objects.create(venta=venta, producto=prod, nombre=nombre, precio=precio, cantidad=cantidad)
            total += precio * cantidad
        if total > Decimal("1000000"):
            raise ErrorVenta("El total excede el máximo permitido")
        venta.total = total

        if metodo == Venta.Metodo.EFECTIVO:
            venta.estado = Venta.Estado.PAGADA
            venta.pagado_en = timezone.now()
        venta.save()

    if metodo != Venta.Metodo.EFECTIVO:
        _cobrar_con_codi(venta)
    return venta


def _cobrar_con_codi(venta):
    pey = cliente_pey()
    concepto = f"{venta.negocio.nombre} #{venta.folio}"[:60]
    meta = {"venta_id": str(venta.id), "negocio": venta.negocio.slug}
    try:
        if venta.metodo == Venta.Metodo.CODI_QR:
            r = pey.crear_qr(venta.total, concepto=concepto, cuenta_id=venta.cuenta.pey_id,
                             expiracion=600, num_ref=venta.folio % 10_000_000, metadata=meta)
            venta.pey_qr_id = r.get("id", "")
            venta.pey_qr_string = r.get("qrString", "")
        else:
            r = pey.cobrar_a_celular(venta.total, venta.telefono_cliente, concepto=concepto,
                                     cuenta_id=venta.cuenta.pey_id, metadata=meta)
            venta.pey_transaction_id = r.get("transactionId", "")
    except PeyError as exc:
        venta.estado = Venta.Estado.CANCELADA
        venta.nota = f"Error de Pey: {exc} ({exc.request_id})"[:200]
        venta.save()
        raise ErrorVenta("CoDi no respondió, intenta de nuevo en un momento") from exc
    venta.save()


def buscar_venta(data):
    meta = data.get("metadata") or {}
    ext = meta.get("externalMetadata") or {}
    venta_id = meta.get("venta_id") or ext.get("venta_id")
    if venta_id:
        return Venta.objects.filter(id=venta_id).first()
    if data.get("codiQrId"):
        return Venta.objects.filter(pey_qr_id=data["codiQrId"]).first()
    if data.get("transactionId"):
        return Venta.objects.filter(pey_transaction_id=data["transactionId"]).first()
    return None


def confirmar_pago(venta, monto, transaction_id=""):
    """Llamado por el webhook de Pey. Doble verificación: le volvemos a preguntar a Pey antes de anunciar."""
    if venta.estado == Venta.Estado.PAGADA:
        return venta
    monto = Decimal(str(monto)).quantize(Decimal("0.01"))
    ok = monto == venta.total
    if ok and transaction_id and settings.PEY_MODO != "simulado":
        try:
            tx = cliente_pey().transaccion(transaction_id)
            ok = tx.get("status") == "PAID" and Decimal(str(tx.get("amount", 0))).quantize(Decimal("0.01")) == venta.total
        except PeyError as exc:
            log.warning("No se pudo verificar la transacción %s: %s", transaction_id, exc)
            ok = False
    venta.pey_transaction_id = transaction_id or venta.pey_transaction_id
    if ok:
        venta.estado = Venta.Estado.PAGADA
        venta.pagado_en = timezone.now()
        log.info("💰 Venta #%s pagada: %s $%s", venta.folio, venta.negocio, venta.total)
    else:
        venta.estado = Venta.Estado.SOSPECHOSA
        venta.nota = f"Pey avisó ${monto} pero no cuadró con la venta (${venta.total})"
        log.warning("⚠️ Venta #%s sospechosa: %s", venta.folio, venta.nota)
    venta.save()
    return venta


def revisar_con_pey(venta, cada_segundos=4):
    """Respaldo del webhook: si la venta sigue pendiente, le preguntamos a Pey directamente.
    Así el cobro se confirma aunque el aviso (webhook) no llegue o el túnel esté caído."""
    if venta.estado != Venta.Estado.PENDIENTE or venta.metodo == Venta.Metodo.EFECTIVO or settings.PEY_MODO == "simulado":
        return venta
    llave = f"revision-pey:{venta.id}"
    if not cache.add(llave, 1, cada_segundos):  # no más de una consulta cada pocos segundos
        return venta
    try:
        pey = cliente_pey()
        if venta.metodo == Venta.Metodo.CODI_QR and venta.pey_qr_id:
            pagadas = [t for t in pey.transacciones_de_qr(venta.pey_qr_id).get("items", []) if t.get("status") == "PAID"]
            if pagadas:
                t = pagadas[0]
                return confirmar_pago(venta, t.get("amount", 0), t.get("id", ""))
        elif venta.metodo == Venta.Metodo.CODI_CEL and venta.pey_transaction_id:
            t = pey.transaccion(venta.pey_transaction_id)
            if t.get("status") == "PAID":
                return confirmar_pago(venta, t.get("amount", 0), venta.pey_transaction_id)
    except PeyError as exc:
        log.warning("No se pudo consultar a Pey la venta #%s: %s", venta.folio, exc)
    return venta
