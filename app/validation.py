"""Input validation: everything a user types is checked here before it reaches the database.

Allow-lists (exactly what IS allowed) are safer than block-lists (guessing what's bad).
SQL injection is separately prevented by always passing values as query parameters (%s),
never by building SQL strings.
"""
import re

STOCK_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")       # AAPL, BRK.B, RDS-A
FX_RE = re.compile(r"^[A-Z]{3}/[A-Z]{3}$")               # USD/INR
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$")


class ValidationError(ValueError):
    pass


def clean_symbol(kind: str, raw: str) -> str:
    symbol = (raw or "").strip().upper()
    if kind == "stock" and STOCK_RE.fullmatch(symbol):
        return symbol
    if kind == "fx" and FX_RE.fullmatch(symbol):
        base, quote = symbol.split("/")
        if base == quote:
            raise ValidationError("Base and quote currency must differ.")
        return symbol
    if kind not in ("stock", "fx"):
        raise ValidationError("Kind must be 'stock' or 'fx'.")
    example = "AAPL" if kind == "stock" else "USD/INR"
    raise ValidationError(f"'{raw[:20]}' is not a valid {kind} symbol (example: {example}).")


def clean_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if not EMAIL_RE.fullmatch(email):
        raise ValidationError("That doesn't look like a valid email address.")
    return email


def clean_name(raw: str, what: str = "Name", max_len: int = 80) -> str:
    name = " ".join((raw or "").split())  # trim and collapse whitespace
    if not 1 <= len(name) <= max_len:
        raise ValidationError(f"{what} must be 1-{max_len} characters.")
    return name


def clean_role(raw: str) -> str:
    if raw not in ("manager", "member"):
        raise ValidationError("Role must be 'manager' or 'member'.")
    return raw
