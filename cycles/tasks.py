from celery import shared_task

from cycles.scheduler import close_due_cycles, open_due_retrospectives, start_due_cycles


@shared_task(name="cycles.tasks.start_due_weekly_cycles")
def start_due_weekly_cycles():
    return start_due_cycles()


@shared_task(name="cycles.tasks.open_due_retrospectives")
def open_due_retrospectives_task():
    return open_due_retrospectives()


@shared_task(name="cycles.tasks.close_due_cycles")
def close_due_cycles_task():
    return close_due_cycles()
