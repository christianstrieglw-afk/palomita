"""Entiende pedidos dichos en voz alta: "cóbrame dos elotes con queso y un refresco en efectivo".

El reconocimiento de voz lo hace el celular (Web Speech API); aquí solo interpretamos el texto,
así se puede probar sin micrófono y funciona igual con lo que el usuario escriba.
"""
import re
import unicodedata
from difflib import SequenceMatcher

NUMEROS = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
    "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "quince": 15,
    "veinte": 20, "docena": 12, "par": 2,
}
RELLENO = {
    "cobrame", "cobra", "cobrale", "cobrar", "cobre", "vende", "vendeme", "vender", "dame", "me", "das",
    "quiero", "porfa", "por", "favor", "oye", "palomita", "peter", "ponme", "pon", "agrega", "agregame",
    "el", "la", "los", "las", "unos", "unas", "de", "del", "a", "al", "para", "pfv",
}
CONECTORES = {"con", "de", "y", "sin", "a", "la", "el"}


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9ñ ,.$]", " ", t)


def _igual(a: str, b: str) -> bool:
    """Compara palabras aceptando plurales y pequeños errores del reconocimiento de voz."""
    if a == b or a in (b + "s", b + "es") or b in (a + "s", a + "es"):
        return True
    return len(a) > 3 and len(b) > 3 and SequenceMatcher(None, a, b).ratio() >= 0.8


def _palabras_clave(nombre: str):
    return [w for w in normalizar(nombre).split() if w not in CONECTORES]


def _buscar_producto(frase: list[str], productos):
    """Regresa el producto cuyo nombre aparece completo en la frase; si hay varios, el más específico."""
    mejor, mejor_n = None, 0
    for p in productos:
        clave = _palabras_clave(p.nombre)
        if not clave:
            continue
        coinciden = sum(1 for w in clave if any(_igual(w, f) for f in frase))
        if coinciden == len(clave) and coinciden > mejor_n:
            mejor, mejor_n = p, coinciden
    return mejor


def _metodo(texto: str):
    tel = re.sub(r"\D", "", " ".join(re.findall(r"\d[\d\s-]{8,}\d", texto)))[-10:]
    if re.search(r"\bcelular\b|\bnumero\b|\btelefono\b", texto) or len(tel) == 10:
        return "CODI_CEL", tel
    if re.search(r"\befectivo\b|\bcash\b|\bbilletes?\b", texto):
        return "EFECTIVO", ""
    if re.search(r"\bqr\b|\bcodi\b|\bcodigo\b|\btransferencia\b", texto):
        return "CODI_QR", ""
    return None, ""


def interpretar(texto: str, productos) -> dict:
    """-> {"items": [{"producto": id, "nombre", "cantidad"}], "metodo", "telefono", "no_entendi": [frases]}"""
    t = normalizar(texto)
    metodo, telefono = _metodo(t)
    # quitar la parte de la forma de pago y el teléfono para no confundirlos con productos
    t = re.sub(r"\b(en|con|por|al|a su)\s+(efectivo|qr|codi|celular|transferencia|cash)\b.*", " ", t)
    t = re.sub(r"\d[\d\s-]{8,}\d", " ", t)
    t = t.replace("media docena", "6")

    items, no_entendi = {}, []
    for segmento in re.split(r",|\.|\by\b|\bmas\b|\bademas\b|\btambien\b", t):
        palabras = [w for w in segmento.split() if w not in RELLENO]
        if not palabras:
            continue
        cantidad = 1
        if palabras[0].isdigit():
            cantidad = max(1, min(int(palabras[0]), 99))
            palabras = palabras[1:]
        elif palabras[0] in NUMEROS:
            cantidad = NUMEROS[palabras[0]]
            palabras = palabras[1:]
        if not palabras:
            continue
        p = _buscar_producto(palabras, productos)
        if p:
            if p.id in items:
                items[p.id]["cantidad"] += cantidad
            else:
                items[p.id] = {"producto": p.id, "nombre": p.nombre, "emoji": p.emoji,
                               "precio": str(p.precio), "cantidad": cantidad}
        else:
            no_entendi.append(" ".join(palabras))
    return {"items": list(items.values()), "metodo": metodo, "telefono": telefono, "no_entendi": no_entendi}
