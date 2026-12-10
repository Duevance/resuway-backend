from celery import Celery
from app.core.config import settings
broker=settings.celery_broker_url or settings.redis_url or "redis://localhost:6379/0"
celery_app=Celery("career_backend",broker=broker,backend=settings.celery_result_backend or broker,include=["app.tasks.jobs"])
celery_app.conf.update(task_serializer="json",accept_content=["json"],result_serializer="json",timezone="UTC",enable_utc=True,task_acks_late=True,worker_prefetch_multiplier=1,task_soft_time_limit=240,task_time_limit=300,task_track_started=True,beat_schedule={"reconcile-payments-hourly":{"task":"app.tasks.jobs.reconcile_pending","schedule":3600.0}})
