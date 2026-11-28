from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone

from cycles.models import Cycle
from teams.models import TeamSchedule


def _resolve_local_time(local_date, local_time, zone):
    """Resolve a local wall time, choosing the first fold and shifting DST gaps forward."""
    naive = datetime.combine(local_date, local_time)
    candidates = [naive.replace(tzinfo=zone, fold=fold) for fold in (0, 1)]
    round_trips = [candidate.astimezone(UTC).astimezone(zone) for candidate in candidates]

    for candidate, round_trip in zip(candidates, round_trips):
        if round_trip.replace(tzinfo=None) == naive:
            return candidate

    future_local_times = [
        round_trip for round_trip in round_trips if round_trip.replace(tzinfo=None) > naive
    ]
    if future_local_times:
        return min(future_local_times, key=lambda value: value.replace(tzinfo=None))
    raise ValueError(f"Could not resolve local time {naive} in {zone.key}.")


def start_due_cycles(now=None):
    """Create the current team's due weekly cycle once, even after a delayed run."""
    now = now or timezone.now()
    if timezone.is_naive(now):
        raise ValueError("now must be timezone-aware")

    created_cycle_ids = []
    schedules = TeamSchedule.objects.select_related("team").order_by("team_id")
    for schedule in schedules:
        zone = ZoneInfo(schedule.timezone)
        local_now = now.astimezone(zone)
        week_start = local_now.date() - timedelta(days=local_now.weekday())
        scheduled_at = _resolve_local_time(week_start, schedule.cycle_start_time, zone)
        if local_now < scheduled_at:
            continue

        if Cycle.objects.filter(team=schedule.team, schedule_week=week_start).exists():
            continue

        try:
            with transaction.atomic():
                if Cycle.objects.filter(
                    team=schedule.team,
                    state__in=(Cycle.State.OPEN, Cycle.State.RETROSPECTIVE),
                ).exists():
                    continue
                cycle = Cycle.objects.create(
                    team=schedule.team,
                    started_at=scheduled_at,
                    schedule_week=week_start,
                )
        except IntegrityError:
            if Cycle.objects.filter(team=schedule.team, schedule_week=week_start).exists():
                continue
            if Cycle.objects.filter(
                team=schedule.team,
                state__in=(Cycle.State.OPEN, Cycle.State.RETROSPECTIVE),
            ).exists():
                continue
            raise
        created_cycle_ids.append(cycle.pk)

    return created_cycle_ids
