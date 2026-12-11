import io
from datetime import datetime, time
from decimal import Decimal, InvalidOperation

import segno
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.decorators import api_view
from rest_framework.response import Response

from pagos.models import CuentaBancaria, Negocio
from pagos.pey import PeyError, cliente_pey

from .models import Producto, Venta, VentaItem
from .voz import interpretar
from .servicios import ErrorVenta, confirmar_pago, crear_venta, revisar_con_pey


def _negocio(request):
    return Negocio.objects.filter(dueno=request.user).first()


# ---------- Páginas ----------

@login_required
@ensure_csrf_cookie
def app(request):
    return render(request, "pos/app.html", {"simulado": settings.PEY_MODO == "simulado"})


def manifest(request):
    return render(request, "pos/manifest.json", content_type="application/manifest+json")


def service_worker(request):
    resp = render(request, "pos/sw.js", content_type="application/javascript")
    resp["Service-Worker-Allowed"] = "/"
    return resp


# ---------- Negocio y cuenta ----------

@api_view(["GET", "POST"])
def negocio(request):
    n = _negocio(request)
    if request.method == "POST":
        nombre = (request.data.get("nombre") or "").strip()[:120]
        if not nombre:
            return Response({"error": "Escribe el nombre de tu negocio"}, status=400)
        if n:
            n.nombre = nombre
            n.save()
        else:
            base = slugify(nombre) or "negocio"
            slug, i = base, 1
            while Negocio.objects.filter(slug=slug).exists():
                i += 1
                slug = f"{base}-{i}"
            n = Negocio.objects.create(dueno=request.user, nombre=nombre, slug=slug)
    if not n:
        return Response({"negocio": None})
    cuenta = n.cuentas.filter(principal=True).first()
    return Response({
        "negocio": {"nombre": n.nombre, "slug": n.slug},
        "cuenta": cuenta and {"alias": cuenta.alias, "clabe": cuenta.clabe_oculta(),
                              "estado": cuenta.estado, "estado_texto": cuenta.get_estado_display(),
                              "error": cuenta.error},
    })


@api_view(["POST"])
def cuenta(request):
    n = _negocio(request)
    if not n:
        return Response({"error": "Primero registra tu negocio"}, status=400)
    clabe = "".join(c for c in str(request.data.get("clabe", "")) if c.isdigit())
    titular = (request.data.get("titular") or "").strip()
    if len(clabe) != 18:
        return Response({"error": "La CLABE debe tener 18 dígitos"}, status=400)
    if not titular:
        return Response({"error": "Escribe el nombre del titular de la cuenta"}, status=400)
    try:
        r = cliente_pey().registrar_cuenta(n.nombre[:255], titular[:255], clabe, request.data.get("tipo", "PERSON"))
    except PeyError as exc:
        return Response({"error": f"No se pudo registrar: {exc}"}, status=400)
    n.cuentas.update(principal=False)
    c = CuentaBancaria.objects.create(negocio=n, alias=n.nombre[:255], titular=titular, clabe=clabe,
                                      pey_id=r["id"], estado=r.get("codiStatus", "PENDING"), principal=True)
    return Response({"estado": c.estado, "estado_texto": c.get_estado_display()}, status=201)


# ---------- Productos ----------

def _producto_json(p):
    return {"id": p.id, "nombre": p.nombre, "precio": str(p.precio), "emoji": p.emoji, "orden": p.orden}


@api_view(["GET", "POST"])
def productos(request):
    n = _negocio(request)
    if not n:
        return Response({"error": "Primero registra tu negocio"}, status=400)
    if request.method == "POST":
        try:
            precio = Decimal(str(request.data.get("precio"))).quantize(Decimal("0.01"))
            assert precio > 0
        except (InvalidOperation, AssertionError, TypeError):
            return Response({"error": "Precio inválido"}, status=400)
        nombre = (request.data.get("nombre") or "").strip()[:60]
        if not nombre:
            return Response({"error": "Escribe el nombre del producto"}, status=400)
        p = Producto.objects.create(negocio=n, nombre=nombre, precio=precio,
                                    emoji=(request.data.get("emoji") or "🛒")[:8],
                                    orden=n.productos.count())
        return Response(_producto_json(p), status=201)
    return Response([_producto_json(p) for p in n.productos.filter(activo=True)])


