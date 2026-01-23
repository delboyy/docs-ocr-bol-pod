import logging

from celery import Celery
from celery.signals import worker_ready

from worker.config import settings

logger = logging.getLogger(__name__)

celery_app = Celery(
    "receipt_autopilot",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)


# Let Celery discover tasks without importing them here (avoids circular imports)
celery_app.autodiscover_tasks(["worker.tasks"])


@worker_ready.connect
def _worker_ready(sender=None, **kwargs):
    logger.info("Worker booted")
