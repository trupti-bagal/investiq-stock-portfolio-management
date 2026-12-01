"""Production WSGI entry point.

Run with a production server, for example:

    gunicorn --bind 0.0.0.0:5000 --workers 2 --timeout 60 wsgi:app

The Flask development server is intentionally not used in production.
"""
from app import app  # noqa: F401
