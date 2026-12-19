"""Synthetic credentials assembled at test time.

No secret-shaped literal is stored in this repository: every value is built from short
fragments plus deterministic pseudo-random characters, so secret scanners and push
protection have nothing to match in the test sources themselves.
"""

from __future__ import annotations

import base64
import hashlib
import string
from dataclasses import dataclass

UPPER_DIGITS = string.ascii_uppercase + string.digits
ALNUM = string.ascii_letters + string.digits


def pseudo_random(seed: str, length: int, alphabet: str = ALNUM) -> str:
    characters: list[str] = []
    counter = 0
    while len(characters) < length:
        digest = hashlib.sha256(f"{seed}:{counter}".encode()).digest()
        characters.extend(alphabet[byte % len(alphabet)] for byte in digest)
        counter += 1
    return "".join(characters[:length])


@dataclass(frozen=True)
class SyntheticSecrets:
    aws_key_id: str
    github_token: str
    slack_token: str
    stripe_key: str
    password: str
    pem_header: str
    pem_body: tuple[str, ...]
    pem_footer: str
    db_password: str

    def values(self) -> list[str]:
        return [
            self.aws_key_id,
            self.github_token,
            self.slack_token,
            self.stripe_key,
            self.password,
            self.db_password,
            *self.pem_body,
        ]

    def pem_block(self) -> str:
        return "\n".join([self.pem_header, *self.pem_body, self.pem_footer])


def synthetic_secrets(seed: str = "fixture") -> SyntheticSecrets:
    body = base64.b64encode(hashlib.sha512(f"{seed}-pem".encode()).digest() * 3).decode("ascii")
    kind = "RSA " + "PRIVATE"
    return SyntheticSecrets(
        aws_key_id="AK" + "IA" + pseudo_random(f"{seed}-aws", 16, UPPER_DIGITS),
        github_token="gh" + "p_" + pseudo_random(f"{seed}-gh", 36),
        slack_token="xo" + "xb-" + pseudo_random(f"{seed}-slack", 30),
        stripe_key="sk" + "_li" + "ve_" + pseudo_random(f"{seed}-stripe", 28),
        password=pseudo_random(f"{seed}-password", 18),
        pem_header="-----BEGIN " + kind + " KEY-----",
        pem_body=tuple(body[index : index + 64] for index in range(0, len(body), 64)),
        pem_footer="-----END " + kind + " KEY-----",
        db_password=pseudo_random(f"{seed}-db", 16),
    )


def fragments(value: str, width: int = 10) -> list[str]:
    """Every window of a value, so a partial leak is caught as well as a whole one."""
    if len(value) <= width:
        return [value]
    return [value[index : index + width] for index in range(len(value) - width + 1)]
