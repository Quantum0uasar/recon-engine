"""Seed and reconcile on boot if the database is absent."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import models  # noqa: E402


def main():
    if models.DB_PATH.exists():
        print("database present, skipping seed")
        return
    subprocess.run([sys.executable, "scripts/seed.py"], check=True)
    subprocess.run([sys.executable, "scripts/run.py"], check=True)


if __name__ == "__main__":
    main()
