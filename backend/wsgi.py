"""Entry point: `flask --app wsgi run --port 5001` or `gunicorn wsgi:app`."""
import sys

from app import create_app
from app.config import ConfigError

try:
    app = create_app()
except ConfigError as exc:
    sys.stderr.write(f"Configuration error: {exc}\n")
    sys.exit(1)

if __name__ == "__main__":
    app.run(port=app.extensions["wwe"]["config"].port)
