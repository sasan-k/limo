"""Pictures pasted into a request: saved in the document's images/ folder, served to the page, pruned when the
request no longer links them, and shown to agents by read_file (API and MCP backends)."""

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, start_and_wait, write_workspace_file
from tests.fakes.llm import FakeLlm, tool_use

REQS = "/api/projects/shop/requirements"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
PNG64 = base64.b64encode(PNG).decode()


def _images(settings: Settings, rq: str = "RQ-2") -> Path:
    return settings.workspaces_dir / "shop" / "work/requirements" / rq / "images"


def test_pasted_image_is_saved_listed_and_served(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """A linked picture lands in images/, is listed on the document (not as a spec file) and served as png;
    a picture the body does not link is not kept."""
    add_cart_project(client, tmp_path)
    body = "Fix the cart.\n![a](images/shot-1.png)\n"
    images = [{"name": "shot-1.png", "data": PNG64}, {"name": "stray.png", "data": PNG64}]
    assert client.post(REQS, json={"body": body, "images": images}).status_code == 201
    assert (_images(settings) / "shot-1.png").read_bytes() == PNG
    assert not (_images(settings) / "stray.png").exists()
    detail = client.get(f"{REQS}/RQ-2").json()
    assert detail["images"] == ["shot-1.png"]
    assert detail["files"] == []
    served = client.get(f"{REQS}/RQ-2/images/shot-1.png")
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/png"
    assert served.content == PNG
    assert client.get(f"{REQS}/RQ-2/images/none.png").status_code == 404
    assert client.get(f"{REQS}/RQ-2/images/..%2Frequest.md").status_code == 404


def test_edit_keeps_linked_images_adds_new_and_drops_unlinked(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    first = {
        "body": "x ![a](images/a.png) ![b](images/b.png)",
        "images": [{"name": "a.png", "data": PNG64}, {"name": "b.png", "data": PNG64}],
    }
    client.post(REQS, json=first)
    edited = {"body": "x ![a](images/a.png) ![c](images/c.png)", "images": [{"name": "c.png", "data": PNG64}]}
    assert client.put(f"{REQS}/RQ-2", json=edited).status_code == 200
    assert sorted(p.name for p in _images(settings).iterdir()) == ["a.png", "c.png"]
    assert client.put(f"{REQS}/RQ-2", json={"body": "no pictures"}).status_code == 200
    assert not _images(settings).exists()


def test_bad_images_are_refused(client: TestClient, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    bad_name = {"body": "x", "images": [{"name": "../x.png", "data": PNG64}]}
    assert client.post(REQS, json=bad_name).status_code == 422
    bad_type = {"body": "x", "images": [{"name": "x.svg", "data": PNG64}]}
    assert client.post(REQS, json=bad_type).status_code == 422
    bad_data = {"body": "![x](images/x.png)", "images": [{"name": "x.png", "data": "not base64!"}]}
    r = client.post(REQS, json=bad_data)
    assert r.status_code == 422
    assert "base64" in r.json()["error"]["message"]


def test_read_file_shows_an_image_to_the_agent(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """read_file on a picture returns it as an image block next to a short text line."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/requirements/RQ-1/images/shot.png", "")
    (settings.workspaces_dir / "shop/work/requirements/RQ-1/images/shot.png").write_bytes(PNG)
    llm.script = [tool_use("read_file", {"path": "work/requirements/RQ-1/images/shot.png"})]
    start_and_wait(client, "build")
    result = llm.requests[1].messages[-1]["content"][0]
    assert result["is_error"] is False
    text, image = result["content"]
    assert text == {"type": "text", "text": "[image work/requirements/RQ-1/images/shot.png]"}
    assert image == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG64}}
