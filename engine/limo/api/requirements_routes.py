from typing import Annotated

from fastapi import APIRouter, Path, Query, Response
from fastapi.responses import FileResponse

from limo.agents.models import Run
from limo.requirements.images import image_type
from limo.requirements.models import (
    ArchiveIn,
    ArchiveResult,
    GuideTick,
    ImportIssueIn,
    Requirement,
    RequirementDetail,
    RequirementIn,
    TicketFeedback,
)
from limo.requirements.service import RequirementService

RQ = r"^RQ-\d+$"


def requirements_router(service: RequirementService) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{name}/requirements")

    @router.post("", status_code=201, response_model=Requirement)
    def create_requirement(name: str, body: RequirementIn) -> Requirement:
        return service.create(name, body)

    _import_routes(router, service)

    @router.get("", response_model=list[Requirement])
    def list_requirements(name: str, archived: Annotated[bool, Query()] = False) -> list[Requirement]:
        return service.summaries(name, archived)

    @router.get("/{rq}", response_model=RequirementDetail)
    def get_requirement(name: str, rq: Annotated[str, Path(pattern=RQ)]) -> RequirementDetail:
        return service.get(name, rq)

    @router.put("/{rq}", response_model=Requirement)
    def update_requirement(
        name: str, rq: Annotated[str, Path(pattern=RQ)], body: RequirementIn
    ) -> Requirement:
        return service.update(name, rq, body)

    @router.delete("/{rq}", status_code=204)
    def delete_requirement(name: str, rq: Annotated[str, Path(pattern=RQ)]) -> Response:
        service.delete(name, rq)
        return Response(status_code=204)

    @router.post("/{rq}/spec", status_code=202, response_model=Run)
    def create_tickets(name: str, rq: Annotated[str, Path(pattern=RQ)]) -> Run:
        return service.create_tickets(name, rq)

    @router.post("/{rq}/revise", status_code=202, response_model=Run)
    def revise_tickets(name: str, rq: Annotated[str, Path(pattern=RQ)], body: TicketFeedback) -> Run:
        return service.revise(name, rq, body.text)

    @router.post("/{rq}/push", response_model=Requirement)
    def push_requirement(name: str, rq: Annotated[str, Path(pattern=RQ)]) -> Requirement:
        return service.push(name, rq)

    @router.post("/{rq}/mr", response_model=Requirement)
    def open_requirement_mr(name: str, rq: Annotated[str, Path(pattern=RQ)]) -> Requirement:
        return service.open_mr(name, rq)

    _image_routes(router, service)
    _guide_routes(router, service)
    _cancel_routes(router, service)
    _archive_routes(router, service)
    return router


def _image_routes(router: APIRouter, service: RequirementService) -> None:
    """The pictures pasted into a request (images/<name>), for the Plan page."""

    @router.get("/{rq}/images/{image}", response_class=FileResponse)
    def get_requirement_image(name: str, rq: Annotated[str, Path(pattern=RQ)], image: str) -> FileResponse:
        return FileResponse(service.image(name, rq, image), media_type=image_type(image))


def _archive_routes(router: APIRouter, service: RequirementService) -> None:
    """Archive: the requirement and its tickets leave every view and the runner, nothing is deleted (409
    requirement_not_archivable with the reason); Restore brings them back."""

    @router.post("/{rq}/archive", response_model=ArchiveResult)
    def archive_requirement(
        name: str, rq: Annotated[str, Path(pattern=RQ)], body: ArchiveIn
    ) -> ArchiveResult:
        return service.archive(name, rq, body.close_on_host)

    @router.post("/{rq}/restore", response_model=ArchiveResult)
    def restore_requirement(name: str, rq: Annotated[str, Path(pattern=RQ)]) -> ArchiveResult:
        return service.restore(name, rq)


def _cancel_routes(router: APIRouter, service: RequirementService) -> None:
    """Cancel: a requirement nothing of which is built goes with all its tickets (409
    requirement_not_cancellable with the reason)."""

    @router.post("/{rq}/cancel", status_code=204)
    def cancel_requirement(name: str, rq: Annotated[str, Path(pattern=RQ)]) -> Response:
        service.cancel(name, rq)
        return Response(status_code=204)


def _import_routes(router: APIRouter, service: RequirementService) -> None:
    """Import issue: an issue on the project's repo becomes a new requirement; its later edits come in."""

    @router.post("/import", status_code=201, response_model=Requirement)
    def import_issue(name: str, body: ImportIssueIn) -> Requirement:
        return service.import_issue(name, body.issue)

    @router.post("/{rq}/source", response_model=Requirement)
    def bring_in_issue(name: str, rq: Annotated[str, Path(pattern=RQ)]) -> Requirement:
        return service.bring_in(name, rq)


def _guide_routes(router: APIRouter, service: RequirementService) -> None:
    """A done requirement's production check guide: write it (again) and tick its items."""

    @router.post("/{rq}/guide", status_code=202, response_model=Run)
    def write_guide(name: str, rq: Annotated[str, Path(pattern=RQ)]) -> Run:
        return service.start_guide(name, rq)

    @router.put("/{rq}/guide/items/{item}", status_code=204)
    def tick_guide_item(
        name: str, rq: Annotated[str, Path(pattern=RQ)], item: Annotated[int, Path(ge=0)], body: GuideTick
    ) -> Response:
        service.tick(name, rq, item, body.checked)
        return Response(status_code=204)
