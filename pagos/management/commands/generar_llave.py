import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Genera la llave Ed25519 para firmar los QR. Copia el valor a QR_LLAVE_PRIVADA en el .env"

    def handle(self, *args, **opts):
        llave = Ed25519PrivateKey.generate()
        raw = llave.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        self.stdout.write(f"QR_LLAVE_PRIVADA={base64.b64encode(raw).decode()}")
