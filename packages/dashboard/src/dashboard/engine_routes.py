"""The HTTP routes about the rollout engine. Without --engine they answer 404."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import FileResponse

from dashboard.attempt_store import AttemptStore
from dashboard.engine_job_models import EngineJobReport
from dashboard.engine_models import (
    ATTEMPT_ID_PATTERN,
    AttemptDetail,
    AttemptPerformance,
    AttemptReference,
    EngineConnection,
    JobChoices,
    JobReference,
    JobRequest,
    QueueOverview,
)
from dashboard.file_response import respond_with_run_file
from dashboard.job_planner import JobPlanner
from dashboard.models import StepPage
from dashboard.write_protection import require_own_page

AttemptId = Annotated[str, Path(pattern=ATTEMPT_ID_PATTERN)]
JobId = Annotated[str, Path(pattern=ATTEMPT_ID_PATTERN)]  # both are 32 hex digits


def create_engine_router(
    connected_store: AttemptStore | None, job_planner: JobPlanner
) -> APIRouter:
    router = APIRouter(prefix="/api/engine")

    def require_store() -> AttemptStore:
        if connected_store is None:
            raise HTTPException(404, "Start the dashboard with --engine and a folder")
        return connected_store

    Store = Annotated[AttemptStore, Depends(require_store)]

    @router.get("")
    def get_engine_connection() -> EngineConnection:
        return EngineConnection(is_connected=connected_store is not None)

    @router.get("/queue")
    def get_queue(store: Store) -> QueueOverview:
        return store.read_queue()

    @router.get("/jobs/{job_id}")
    def get_engine_job(store: Store, job_id: JobId) -> EngineJobReport:
        return store.read_job(job_id)

    @router.get("/attempts/{attempt_id}")
    def get_attempt(store: Store, attempt_id: AttemptId) -> AttemptDetail:
        return store.read_attempt(attempt_id)

    @router.get("/attempts/{attempt_id}/performance")
    def get_attempt_performance(
        store: Store, attempt_id: AttemptId
    ) -> AttemptPerformance:
        return store.read_performance(attempt_id)

    @router.get("/attempts/{attempt_id}/steps")
    def list_attempt_steps(
        store: Store,
        attempt_id: AttemptId,
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> StepPage:
        return store.read_steps(attempt_id, offset, limit)

    @router.get(
        "/attempts/{attempt_id}/files/{file_path:path}", response_class=FileResponse
    )
    def get_attempt_file(
        store: Store, attempt_id: AttemptId, file_path: str
    ) -> FileResponse:
        return respond_with_run_file(store.find_file(attempt_id, file_path))

    @router.get("/job-choices", dependencies=[Depends(require_store)])
    def get_job_choices() -> JobChoices:
        return job_planner.list_choices()

    # The rest changes the queue. Ids travel in a JSON body, which other sites cannot send.
    @router.post("/jobs", dependencies=[Depends(require_own_page)])
    def submit_job(store: Store, request: JobRequest) -> JobReference:
        return JobReference(job_id=store.queue.submit(job_planner.plan(request)))

    @router.post("/cancel", dependencies=[Depends(require_own_page)])
    def cancel_attempt(store: Store, attempt: AttemptReference) -> AttemptReference:
        store.queue.cancel(attempt.attempt_id)
        return attempt

    @router.post("/retry", dependencies=[Depends(require_own_page)])
    def retry_attempt(store: Store, attempt: AttemptReference) -> AttemptReference:
        """Returns the new attempt."""
        return AttemptReference(attempt_id=store.queue.retry(attempt.attempt_id))

    return router
