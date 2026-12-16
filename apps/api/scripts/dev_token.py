"""Mint a short-lived HS256 dev token (ENVIRONMENT=local only; ADR-0004) for curl / API exploration.

    python scripts/dev_token.py owner@demo.example.com [--name "Demo Owner"] [--ttl 3600]

Use as:  Authorization: Bearer <token>   plus   X-Organization-Id: <org uuid>
The API must run with ENVIRONMENT=local DEV_AUTH_ENABLED=true and the same DEV_AUTH_SECRET.
"""

from __future__ import annotations

import argparse
import sys

from agentforge.core.config import get_settings
from agentforge.core.security import mint_dev_token


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("email")
    ap.add_argument("--name", default=None)
    ap.add_argument("--ttl", type=int, default=3600)
    args = ap.parse_args()
    settings = get_settings()
    if settings.environment != "local":
        raise SystemExit("Dev tokens are only available with ENVIRONMENT=local.")
    sys.stdout.write(
        mint_dev_token(
            settings, subject=f"dev|{args.email}", email=args.email, name=args.name, ttl_seconds=args.ttl
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
