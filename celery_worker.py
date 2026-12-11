"""Celery entry point.

    celery -A celery_worker.celery worker --loglevel=info
    celery -A celery_worker.celery beat   --loglevel=info
"""
from backend import create_app
from backend.tasks import celery

flask_app = create_app()
