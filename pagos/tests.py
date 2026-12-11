import base64
import json
import time
from datetime import datetime, timezone as dt_tz
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from standardwebhooks.webhooks import Webhook

from .models import Cobro, CuentaBancaria, EventoWebhook, Negocio

LLAVE = base64.b64encode(Ed25519PrivateKey.generate().private_bytes(
    serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())).decode()
SECRETO = "whsec_" + base64.b64encode(b"secreto-de-prueba-32-bytes-12345").decode()


@override_settings(QR_LLAVE_PRIVADA=LLAVE, PEY_WEBHOOK_SECRET=SECRETO, PEY_API_KEY="test", URL_PUBLICA="https://codi.test")
class FlujoCompleto(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("pepe", password="x")
        self.negocio = Negocio.objects.create(dueno=self.user, nombre="Elotes Don Pepe", slug="don-pepe", verificado=True)
        self.cuenta = CuentaBancaria.objects.create(
            negocio=self.negocio, alias="Mi cuenta", titular="José", clabe="012180015826225713",
            pey_id="01PEY", estado="ACTIVE")
        self.vendedor = APIClient()
        self.vendedor.force_authenticate(self.user)
        self.cliente = APIClient()

    def _crear_cobro(self, monto="40"):
        r = self.vendedor.post("/api/cobros/", {"negocio": "don-pepe", "monto": monto, "concepto": "Elote"}, format="json")
        self.assertEqual(r.status_code, 201)
        cobro_id = r.data["id"]
        firma_qr = r.data["qr_url"].split("?s=")[1]
        return cobro_id, firma_qr

    def test_qr_autentico(self):
        cobro_id, s = self._crear_cobro()
        r = self.cliente.get(f"/api/verificar/{cobro_id}/?s={s}")
        self.assertTrue(r.data["valido"])
        self.assertEqual(r.data["negocio"], "Elotes Don Pepe")
        self.assertTrue(r.data["verificado"])

    def test_qr_alterado_es_rechazado(self):
        cobro_id, s = self._crear_cobro()
        # Alguien cambia el monto en la base o falsifica la firma
        Cobro.objects.filter(id=cobro_id).update(monto="400")
        self.assertFalse(self.cliente.get(f"/api/verificar/{cobro_id}/?s={s}").data["valido"])
        Cobro.objects.filter(id=cobro_id).update(monto="40")
        self.assertFalse(self.cliente.get(f"/api/verificar/{cobro_id}/?s=firmafalsa").data["valido"])

    @mock.patch("pagos.views.Pey.cobrar_a_celular", return_value={"transactionId": "01TX", "codiId": "123"})
    def test_pagar_y_webhook(self, m_pn):
        cobro_id, s = self._crear_cobro()
        r = self.cliente.post(f"/api/pagar/{cobro_id}/", {"s": s, "telefono": "477 123 4567"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        m_pn.assert_called_once()
        self.assertEqual(m_pn.call_args.args[1], "4771234567")

        # Pey avisa que se pagó (webhook firmado)
        payload = json.dumps({"type": "codi.pn.payment_received",
                              "data": {"amount": 40, "transactionId": "01TX", "metadata": {"cobro_id": cobro_id}}})
        msg_id = "msg_1"
        ts = datetime.now(tz=dt_tz.utc)
        firma_wh = Webhook(SECRETO).sign(msg_id, ts, payload)
        headers = {"HTTP_WEBHOOK_ID": msg_id, "HTTP_WEBHOOK_TIMESTAMP": str(int(ts.timestamp())),
                   "HTTP_WEBHOOK_SIGNATURE": firma_wh}
        r = self.client.post("/webhooks/pey/", payload, content_type="application/json", **headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Cobro.objects.get(id=cobro_id).estado, "PAGADO")

        # Mismo webhook otra vez: no se duplica
        self.client.post("/webhooks/pey/", payload, content_type="application/json", **headers)
        self.assertEqual(EventoWebhook.objects.count(), 1)

    def test_webhook_sin_firma_es_rechazado(self):
        r = self.client.post("/webhooks/pey/", "{}", content_type="application/json",
                             HTTP_WEBHOOK_ID="x", HTTP_WEBHOOK_TIMESTAMP=str(int(time.time())), HTTP_WEBHOOK_SIGNATURE="v1,falsa")
        self.assertEqual(r.status_code, 401)

    def test_no_cobra_si_cuenta_no_activa(self):
        self.cuenta.estado = "PENDING"
        self.cuenta.save()
        r = self.vendedor.post("/api/cobros/", {"negocio": "don-pepe", "monto": "40"}, format="json")
        self.assertEqual(r.status_code, 409)
