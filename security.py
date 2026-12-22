import hashlib
import hmac
import re
import secrets
import string
from werkzeug.security import check_password_hash, generate_password_hash


def hash_password(plain: str) -> str:
    """Hache un mot de passe avec un sel aléatoire (Werkzeug)."""
    return generate_password_hash(plain)


def is_legacy_sha256(stored: str) -> bool:
    """Détecte les empreintes initiales générées par le script SQL d'amorçage."""
    return bool(stored and stored.startswith("sha256$"))


def verify_password(plain: str, stored: str) -> bool:
    """Vérifie un mot de passe contre une empreinte Werkzeug ou sha256 salée."""
    if not stored or plain is None:
        return False
    if is_legacy_sha256(stored):
        parts = stored.split("$", 2)
        if len(parts) != 3:
            return False
        _, salt, expected = parts
        computed = hashlib.sha256((salt + plain).encode("utf-8")).hexdigest()
        return hmac.compare_digest(computed, expected)
    return check_password_hash(stored, plain)


def generate_temp_password(length: int = 12) -> str:
    """Génère un mot de passe temporaire conforme aux règles de complexité."""
    specials = "!@#$%&*"
    chars = string.ascii_letters + string.digits + specials
    while True:
        pwd = "".join(secrets.choice(chars) for _ in range(length))
        ok, _ = validate_password(pwd)
        if ok:
            return pwd


def validate_password(mdp: str) -> tuple[bool, str]:
    if len(mdp) < 8:
        return False, "Le mot de passe doit contenir au moins 8 caractères."
    if not re.search(r"[A-Za-z]", mdp):
        return False, "Le mot de passe doit contenir au moins une lettre."
    if not re.search(r"\d", mdp):
        return False, "Le mot de passe doit contenir au moins un chiffre."
    if not re.search(r'[!@#$%^&*(),.?":{}|<>_\-]', mdp):
        return False, "Le mot de passe doit contenir au moins un caractère spécial."
    return True, ""


def validate_email(email: str) -> tuple[bool, str]:
    pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    if not re.match(pattern, email or ""):
        return False, "Format d'adresse e-mail invalide (ex. : nom@domaine.sn)."
    return True, ""