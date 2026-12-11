from celery import shared_task


@shared_task(name="apps.common.tasks.ping")
def ping() -> str:
    return "pong"
