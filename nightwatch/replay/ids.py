from __future__ import annotations

import hashlib


def release_image(name: str) -> str:
    return hashlib.sha256(f"shoplite:{name}".encode()).hexdigest()


CONFIG = hashlib.sha256(b"config:default").hexdigest()


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
