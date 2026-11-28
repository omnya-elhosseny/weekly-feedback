from celery import shared_task

from cycles.scheduler import open_due_retrospectives, start_due_cycles


@shared_task(name="cycles.tasks.start_due_weekly_cycles")
def start_due_weekly_cycles():
    return start_due_cycles()


@shared_task(name="cycles.tasks.open_due_retrospectives")
def open_due_retrospectives_task():
    return open_due_retrospectives()
