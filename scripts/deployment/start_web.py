"""Prepare the database, migrate it, and start the web application."""

import os
import subprocess
import sys


def main() -> None:
    subprocess.run(
        [sys.executable, "-m", "scripts.deployment.prepare_database"],
        check=True,
    )
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
    )
    os.execvp(
        "uvicorn",
        [
            "uvicorn",
            "app.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            os.environ.get("PORT", "8000"),
            "--proxy-headers",
            "--forwarded-allow-ips=*",
        ],
    )


if __name__ == "__main__":
    main()
