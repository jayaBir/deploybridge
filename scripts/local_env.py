"""Create a fresh development-only configuration without printing credentials."""

import secrets
from pathlib import Path

if __name__ == "__main__":
    if Path(".env").exists():
        existing = Path(".env").read_text().splitlines()
        with Path(".env").open("a", encoding="ascii") as f:
            for key in (
                "TOKEN_A_MANAGER",
                "TOKEN_B_MANAGER",
                "TOKEN_A_LEAD",
                "DISPATCH_PASSWORD",
                "A1_SIGNING_KEY",
            ):
                if not any(line.startswith(key + "=") for line in existing):
                    f.write(f"\n{key}={secrets.token_hex(32)}\n")
        raise SystemExit(0)
    with Path(".env").open("x", encoding="ascii") as f:
        f.write("APP_ENV=development\n")
        for key in (
            "ADMIN_PASSWORD",
            "DISPATCH_PASSWORD",
            "A1_SIGNING_KEY",
            "TOKEN_A_LEAD",
            "API_PASSWORD",
            "WORKER_PASSWORD",
            "TOKEN_A_MANAGER",
            "TOKEN_B_MANAGER",
            "TOKEN_A_SOURCE",
            "TOKEN_A_READER",
            "TOKEN_B_SOURCE",
            "TOKEN_B_READER",
        ):
            f.write(f"{key}={secrets.token_hex(32)}\n")
