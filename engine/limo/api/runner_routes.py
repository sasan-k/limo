from fastapi import APIRouter

from limo.agents.models import Run
from limo.hosts.issues import IssueSync
from limo.runner.models import PollResult, ReviewIn, StepResult
from limo.runner.replan import PlanWait
from limo.runner.service import RunnerService


def _replan_routes(router: APIRouter, service: RunnerService) -> None:
    @router.post("/api/projects/{name}/tickets/{ticket}/plan", response_model=StepResult)
    def replan(name: str, ticket: str) -> StepResult:
        """Re-plan now: a todo ticket that has a plan is planned again, outside the active limit."""
        return service.replan(name, ticket)

    @router.get("/api/projects/{name}/tickets/{ticket}/plan", response_model=PlanWait)
    def plan_wait(name: str, ticket: str) -> PlanWait:
        """What a ticket sent back to Plan waits for."""
        return service.plan_wait(name, ticket)


def runner_router(service: RunnerService) -> APIRouter:
    router = APIRouter()

    @router.post("/api/projects/{name}/step", response_model=StepResult)
    def step(name: str) -> StepResult:
        return service.step(name)

    @router.post("/api/projects/{name}/plan", status_code=202, response_model=Run)
    def plan(name: str) -> Run:
        """Plan on the Board: one plan run for every ticket in the planning column without a plan."""
        return service.plan_batch(name)

    @router.post("/api/projects/{name}/tickets/{ticket}/review", response_model=StepResult)
    def add_review(name: str, ticket: str, body: ReviewIn) -> StepResult:
        """Feedback for a ticket in review, typed in Limo: Build fixes it on the same MR; while a run of the
        ticket is under way it is held (reason queued) and sent once that run ends."""
        return service.add_review(name, ticket, body.text)

    @router.get("/api/projects/{name}/tickets/{ticket}/review", response_model=list[str])
    def queued_reviews(name: str, ticket: str) -> list[str]:
        """Feedback typed while a run of the ticket was under way, held until that run ends."""
        return service.queued_reviews(name, ticket)

    @router.post("/api/projects/{name}/tickets/{ticket}/build", response_model=StepResult)
    def start_build(name: str, ticket: str) -> StepResult:
        """Start build: a planned ticket whose dependencies are done builds now, outside the active limit."""
        return service.start_build(name, ticket)

    @router.post("/api/projects/{name}/tickets/{ticket}/resolver", response_model=StepResult)
    def ask_resolver(name: str, ticket: str, body: ReviewIn) -> StepResult:
        """Ask the resolver about a ticket, any time: it acts on the request or asks back in the Inbox."""
        return service.ask_resolver(name, ticket, body.text)

    @router.post("/api/projects/{name}/poll", response_model=PollResult)
    def poll(name: str) -> PollResult:
        return service.poll(name)

    @router.post("/api/projects/{name}/issues/sync", response_model=IssueSync)
    def sync_issues(name: str) -> IssueSync:
        """Sync issues: create or rewrite every ticket's issue now; starts no run."""
        return service.sync_issues(name)

    _replan_routes(router, service)
    return router
