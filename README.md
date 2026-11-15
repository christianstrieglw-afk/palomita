# ✅ Palomita

**Paga con CoDi en un toque, igual con cualquier banco y sin fraudes.**

Proyecto para el [Hackatón México 2026](https://hackatonmexico.com/), construido con la API de [Pey](https://docs.pey.mx/).

## El problema
CoDi permite pagar al instante y sin comisiones, pero casi nadie lo usa:
- **Es difícil de encontrar:** cada banco lo esconde en un menú distinto.
- **No da confianza:** QR falsos pegados encima del original y capturas de pagos que nunca se hicieron.

## La solución
- **Un solo botón, "Escanear":** el cliente escanea y le llega el cobro a su banco; solo confirma con su huella.
- **QR firmados digitalmente:** el cliente ve "✅ negocio verificado". Si el QR es falso o alterado, la app lo detecta.
- **Confirmación real:** el vendedor escucha "Recibiste 40 pesos" en su celular o siente la vibración en su smartwatch, sin depender de capturas.

Pensado para vendedores informales y personas comunes que quieren recibir pagos de forma fácil y segura.

## Tecnología
- Backend: Django + Django REST Framework + PostgreSQL (Docker)
- Pagos: API de Pey (cobros CoDi por QR y notificación al celular, webhooks firmados)
- Seguridad: firmas Ed25519 en los QR, verificación Standard Webhooks
- Apps: PWA web, Android (TWA) y Wear OS (Galaxy Watch)

## Estado
🚧 En desarrollo (noviembre–diciembre 2026).

## Autor
Christian Striegl Walker, León, Guanajuato
