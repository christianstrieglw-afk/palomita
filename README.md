# ✅ Palomita POS

**El punto de venta de bolsillo para cobrar con CoDi, sin comisiones y sin comprar equipo.**

🌐 **App en vivo:** https://palomita.strieagle.com  
🎬 **Video demo:** https://www.youtube.com/watch?v=O-NGNhHoVSE

Proyecto para el [Hackatón México 2026](https://hackatonmexico.com/), construido con la API de [Pey](https://docs.pey.mx/).

## El problema
Millones de vendedores en México (puestos, tianguis, comercios pequeños y servicios a domicilio) siguen cobrando en efectivo:
- Las terminales de tarjeta cobran **comisión por cada venta**.
- CoDi no cobra comisión, pero es **difícil de usar**: cada banco lo esconde en un menú distinto y no hay una forma sencilla de llevar las ventas.
- El vendedor **no sabe cuánto vendió** hasta que cuenta el dinero al final del día.

## La solución
Palomita POS convierte cualquier celular en un punto de venta hecho para la calle:

- 🎙️ **Pide con la voz:** "Cóbrame dos elotes con queso y un refresco con QR". La app arma la venta, la repite en voz alta y la deja lista para cobrar. Ideal con las manos ocupadas y una fila enfrente.
- 🛒 **Productos como botones grandes:** tocas, se suman y das **Cobrar**. También acepta montos libres.
- 💳 **Tres formas de cobrar:** QR de CoDi en pantalla, cobro directo al celular del cliente o efectivo.
- 🔊 **"Recibiste 40 pesos":** cuando el pago entra, el celular lo dice en voz alta. La confirmación viene de CoDi a través de Pey (con doble verificación), no de una captura del cliente.
- 🧾 **Ticket por WhatsApp:** con un toque, el cliente recibe su ticket con un link a su comprobante.
- 📊 **Corte del día:** cuánto vendiste, cuánto fue CoDi (en tu banco) y cuánto efectivo (en tu caja), y qué productos se vendieron más.
- 📱 **Se instala como app** en Android desde el navegador. Sin equipo extra y sin comisiones: el dinero llega directo a la cuenta del vendedor, en cualquier banco.

## ¿Para quién?
Vendedores informales, pequeños comercios y personas que cobran por sus servicios y quieren dejar el efectivo sin pagar comisiones.

## Cómo funciona
```
Celular del vendedor (PWA)  ⇄  Servidor Palomita (Django)  ⇄  API de Pey  ⇄  CoDi / Banxico
```
1. El vendedor arma la venta (con botones o con la voz) y elige cómo cobrar.
2. El servidor pide a Pey un cobro CoDi (QR o notificación al celular) hacia la cuenta del vendedor.
3. El cliente paga desde la app de su banco.
4. Pey avisa al servidor (webhook firmado) y el servidor vuelve a consultar a Pey para confirmar monto y estado.
5. El celular del vendedor anuncia el pago y puede mandar el ticket por WhatsApp.

## Tecnología
- **Backend:** Django + Django REST Framework + PostgreSQL, en Docker
- **Pagos:** API de Pey (cobros CoDi por QR y por notificación al celular, consulta de transacciones, webhooks con Standard Webhooks)
- **App:** PWA instalable; voz con Web Speech API (dictado y lectura en español de México)
- **Publicación:** Cloudflare Tunnel con HTTPS
- **Seguridad:** la API key vive solo en el servidor; verificación de firma de webhooks, doble confirmación de cada pago y aislamiento de datos por negocio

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
✅ Funcionando en producción con cobros reales de CoDi a través de Pey (diciembre 2026).

## Autor
Christian Striegl Walker, León, Guanajuato
