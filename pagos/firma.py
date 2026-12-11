"""QR firmados con Ed25519.

El QR que muestra el vendedor contiene una URL nuestra con una firma digital:
    https://tuapp.mx/p/<cobro_id>?s=<firma>
La firma cubre: id del cobro + slug del negocio + monto. Si alguien pega un QR
falso o altera el monto, la firma no coincide y la app muestra la alerta.
"""
import base64

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.conf import settings


def _b64url(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _b64url_decode(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _llave():
    if not settings.QR_LLAVE_PRIVADA:
        raise RuntimeError("Falta QR_LLAVE_PRIVADA. Genérala con: python manage.py generar_llave")
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(settings.QR_LLAVE_PRIVADA))


def _mensaje(cobro) -> bytes:
    return f"{cobro.id}|{cobro.negocio.slug}|{cobro.monto:.2f}".encode()


def firmar(cobro) -> str:
    return _b64url(_llave().sign(_mensaje(cobro)))


def verificar(cobro, firma: str) -> bool:
    try:
        _llave().public_key().verify(_b64url_decode(firma), _mensaje(cobro))
        return True
    except (InvalidSignature, ValueError):
        return False


def url_qr(cobro) -> str:
    return f"{settings.URL_PUBLICA.rstrip('/')}/p/{cobro.id}?s={firmar(cobro)}"
