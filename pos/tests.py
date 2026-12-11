import base64
import json
from datetime import datetime, timezone as dt_tz
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from standardwebhooks.webhooks import Webhook

from pagos.models import CuentaBancaria, Negocio

from .models import Producto, Venta

SECRETO = "whsec_" + base64.b64encode(b"secreto-de-prueba-32-bytes-12345").decode()


@override_settings(PEY_MODO="simulado", PEY_WEBHOOK_SECRET=SECRETO)
class PuntoDeVenta(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("pepe", password="x")
        self.c = APIClient()
        self.c.force_authenticate(self.user)

    def _negocio_listo(self):
        self.c.post("/api/pos/negocio/", {"nombre": "Elotes Don Pepe"}, format="json")
        n = Negocio.objects.get(dueno=self.user)
        CuentaBancaria.objects.create(negocio=n, alias="x", titular="José", clabe="012180015826225713",
                                      pey_id="SIMACC1", estado="ACTIVE")
        elote = Producto.objects.create(negocio=n, nombre="Elote", precio="40", emoji="🌽")
        esquite = Producto.objects.create(negocio=n, nombre="Esquite", precio="35", emoji="🥣")
        return n, elote, esquite

    def _webhook(self, payload, msg_id="msg_1"):
        cuerpo = json.dumps(payload)
        ts = datetime.now(tz=dt_tz.utc)
        firma = Webhook(SECRETO).sign(msg_id, ts, cuerpo)
        return self.client.post("/webhooks/pey/", cuerpo, content_type="application/json",
                                HTTP_WEBHOOK_ID=msg_id, HTTP_WEBHOOK_TIMESTAMP=str(int(ts.timestamp())),
                                HTTP_WEBHOOK_SIGNATURE=firma)

    def test_registro_negocio_y_productos(self):
        r = self.c.get("/api/pos/negocio/")
        self.assertIsNone(r.data["negocio"])
        self.c.post("/api/pos/negocio/", {"nombre": "Elotes Don Pepe"}, format="json")
        r = self.c.post("/api/pos/productos/", {"nombre": "Elote", "precio": "40", "emoji": "🌽"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(self.c.get("/api/pos/productos/").data), 1)

    def test_venta_efectivo_queda_pagada(self):
        n, elote, esquite = self._negocio_listo()
        r = self.c.post("/api/pos/ventas/", {"metodo": "EFECTIVO",
                        "items": [{"producto": elote.id, "cantidad": 2}, {"producto": esquite.id}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["total"], "115.00")
        self.assertEqual(r.data["estado"], "PAGADA")
        self.assertEqual(r.data["folio"], 1)

    def test_venta_qr_y_webhook_de_pey(self):
        n, elote, _ = self._negocio_listo()
        r = self.c.post("/api/pos/ventas/", {"metodo": "CODI_QR", "items": [{"producto": elote.id}]}, format="json")
        self.assertEqual(r.data["estado"], "PENDIENTE")
        self.assertTrue(r.data["tiene_qr"])
        venta = Venta.objects.get(id=r.data["id"])
        self.assertEqual(self.c.get(f"/api/pos/ventas/{venta.id}/qr.svg").status_code, 200)

        # Pey avisa con la metadata que le mandamos
        resp = self._webhook({"type": "codi.qr.payment_received",
                              "data": {"amount": 40, "codiQrId": venta.pey_qr_id, "transactionId": "TX1",
                                       "metadata": {"venta_id": str(venta.id)}}})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.c.get(f"/api/pos/ventas/{venta.id}/").data["estado"], "PAGADA")

    def test_monto_que_no_cuadra_queda_sospechoso(self):
        n, elote, _ = self._negocio_listo()
        r = self.c.post("/api/pos/ventas/", {"metodo": "CODI_QR", "items": [{"producto": elote.id}]}, format="json")
        self._webhook({"type": "codi.qr.payment_received",
                       "data": {"amount": 1, "metadata": {"venta_id": r.data["id"]}}})
        self.assertEqual(Venta.objects.get(id=r.data["id"]).estado, "SOSPECHOSA")

    @override_settings(PEY_MODO="real")
    @mock.patch("pagos.pey.Pey.transaccion", return_value={"status": "PENDING", "amount": 40})
    @mock.patch("pagos.pey.Pey.crear_qr", return_value={"id": "IDC1", "qrString": "x"})
    def test_doble_verificacion_con_pey(self, m_qr, m_tx):
        n, elote, _ = self._negocio_listo()
        r = self.c.post("/api/pos/ventas/", {"metodo": "CODI_QR", "items": [{"producto": elote.id}]}, format="json")
        self._webhook({"type": "codi.qr.payment_received",
                       "data": {"amount": 40, "transactionId": "TX9", "metadata": {"venta_id": r.data["id"]}}})
        m_tx.assert_called_once_with("TX9")
        self.assertEqual(Venta.objects.get(id=r.data["id"]).estado, "SOSPECHOSA")  # Pey dice que no está pagada

    @override_settings(PEY_MODO="real")
    @mock.patch("pagos.pey.Pey.transaccion", return_value={"status": "PAID", "amount": 40})
    @mock.patch("pagos.pey.Pey.transacciones_de_qr", return_value={"items": [{"id": "TXQ", "status": "PAID", "amount": 40}]})
    @mock.patch("pagos.pey.Pey.crear_qr", return_value={"id": "IDC2", "qrString": "x"})
    def test_confirma_sin_webhook_consultando_a_pey(self, m_qr, m_lista, m_tx):
        from django.core.cache import cache
        cache.clear()
        n, elote, _ = self._negocio_listo()
        r = self.c.post("/api/pos/ventas/", {"metodo": "CODI_QR", "items": [{"producto": elote.id}]}, format="json")
        r = self.c.get(f"/api/pos/ventas/{r.data['id']}/")
        self.assertEqual(r.data["estado"], "PAGADA")
        m_lista.assert_called_once_with("IDC2")

    def test_cobro_al_celular_valida_numero(self):
        n, elote, _ = self._negocio_listo()
        r = self.c.post("/api/pos/ventas/", {"metodo": "CODI_CEL", "telefono": "123",
                        "items": [{"producto": elote.id}]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.c.post("/api/pos/ventas/", {"metodo": "CODI_CEL", "telefono": "477 123 4567",
                        "items": [{"producto": elote.id}]}, format="json")
        self.assertEqual(r.status_code, 201)

    def test_sin_cuenta_activa_solo_efectivo(self):
        self.c.post("/api/pos/negocio/", {"nombre": "Tacos"}, format="json")
        r = self.c.post("/api/pos/ventas/", {"metodo": "CODI_QR", "items": [{"nombre": "Taco", "precio": "20"}]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_simular_pago_y_corte(self):
        n, elote, esquite = self._negocio_listo()
        r = self.c.post("/api/pos/ventas/", {"metodo": "CODI_QR", "items": [{"producto": elote.id}]}, format="json")
        self.c.post(f"/api/pos/ventas/{r.data['id']}/simular-pago/")
        self.c.post("/api/pos/ventas/", {"metodo": "EFECTIVO", "items": [{"producto": esquite.id, "cantidad": 3}]}, format="json")
        corte = self.c.get("/api/pos/corte/").data
        self.assertEqual(corte["total"], "145.00")
        self.assertEqual(corte["por_metodo"]["CODI_QR"]["total"], "40.00")
        self.assertEqual(corte["por_metodo"]["EFECTIVO"]["total"], "105.00")
        self.assertEqual(corte["mas_vendidos"][0]["nombre"], "Esquite")

    def test_no_ve_ventas_de_otro_negocio(self):
        n, elote, _ = self._negocio_listo()
        r = self.c.post("/api/pos/ventas/", {"metodo": "EFECTIVO", "items": [{"producto": elote.id}]}, format="json")
        otro = APIClient()
        otro.force_authenticate(User.objects.create_user("intruso", password="x"))
        self.assertEqual(otro.get(f"/api/pos/ventas/{r.data['id']}/").status_code, 404)

    def test_pedido_por_voz(self):
        n, elote, esquite = self._negocio_listo()
        Producto.objects.create(negocio=n, nombre="Elote con queso", precio="50")
        r = self.c.post("/api/pos/voz/", {"texto": "Cóbrame dos elotes con queso, un esquite y 3 elotes en efectivo"}, format="json")
        items = {i["nombre"]: i["cantidad"] for i in r.data["items"]}
        self.assertEqual(items, {"Elote con queso": 2, "Esquite": 1, "Elote": 3})
        self.assertEqual(r.data["metodo"], "EFECTIVO")
        r = self.c.post("/api/pos/voz/", {"texto": "un elote al celular 477 123 4567"}, format="json")
        self.assertEqual((r.data["metodo"], r.data["telefono"]), ("CODI_CEL", "4771234567"))
        r = self.c.post("/api/pos/voz/", {"texto": "dos tacos"}, format="json")
        self.assertEqual(r.data["items"], [])
        self.assertEqual(r.data["no_entendi"], ["tacos"])

    def test_ticket_por_whatsapp(self):
        n, elote, _ = self._negocio_listo()
        r = self.c.post("/api/pos/ventas/", {"metodo": "EFECTIVO", "items": [{"producto": elote.id, "cantidad": 2}]}, format="json")
        w = self.c.post(f"/api/pos/ventas/{r.data['id']}/whatsapp/", {"telefono": "477 123 4567"}, format="json")
        self.assertTrue(w.data["whatsapp"].startswith("https://wa.me/524771234567?text="))
        self.assertIn("Elotes%20Don%20Pepe", w.data["whatsapp"])
        t = self.client.get(f"/t/{r.data['id']}/")  # el cliente lo abre sin sesión
        self.assertContains(t, "Ticket #1")
        self.assertContains(t, "80.00")

    def test_pagina_requiere_sesion(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/"), "Palomita")
