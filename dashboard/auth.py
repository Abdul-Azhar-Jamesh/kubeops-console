"""Local single-operator authentication. No built-in or generated fallback password."""

import base64
import binascii
import os
from hmac import compare_digest


def load_token():
    token = os.environ.get("KUBEOPS_OPERATOR_TOKEN", "")
    if len(token) < 32 or not token.isascii() or not token.isprintable() or token.strip() != token:
        raise ValueError("Set KUBEOPS_OPERATOR_TOKEN to a random ASCII token of at least 32 characters.")
    return token


def authorized(header, token):
    if not token or not header:
        return False
    try:
        scheme, value = header.split(" ", 1)
        if scheme.lower() == "basic":
            username, value = base64.b64decode(value, validate=True).decode("utf-8").split(":", 1)
            if username != "operator":
                return False
        elif scheme.lower() != "bearer":
            return False
        return compare_digest(value.encode("utf-8"), token.encode("utf-8"))
    except (ValueError, UnicodeError, binascii.Error):
        return False
