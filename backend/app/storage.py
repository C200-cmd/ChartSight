"""Only opaque session IDs can resolve to files. Upload names are display-only."""
import io
import re
from pathlib import Path
from typing import Literal
from uuid import uuid4

import pymupdf as fitz
from PIL import Image, ImageOps

from .schemas import Crop, UploadImageResponse, UploadPDFResponse

ROOT = Path(__file__).resolve().parents[1] / "data" / "tmp"
MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 24_000_000


def _path(identifier: str, extension: Literal["png", "pdf"]) -> Path:
    if not re.fullmatch(r"^[0-9a-f]{32}$", identifier):
        raise ValueError("Invalid session ID")
    path = ROOT / f"{identifier}.{extension}"
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError("Session file not found")
    return path


def image_path(image_id: str) -> Path:
    return _path(image_id, "png")


def _save(data: bytes, extension: Literal["png", "pdf"]) -> str:
    ROOT.mkdir(parents=True, exist_ok=True)
    identifier = uuid4().hex
    path = ROOT / f"{identifier}.{extension}"
    with path.open("xb") as output:
        output.write(data)
    return identifier


def _validate_size(data: bytes) -> None:
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Upload must be non-empty and at most 20 MB")


def _validate_dimensions(width: int, height: int) -> None:
    if min(width, height) <= 0 or width * height > MAX_PIXELS:
        raise ValueError("Empty or oversized image (maximum 24 megapixels)")


def _image_response(png: bytes, filename: str, width: int, height: int,
                    source: Literal["image", "demo", "pdf"]) -> UploadImageResponse:
    identifier = _save(png, "png")
    return UploadImageResponse(image_id=identifier, filename=filename, width=width, height=height,
                               image_url=f"/api/v1/images/{identifier}", source_type=source)


def store_image(data: bytes, filename: str,
                source: Literal["image", "demo"] = "image") -> UploadImageResponse:
    _validate_size(data)
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP")) as image:
            _validate_dimensions(*image.size)
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            rgba = ImageOps.exif_transpose(image).convert("RGBA")
            rgb = Image.new("RGB", rgba.size, "white")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            buffer = io.BytesIO()
            rgb.save(buffer, "PNG")
    except Exception as exc:
        raise ValueError("Invalid, corrupt or oversized image. Use PNG, JPEG or WebP.") from exc
    return _image_response(buffer.getvalue(), filename, *rgb.size, source)


def store_pdf(data: bytes, filename: str) -> UploadPDFResponse:
    _validate_size(data)
    try:
        with fitz.open(stream=data, filetype="pdf") as doc:
            if not doc.is_pdf or doc.needs_pass or doc.page_count < 1:
                raise ValueError
            count = doc.page_count
            doc.load_page(0)
    except Exception as exc:
        raise ValueError("Invalid, damaged or password-protected PDF") from exc
    return UploadPDFResponse(pdf_id=_save(data, "pdf"), filename=filename, page_count=count)


def render_pdf(pdf_id: str, page_num: int, dpi: int,
               crop: Crop | None = None) -> tuple[bytes, int, int]:
    path = _path(pdf_id, "pdf")
    try:
        with fitz.open(path) as doc:
            if not 1 <= page_num <= doc.page_count or not 1 <= dpi <= 65535:
                raise ValueError("Invalid page number or resolution")
            page = doc[page_num - 1]
            w, h = page.rect.width, page.rect.height
            rect = page.rect if crop is None else fitz.Rect(
                w * crop.x, h * crop.y, w * (crop.x + crop.width), h * (crop.y + crop.height))
            bounds = (rect * fitz.Matrix(dpi / 72, dpi / 72)).irect
            _validate_dimensions(bounds.width, bounds.height)
            pix = page.get_pixmap(dpi=dpi, clip=rect, alpha=False)
            return pix.tobytes("png"), pix.width, pix.height
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Could not render this PDF page") from exc


def crop_pdf(pdf_id: str, page_num: int, dpi: int, crop: Crop | None) -> UploadImageResponse:
    png, width, height = render_pdf(pdf_id, page_num, dpi, crop)
    return _image_response(png, f"page-{page_num}.png", width, height, "pdf")
