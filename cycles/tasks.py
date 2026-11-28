from celery import shared_task

from cycles.scheduler import start_due_cycles


@shared_task(name="cycles.tasks.start_due_weekly_cycles")
def start_due_weekly_cycles():
    return start_due_cycles()
