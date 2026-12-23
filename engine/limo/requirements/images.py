"""Pictures pasted into a request: kept in the document's `images/` folder and linked from request.md as
`![alt](images/<name>)`, so spec (and plan and build after it) can open them with read_file."""

import base64
import binascii
import re
from pathlib import Path

from limo.common.errors import Unprocessable
from limo.requirements.models import IMAGE_NAME, RequirementImage

IMAGES = "images"
MAX_BYTES = 10_000_000
SUFFIX_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
_LINK = re.compile(r"images/([A-Za-z0-9][A-Za-z0-9._-]*)")
_NAME = re.compile(IMAGE_NAME)


def image_type(path: Path | str) -> str | None:
    """The media type of an image file by its suffix, or None when it is not one."""
    return SUFFIX_TYPES.get(Path(path).suffix.lower())


def decode_images(images: list[RequirementImage]) -> dict[str, bytes]:
    """Each pasted picture's bytes by name (422 when one is not valid base64 or is too large)."""
    out: dict[str, bytes] = {}
    for image in images:
        try:
            data = base64.b64decode(image.data, validate=True)
        except (binascii.Error, ValueError) as e:
            raise Unprocessable("validation_error", f"image {image.name} is not valid base64") from e
        if not data or len(data) > MAX_BYTES:
            raise Unprocessable("validation_error", f"image {image.name} must be 1 byte to 10 MB")
        out[image.name] = data
    return out


def linked(body: str) -> set[str]:
    """The image names the body links to (`images/<name>`)."""
    return {m for m in _LINK.findall(body) if _NAME.match(m)}


def save_images(folder: Path, body: str, images: dict[str, bytes]) -> None:
    """Write the new pictures the body links to and drop the saved ones it no longer links to."""
    keep = linked(body)
    target = folder / IMAGES
    for name, data in images.items():
        if name in keep:
            target.mkdir(exist_ok=True)
            (target / name).write_bytes(data)
    if target.is_dir():
        for path in target.iterdir():
            if path.is_file() and path.name not in keep:
                path.unlink()
        if not any(target.iterdir()):
            target.rmdir()


def saved_images(folder: Path) -> list[str]:
    target = folder / IMAGES
    if not target.is_dir():
        return []
    return sorted(p.name for p in target.iterdir() if p.is_file() and image_type(p))


def image_file(folder: Path, name: str) -> Path | None:
    """The saved picture `name`, or None (a bad name never leaves the folder)."""
    if not _NAME.match(name):
        return None
    path = folder / IMAGES / name
    return path if path.is_file() else None