@api_view(["PATCH", "DELETE"])
def producto(request, pk):
    p = get_object_or_404(Producto, pk=pk, negocio__dueno=request.user)
    if request.method == "DELETE":
        p.activo = False  # no se borra: las ventas viejas lo siguen referenciando
        p.save()
        return Response(status=204)
    for campo in ("nombre", "emoji"):
        if campo in request.data:
            setattr(p, campo, str(request.data[campo])[:60])
    if "precio" in request.data:
        try:
            p.precio = Decimal(str(request.data["precio"])).quantize(Decimal("0.01"))
        except InvalidOperation:
            return Response({"error": "Precio inválido"}, status=400)
    p.save()
    return Response(_producto_json(p))


# ---------- Ventas ----------

def _venta_json(v):
    return {
        "id": str(v.id), "folio": v.folio, "total": str(v.total), "metodo": v.metodo,
        "metodo_texto": v.get_metodo_display(), "estado": v.estado, "nota": v.nota,
        "creado": timezone.localtime(v.creado).strftime("%H:%M"),
        "items": [{"nombre": i.nombre, "precio": str(i.precio), "cantidad": i.cantidad} for i in v.items.all()],
        "tiene_qr": bool(v.pey_qr_string), "telefono": v.telefono_cliente,
    }


@api_view(["GET", "POST"])
def ventas(request):
    n = _negocio(request)
    if not n:
        return Response({"error": "Primero registra tu negocio"}, status=400)
    if request.method == "POST":
        tel = "".join(c for c in str(request.data.get("telefono", "")) if c.isdigit())[-10:]
        try:
            v = crear_venta(n, request.data.get("items") or [], request.data.get("metodo"), tel)
        except ErrorVenta as exc:
            return Response({"error": str(exc)}, status=400)
        return Response(_venta_json(v), status=201)
    hoy = n.ventas.filter(creado__date=timezone.localdate()).prefetch_related("items")[:50]
    return Response([_venta_json(v) for v in hoy])


@api_view(["GET"])
def venta(request, pk):
    v = get_object_or_404(Venta.objects.prefetch_related("items"), pk=pk, negocio__dueno=request.user)
    v = revisar_con_pey(v)
    return Response(_venta_json(v))


@api_view(["GET"])
def venta_qr(request, pk):
    v = get_object_or_404(Venta, pk=pk, negocio__dueno=request.user)
    if not v.pey_qr_string:
        return Response(status=404)
    buf = io.BytesIO()
    segno.make(v.pey_qr_string, error="m").save(buf, kind="svg", scale=8, border=2, xmldecl=False)
    resp = HttpResponse(buf.getvalue(), content_type="image/svg+xml")
    resp["Cache-Control"] = "private, max-age=600"
    return resp


@api_view(["POST"])
def cancelar(request, pk):
    v = get_object_or_404(Venta, pk=pk, negocio__dueno=request.user)
    if v.estado == Venta.Estado.PENDIENTE:
        v.estado = Venta.Estado.CANCELADA
        v.save(update_fields=["estado"])
    return Response(_venta_json(v))


@api_view(["POST"])
def simular_pago(request, pk):
    """Solo en modo simulado: hace como si Pey avisara que ya pagaron."""
    if settings.PEY_MODO != "simulado":
        return Response({"error": "No disponible con Pey real"}, status=403)
    v = get_object_or_404(Venta, pk=pk, negocio__dueno=request.user)
    confirmar_pago(v, v.total, "SIMULADO")
    return Response(_venta_json(v))


# ---------- Corte del día ----------

