# ✅ Palomita POS

**El punto de venta de bolsillo para cobrar con CoDi, sin comisiones y sin comprar equipo.**

Proyecto para el [Hackatón México 2026](https://hackatonmexico.com/), construido con la API de [Pey](https://docs.pey.mx/).

## El problema
Millones de vendedores en México (puestos, tianguis, comercios pequeños y servicios a domicilio) siguen cobrando en efectivo:
- Las terminales de tarjeta cobran **comisión por cada venta**.
- CoDi no cobra comisión, pero es **difícil de usar**: cada banco lo esconde en un menú distinto y no hay una forma sencilla de llevar las ventas.
- El vendedor **no sabe cuánto vendió** hasta que cuenta el dinero al final del día.

## La solución
Palomita POS convierte cualquier celular en un punto de venta sencillo:
- **Productos como botones grandes:** "Elote $40", "Esquite $35". Tocas, se suman y das **Cobrar**.
- **Tres formas de cobrar:** QR de CoDi en pantalla, cobro directo al celular del cliente o efectivo.
- **"Recibiste 40 pesos":** cuando el pago entra, el celular lo dice en voz alta y el smartwatch vibra. La confirmación llega directo de CoDi, no de una captura del cliente.
- **Corte del día:** cuánto vendiste, cuánto fue CoDi y cuánto efectivo, y qué productos se vendieron más.
- **Sin comisiones y sin equipo extra:** el dinero llega directo a la cuenta bancaria del vendedor, en cualquier banco.

## ¿Para quién?
Vendedores informales, pequeños comercios y personas que cobran por sus servicios y quieren dejar el efectivo sin pagar comisiones.

## Tecnología
- **Backend:** Django + Django REST Framework + PostgreSQL (Docker)
- **Pagos:** API de Pey (cobros CoDi por QR y por notificación al celular, webhooks firmados con Standard Webhooks)
- **App:** PWA instalable en Android y web; avisos en Galaxy Watch (Wear OS)
- **Seguridad:** verificación de firma y doble confirmación de cada pago con Pey; llaves fuera del código

## Correr el proyecto
Requisitos: Docker y Docker Compose.

```bash
cp .env.example .env          # llena tus valores (API key y secreto del webhook de Pey)
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py test   # pruebas automáticas
```

- `PEY_MODO=simulado` permite probar todo sin cuenta de Pey (botón "Simular pago"); `PEY_MODO=real` usa la API de Pey.
- El webhook de Pey se configura apuntando a `https://TU-DOMINIO/webhooks/pey/`.
- Para publicarlo con HTTPS se incluye un servicio de Cloudflare Tunnel en `docker-compose.yml`.

## Estado
🚧 En desarrollo (noviembre–diciembre 2026).

## Autor
Christian Striegl Walker, León, Guanajuato
