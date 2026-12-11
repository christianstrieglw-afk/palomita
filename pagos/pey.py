"""Cliente mínimo de la API de Pey (https://docs.pey.mx). La API key solo vive en el backend."""
import logging

import requests
from django.conf import settings

log = logging.getLogger("pagos")


class PeyError(Exception):
    def __init__(self, mensaje, tipo="", request_id="", status=None):
        super().__init__(mensaje)
        self.tipo = tipo
        self.request_id = request_id  # guárdalo: es lo que pide soporte de Pey
        self.status = status


class Pey:
    def __init__(self, api_key=None, base_url=None, timeout=15):
        self.api_key = api_key or settings.PEY_API_KEY
        self.base_url = (base_url or settings.PEY_API_URL).rstrip("/")
        self.timeout = timeout

    def _request(self, metodo, ruta, **kwargs):
        if not self.api_key:
            raise PeyError("Falta PEY_API_KEY en el .env", tipo="CONFIG")
        url = f"{self.base_url}{ruta}"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            resp = requests.request(metodo, url, headers=headers, timeout=self.timeout, **kwargs)
        except requests.RequestException as exc:
            raise PeyError(f"No se pudo conectar con Pey: {exc}", tipo="CONEXION") from exc

        if resp.status_code >= 400:
            try:
                err = resp.json().get("error", {})
            except ValueError:
                err = {}
            log.warning("Pey %s %s -> %s %s", metodo, ruta, resp.status_code, err)
            raise PeyError(
                err.get("message", f"Error {resp.status_code}"),
                tipo=err.get("type", ""),
                request_id=err.get("requestId", ""),
                status=resp.status_code,
            )
        return resp.json() if resp.content else {}

    # --- Cuentas bancarias ---
    def registrar_cuenta(self, alias, titular, clabe, tipo="PERSON"):
        """POST /bank-account -> {id, codiStatus}. Tarda hasta 5 días hábiles en quedar ACTIVE."""
        return self._request("POST", "/bank-account", json={
            "alias": alias, "name": titular, "clabe": clabe, "entity": tipo,
        })

    def consultar_cuenta(self, pey_id):
        return self._request("GET", f"/bank-account/{pey_id}")

    # --- Cobros ---
    def crear_qr(self, monto, concepto="", cuenta_id=None, expiracion=0, num_ref=None, metadata=None, imagen=False):
        """POST /codi/qr -> {id, qrString, qrImage}. monto=0 deja que el cliente escriba el monto."""
        body = {"amount": float(monto), "concept": concepto, "expiration": expiracion, "generateImage": imagen}
        if cuenta_id:
            body["bankAccountId"] = cuenta_id
        if num_ref:
            body["numRef"] = str(num_ref)
        if metadata:
            body["metadata"] = metadata
        return self._request("POST", "/codi/qr", json=body)

    def cobrar_a_celular(self, monto, telefono, concepto="", cuenta_id=None, expiracion=360, metadata=None):
        """POST /codi/pn -> {transactionId, codiId}. Le llega el cobro al banco del cliente."""
        body = {"amount": float(monto), "phoneNumber": telefono, "concept": concepto, "expiration": expiracion}
        if cuenta_id:
            body["bankAccountId"] = cuenta_id
        if metadata:
            body["metadata"] = metadata
        return self._request("POST", "/codi/pn", json=body)

    # --- Consultas ---
    def transacciones_de_cuenta(self, pey_id, next_token=None):
        params = {"nextToken": next_token} if next_token else None
        return self._request("GET", f"/transaction/bank-account/{pey_id}", params=params)

    def transaccion(self, transaction_id):
        return self._request("GET", f"/transaction/{transaction_id}")

    def transacciones_de_qr(self, qr_id):
        """GET /transaction/codi/qr/{id} -> {items: [{id, status, amount, ...}], nextToken}"""
        return self._request("GET", f"/transaction/codi/qr/{qr_id}")


class PeySimulado(Pey):
    """Para desarrollar y hacer el demo sin cuenta activa en Pey. Nunca mueve dinero real."""

    def __init__(self, *args, **kwargs):
        super().__init__(api_key="simulado", *args, **kwargs)

    def _request(self, metodo, ruta, **kwargs):
        import uuid as _uuid
        body = kwargs.get("json") or {}
        if ruta == "/codi/qr":
            qr_id = "SIM" + _uuid.uuid4().hex[:17].upper()
            return {"id": qr_id, "qrString": f"SIMULADO|{qr_id}|{body.get('amount')}", "qrImage": None}
        if ruta == "/codi/pn":
            return {"transactionId": "SIMTX" + _uuid.uuid4().hex[:20].upper(), "codiId": "0" * 20}
        if ruta == "/bank-account":
            return {"id": "SIMACC" + _uuid.uuid4().hex[:10].upper(), "codiStatus": "ACTIVE"}
        if ruta.startswith("/transaction/codi/qr/"):
            return {"items": [], "nextToken": None}
        if ruta.startswith("/transaction/"):
            return {"status": "PENDING"}
        return {}


def cliente_pey():
    """Regresa el cliente real o el simulado según PEY_MODO en el .env."""
    return PeySimulado() if settings.PEY_MODO == "simulado" else Pey()
