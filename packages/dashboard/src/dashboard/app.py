"""The HTTP routes about Harbor's jobs, which only read, and the page itself."""

from collections.abc import AsyncIterable
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles

from dashboard.attempt_store import AttemptStore
from dashboard.engine_queue import EngineError, EngineRefusal
from dashboard.engine_routes import create_engine_router
from dashboard.errors import InvalidJobError, NotFoundError
from dashboard.file_response import respond_with_run_file
from dashboard.job_event_stream import JobEventStream
from dashboard.job_planner import JobPlanner
from dashboard.job_store import JobStore
from dashboard.models import (
    Diagnosis,
    EnvironmentSummary,
    JobDetail,
    JobEvent,
    JobSummary,
    LiveRollout,
    Performance,
    StepPage,
    TaskDetail,
    TrialDetail,
)
from dashboard.response_security import protect_responses

REPOSITORY = Path(__file__).resolve().parents[4]


def create_app(
    store: JobStore,
    web_folder: Path | None = None,
    attempt_store: AttemptStore | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Runs dashboard",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        generate_unique_id_function=_operation_id,
    )
    protect_responses(app)
    event_stream = JobEventStream(store)

    @app.exception_handler(NotFoundError)
    async def respond_not_found(_: Request, error: NotFoundError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=404)

    @app.exception_handler(EngineError)
    async def respond_engine_error(_: Request, error: EngineError) -> JSONResponse:
        status_code = 409 if isinstance(error, EngineRefusal) else 502
        return JSONResponse({"detail": str(error)}, status_code=status_code)

    @app.exception_handler(InvalidJobError)
    async def respond_invalid_job(_: Request, error: InvalidJobError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=422)

    app.include_router(create_engine_router(attempt_store, JobPlanner(REPOSITORY)))

    @app.get("/api/environments")
    def list_environments() -> list[EnvironmentSummary]:
        return store.list_environments()

    @app.get("/api/environments/{environment}/tasks/{task_name}")
    def get_task(environment: str, task_name: str) -> TaskDetail:
        return store.read_task(environment, task_name)

    @app.get("/api/running")
    def list_running() -> list[LiveRollout]:
        return store.list_running()

    @app.get("/api/jobs")
    def list_jobs() -> list[JobSummary]:
        return store.list_jobs()

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> JobDetail:
        return store.read_job(job_id)

    @app.get("/api/jobs/{job_id}/trials/{trial_name}")
    def get_trial(job_id: str, trial_name: str) -> TrialDetail:
        return store.read_trial(job_id, trial_name)

    @app.get("/api/jobs/{job_id}/trials/{trial_name}/diagnosis")
    def get_diagnosis(job_id: str, trial_name: str) -> Diagnosis:
        return store.read_diagnosis(job_id, trial_name)

    @app.get("/api/jobs/{job_id}/trials/{trial_name}/performance")
    def get_performance(job_id: str, trial_name: str) -> Performance:
        return store.read_performance(job_id, trial_name)

    @app.get("/api/jobs/{job_id}/trials/{trial_name}/steps")
    def list_steps(
        job_id: str,
        trial_name: str,
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> StepPage:
        return store.read_steps(job_id, trial_name, offset, limit)

    @app.get(
        "/api/jobs/{job_id}/trials/{trial_name}/files/{folder}/{file_path:path}",
        response_class=FileResponse,
    )
    def get_trial_file(
        job_id: str,
        trial_name: str,
        folder: Literal["trial", "attempt"],
        file_path: str,
    ) -> FileResponse:
        return respond_with_run_file(
            store.find_trial_file(job_id, trial_name, folder, file_path)
        )

    # The refresh runs before the response starts, so an unknown job is still a 404.
    @app.get(
        "/api/jobs/{job_id}/events",
        response_class=EventSourceResponse,
        dependencies=[Depends(event_stream.refresh)],
    )
    async def stream_job_events(
        job_id: str, last_event_id: Annotated[str | None, Header()] = None
    ) -> AsyncIterable[JobEvent]:
        async for event_id, event in event_stream.follow(job_id, last_event_id):
            yield ServerSentEvent(data=event, id=event_id)  # type: ignore[misc]

    @app.api_route("/api/{unknown_path:path}", include_in_schema=False)
    def reject_unknown_endpoint(unknown_path: str) -> None:
        raise HTTPException(404, "No such endpoint")

    if web_folder is not None:
        app.mount("/", StaticFiles(directory=web_folder, html=True))
    return app


def _operation_id(route: APIRoute) -> str:
    """The function's name, so generated client names change only when it does."""
    return route.name