@api_view(["GET"])
def corte(request):
    n = _negocio(request)
    if not n:
        return Response({"error": "Primero registra tu negocio"}, status=400)
    try:
        dia = datetime.strptime(request.GET["fecha"], "%Y-%m-%d").date() if request.GET.get("fecha") else timezone.localdate()
    except ValueError:
        return Response({"error": "Fecha inválida"}, status=400)
    tz = timezone.get_current_timezone()
    inicio = timezone.make_aware(datetime.combine(dia, time.min), tz)
    fin = timezone.make_aware(datetime.combine(dia, time.max), tz)
    pagadas = n.ventas.filter(estado=Venta.Estado.PAGADA, creado__range=(inicio, fin))
    por_metodo = {m: {"total": "0.00", "ventas": 0} for m in Venta.Metodo.values}
    for r in pagadas.values("metodo").annotate(total=Sum("total"), ventas=Count("id")):
        por_metodo[r["metodo"]] = {"total": f"{Decimal(r['total']):.2f}", "ventas": r["ventas"]}
    top = (VentaItem.objects.filter(venta__in=pagadas).values("nombre")
           .annotate(cantidad=Sum("cantidad")).order_by("-cantidad")[:5])
    total = pagadas.aggregate(t=Sum("total"))["t"] or Decimal("0")
    return Response({
        "fecha": dia.isoformat(), "total": f"{Decimal(total):.2f}", "ventas": pagadas.count(),
        "por_metodo": por_metodo, "mas_vendidos": list(top),
        "por_revisar": n.ventas.filter(estado=Venta.Estado.SOSPECHOSA, creado__range=(inicio, fin)).count(),
    })


# ---------- Pedido por voz ----------

@api_view(["POST"])
def voz(request):
    """Body: {texto}. Interpreta el pedido dicho en voz alta y regresa los productos y la forma de pago."""
    n = _negocio(request)
    if not n:
        return Response({"error": "Primero registra tu negocio"}, status=400)
    texto = str(request.data.get("texto", ""))[:300]
    return Response(interpretar(texto, list(n.productos.filter(activo=True))))


# ---------- Ticket por WhatsApp ----------

def _texto_ticket(v, url):
    fecha = timezone.localtime(v.pagado_en or v.creado).strftime("%d/%m/%Y %H:%M")
    lineas = [f"🧾 *{v.negocio.nombre}*", f"Ticket #{v.folio} · {fecha}", ""]
    for i in v.items.all():
        lineas.append(f"{i.cantidad}× {i.nombre}  ${i.subtotal:,.2f}")
    pago = "CoDi ✅" if v.metodo != Venta.Metodo.EFECTIVO else "efectivo"
    lineas += ["", f"*Total: ${v.total:,.2f}*", f"Pagado con {pago}", "", f"Ver ticket: {url}", "", "¡Gracias por tu compra!"]
    return "\n".join(lineas)


@api_view(["POST"])
def ticket_whatsapp(request, pk):
    """Body: {telefono}. Regresa el link de WhatsApp con el ticket ya escrito; el vendedor solo toca Enviar."""
    from urllib.parse import quote
    v = get_object_or_404(Venta.objects.prefetch_related("items"), pk=pk, negocio__dueno=request.user)
    if v.estado != Venta.Estado.PAGADA:
        return Response({"error": "La venta todavía no está pagada"}, status=400)
    tel = "".join(c for c in str(request.data.get("telefono") or v.telefono_cliente) if c.isdigit())[-10:]
    if len(tel) != 10:
        return Response({"error": "Escribe el WhatsApp del cliente a 10 dígitos"}, status=400)
    if not v.telefono_cliente:
        v.telefono_cliente = tel
        v.save(update_fields=["telefono_cliente"])
    url = request.build_absolute_uri(f"/t/{v.id}/")
    return Response({"whatsapp": f"https://wa.me/52{tel}?text={quote(_texto_ticket(v, url))}"})


def ticket_publico(request, pk):
    """Página del ticket que recibe el cliente (el id es aleatorio e imposible de adivinar)."""
    v = get_object_or_404(Venta.objects.select_related("negocio").prefetch_related("items"), pk=pk, estado=Venta.Estado.PAGADA)
    return render(request, "pos/ticket.html", {"v": v, "fecha": timezone.localtime(v.pagado_en or v.creado)})
