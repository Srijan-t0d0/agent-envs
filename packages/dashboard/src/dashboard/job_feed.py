"""Numbers one job's status changes, so a client can carry on where it left off."""

from collections import deque
from secrets import token_hex

from dashboard.models import JobDetail, JobEvent, JobState, TrialStatus


class JobFeed:
    """Compares each reading of a job with the one before it.

    Event ids are "<feed id>-<number>". The feed id changes when the server
    restarts, so an event id from an earlier run is recognised as unusable. A
    client whose id is unusable gets a snapshot and should read the job again.
    """

    def __init__(self, max_kept_events: int = 1000) -> None:
        self.feed_id = token_hex(4)
        self.last_number = 0
        self.kept_events: deque[tuple[int, JobEvent]] = deque(maxlen=max_kept_events)
        self.job_state: JobState | None = None
        self.trial_statuses: dict[str, TrialStatus] = {}

    def record_changes(self, job: JobDetail) -> None:
        new_statuses = {trial.name: trial.status for trial in job.trials}
        if self.job_state is not None:
            # Harbor deletes a trial's folder before it retries it.
            for trial_name in sorted(self.trial_statuses | new_statuses):
                new_status = new_statuses.get(trial_name)
                if self.trial_statuses.get(trial_name) != new_status:
                    self._append(
                        JobEvent(
                            kind="trial",
                            job_state=job.state,
                            trial_name=trial_name,
                            trial_status=new_status,
                        )
                    )
            if self.job_state != job.state:
                self._append(JobEvent(kind="job", job_state=job.state))
        self.job_state, self.trial_statuses = job.state, new_statuses

    def events_after(self, last_event_id: str | None) -> list[tuple[str, JobEvent]]:
        """The events, with their ids, that a client which saw last_event_id needs."""
        assert self.job_state is not None, "call record_changes() first"
        last_seen_number = self._resumable_number(last_event_id)
        if last_seen_number is None:
            snapshot = JobEvent(kind="snapshot", job_state=self.job_state)
            return [(self._event_id(self.last_number), snapshot)]
        return [
            (self._event_id(number), event)
            for number, event in self.kept_events
            if number > last_seen_number
        ]

    def _append(self, event: JobEvent) -> None:
        self.last_number += 1
        self.kept_events.append((self.last_number, event))

    def _event_id(self, number: int) -> str:
        return f"{self.feed_id}-{number}"

    def _resumable_number(self, event_id: str | None) -> int | None:
        """The event's number, or None when events after it are no longer known."""
        feed_id, _, number_text = (event_id or "").partition("-")
        if feed_id != self.feed_id or not (
            number_text.isascii() and number_text.isdigit()
        ):
            return None
        number = int(number_text)
        oldest_kept = self.kept_events[0][0] if self.kept_events else 1
        return number if oldest_kept - 1 <= number <= self.last_number else None
