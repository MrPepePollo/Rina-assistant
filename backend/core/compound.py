"""«Pausa y sal del canal» son dos órdenes. Sin esto, la primera que coincide se queda con toda la frase y la otra se pierde."""
import re

CONNECTOR = re.compile(r"\s*(?:[,;]\s*)?\b(?:y\s+(?:luego|despu[eé]s|tambi[eé]n|entonces|ahora)|y|e|luego|despu[eé]s|entonces)\b\s*|\s*[,;]\s*", re.I)
EDGES = " \t\n¿?¡!.,:;"
LEAD = re.compile(r"^(?:(?:rina|irina)\s*[,:]?\s+|por\s+favor\s*,?\s+|primero\s*,?\s+|(?:puedes|podr[ií]as)\s+)+", re.I)
TAIL = re.compile(r"\s*,?\s*(?:por\s+favor|rina)$", re.I)
# Solo se separa si cada parte empieza por una acción: «pon Simon y Garfunkel» y «apunta sal y pimienta» siguen siendo una.
ACTION = re.compile(
    r"^(?:pausa(?:r|la)?|p[aá]usala|p[oó]n(?:er|me|le|la)?|dale|reproduc(?:e|ir|eme)|reanuda(?:r)?|contin[uú]a(?:r)?|sigue|salta(?:r)?|siguiente"
    r"|p[aá]sa(?:r|la)?|cambia(?:r)?|c[aá]mbiala|sube|subir|s[uú]be(?:le|lo)|baja|bajar|b[aá]ja(?:le|lo)|silencia(?:r)?|para(?:r)?\s+(?:la|esta|esa)|det[eé]n|detener|quita(?:r)?"
    r"|entra(?:r)?|[uú]nete|con[eé]ctate|m[eé]tete|sal|s[aá]lte|salir|descon[eé]ctate|desconecta(?:r)?|deja(?:r)?|transmite"
    r"|abre|abrir|[aá]bre(?:me|lo)|cierra|cerrar|ci[eé]rra(?:me|lo)|lanza(?:r)?|inicia(?:r)?|arranca(?:r)?|ejecuta(?:r)?|apaga(?:r)?|enciende|prende"
    r"|muestra(?:me)?|ens[eé][nñ]a(?:me)?|vuelve|rep[ií]te(?:la)?|reinicia(?:r)?)\b", re.I)


def _clean(part):
    part = TAIL.sub("", part.strip(EDGES)).strip(EDGES)
    return LEAD.sub("", part).strip(EDGES)


def split_orders(text):
    """Las órdenes de la frase, en el orden dicho. Devuelve None si no son varias órdenes claras."""
    parts = [_clean(part) for part in CONNECTOR.split(_clean(text))]  # Primero el «Rina,» inicial: su coma no separa nada.
    parts = [part for part in parts if part]
    if len(parts) < 2 or not all(ACTION.match(part) for part in parts):
        return None
    return parts


def merge_replies(replies):
    """Una sola respuesta: Rina lo dice todo seguido, sin que una frase corte a la anterior."""
    merged = {}
    for reply in replies:
        merged.update({key: value for key, value in reply.items() if value is not None})
    merged["ja"] = "".join(reply["ja"] for reply in replies)
    merged["es"] = " ".join(reply["es"] for reply in replies)
    return merged
