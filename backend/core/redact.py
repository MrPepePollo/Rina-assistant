"""Limpia la salida de terminal y quita secretos antes de guardarla o enseñársela a un modelo."""
import re

MASK = "[secreto]"
MAX_LINES = 200
MAX_CHARS = 16000

ANSI = re.compile(r"\x1b(?:\][^\x07\x1b]*(?:\x07|\x1b\\)|\[[0-?]*[ -/]*[@-~]|[@-Z\\^_])")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
SENSITIVE_NAME = (
    r"[\w.-]*(?:pass(?:word|wd|phrase)?|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|"
    r"credentials?|session[_-]?key|(?<=[_-])pwd)"
)
VALUE = r"""(?:"[^"\n]*"|'[^'\n]*'|[^\s"',;&]+)"""
LONG_BLOB = re.compile(r"(?<![\w+=-])[A-Za-z0-9+_=-]{40,}(?![\w+=-])")

# El orden importa: primero los formatos completos y después los nombres de variable.
PATTERNS = [
    (re.compile(r"-----BEGIN [^\n-]*PRIVATE KEY-----.*?(?:-----END [^\n-]*-----|\Z)", re.S), MASK),
    (re.compile(r"\b(?:sk-(?:ant-)?[\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|xox[abeoprs]-[\w-]{10,}"
                r"|(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[\w-]{30,}|ya29\.[\w.-]{16,}|sbp_\w{16,}|sb_secret_\w{10,}|npm_\w{20,}"
                r"|pypi-[\w-]{16,}|hf_\w{20,}|dop_v1_\w{20,}|SG\.[\w-]{16,}\.[\w-]{16,}|[sr]k_(?:live|test)_\w{10,})"), MASK),
    (re.compile(r"(waInstance\d+/\w+/)[\w-]+"), rf"\1{MASK}"),  # Green API lleva el token en la URL.
    (re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*"), MASK),
    (re.compile(r"(?i)\b(authorization|proxy-authorization)(\s*[:=]\s*)[^\n\"']+"), rf"\1\2{MASK}"),
    (re.compile(r"(?i)\b(set-cookie|cookie|x-api-key)(\s*:\s*)[^\n\"']+"), rf"\1\2{MASK}"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[\w.~+/=-]{8,}"), rf"\1 {MASK}"),
    (re.compile(r"\b([a-z][a-z0-9+.-]*://[^\s:/@]*:)[^\s/@]+@"), rf"\1{MASK}@"),
    (re.compile(rf"""(?i)(--?{SENSITIVE_NAME}(?:=|\s+))({VALUE})"""), rf"\1{MASK}"),
    (re.compile(rf"""(?i)(["']?{SENSITIVE_NAME}["']?\s*[:=]\s*)({VALUE})"""), rf"\1{MASK}"),
    (re.compile(r"\b(mysql(?:dump)?\b[^\n|;&]*?\s-p)(\S+)"), rf"\1{MASK}"),
    (re.compile(r"\b(sshpass\s+-p\s*)(\S+)"), rf"\1{MASK}"),
    (re.compile(r"\b(curl\b[^\n|;&]*?\s(?:-u|--user)\s+[^\s:]+:)(\S+)"), rf"\1{MASK}"),
]


def _mask_blob(match):
    """Tapa cadenas largas con aspecto aleatorio. Los hashes hexadecimales son comunes en logs y se conservan."""
    blob = match.group()
    mixed = any(c.islower() for c in blob) and any(c.isupper() for c in blob) and any(c.isdigit() for c in blob)
    return MASK if mixed else blob


def redact(text):
    for pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    return LONG_BLOB.sub(_mask_blob, text)


def clean_output(raw):
    """Deja solo el texto que se ve en pantalla: sin colores y con cada barra de progreso en su último estado."""
    text = ANSI.sub("", raw).replace("\r\n", "\n")
    lines = (CONTROL.sub("", line.rsplit("\r", 1)[-1]).rstrip() for line in text.split("\n"))
    return "\n".join(lines).strip("\n")


def clip_tail(text, max_chars=MAX_CHARS, max_lines=MAX_LINES):
    """Conserva el final, que es donde suele estar el error, empezando en un inicio de línea."""
    lines = text.split("\n")[-max_lines:]
    clipped = "\n".join(lines)
    if len(clipped) > max_chars:
        clipped = clipped[-max_chars:]
        if "\n" in clipped:
            clipped = clipped.split("\n", 1)[1]
    return clipped


def safe_tail(raw):
    return clip_tail(redact(clean_output(raw)))
