"""Central configuration. Every value can be overridden with an environment variable."""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Config:
    SECRET_KEY = os.environ.get("EMP_SECRET_KEY", "emp-v2-dev-secret-change-me")
    DATABASE = os.environ.get("EMP_DATABASE", os.path.join(BASE_DIR, "emp_v2.sqlite3"))

    # Auth token lifetime (seconds)
    TOKEN_MAX_AGE = int(os.environ.get("EMP_TOKEN_MAX_AGE", 60 * 60 * 12))

    # Redis: used for caching (DB 0) and as Celery broker/backend (DB 1, 2)
    REDIS_URL = os.environ.get("EMP_REDIS_URL", "redis://localhost:6379/0")
    CELERY_BROKER_URL = os.environ.get("EMP_CELERY_BROKER", "redis://localhost:6379/1")
    CELERY_RESULT_BACKEND = os.environ.get("EMP_CELERY_BACKEND", "redis://localhost:6379/2")
    CACHE_TIMEOUT = int(os.environ.get("EMP_CACHE_TIMEOUT", 120))

    # Background job outputs
    EXPORT_DIR = os.environ.get("EMP_EXPORT_DIR", os.path.join(BASE_DIR, "exports"))
    OUTBOX_DIR = os.environ.get("EMP_OUTBOX_DIR", os.path.join(BASE_DIR, "outbox"))

    # Mail (MailHog defaults: smtp on 1025, web UI on 8025). Leave SMTP_HOST empty
    # to only write mails to the outbox folder.
    SMTP_HOST = os.environ.get("EMP_SMTP_HOST", "localhost")
    SMTP_PORT = int(os.environ.get("EMP_SMTP_PORT", 1025))
    MAIL_FROM = os.environ.get("EMP_MAIL_FROM", "noreply@emp.local")
    # Optional Google Chat webhook for daily reminders
    GCHAT_WEBHOOK = os.environ.get("EMP_GCHAT_WEBHOOK", "")

    # Pre-created superuser
    ADMIN_EMAIL = os.environ.get("EMP_ADMIN_EMAIL", "admin@emp.com")
    ADMIN_PASSWORD = os.environ.get("EMP_ADMIN_PASSWORD", "admin123")
