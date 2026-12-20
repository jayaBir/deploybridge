"""Create a fresh development-only configuration without printing credentials."""

import secrets
from pathlib import Path

if __name__ == "__main__":
    with Path(".env").open("x", encoding="ascii") as f:
        f.write("APP_ENV=development\n")
        for key in (
            "ADMIN_PASSWORD",
            "API_PASSWORD",
            "WORKER_PASSWORD",
            "TOKEN_A_SOURCE",
            "TOKEN_A_READER",
            "TOKEN_B_SOURCE",
            "TOKEN_B_READER",
        ):
            f.write(f"{key}={secrets.token_hex(32)}\n")
