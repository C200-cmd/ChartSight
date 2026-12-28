"""Only opaque session IDs can resolve to files. Upload names are display-only."""
import io
import re
from pathlib import Path
from typing import Literal
from uuid import uuid4

import cv2
import numpy as np
import pymupdf as fitz
from PIL import Image, ImageOps

from .schemas import Crop, PdfRegion, PdfRegionsResponse, UploadImageResponse, UploadPDFResponse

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


def _figure_boxes(page: fitz.Page) -> list[tuple[fitz.Rect, float]]:
    """Combine PDF layout and raster evidence in the rotated preview's coordinates."""
    bounds = page.rect
    w, h = bounds.width, bounds.height
    scale = 1600 / max(w, h)
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False)
    gray = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    ink = (gray < 210).astype(np.uint8)
    boxes = []

    def consider(rect: fitz.Rect, score: float) -> None:
        rect = rect & bounds
        rw, rh = rect.width / w, rect.height / h
        if rw < 0.12 or rh < 0.055 or rw*rh < 0.015 or rw*rh > 0.82:
            return
        boxes.append((rect, score))

    for image in page.get_image_info():
        consider(fitz.Rect(image["bbox"]) * page.rotation_matrix, 0.92)
    for drawing in page.get_drawings():
        consider(drawing["rect"] * page.rotation_matrix, 0.85)

    # Suppress typeset prose before closing breaks in neighboring graphic paths.
    # On scanned pages the minimum contour height rejects individual text lines.
    labels = []
    for block in page.get_text("blocks"):
        if block[6] != 0:
            continue
        rect = (fitz.Rect(block[:4]) * page.rotation_matrix) & bounds
        if rect.is_empty:
            continue
        if len(block[4].strip()) <= 70 and rect.height < 0.06*h:
            labels.append(rect)
        if rect.height < 0.08*h or len(block[4]) > 100:
            x0, y0, x1, y1 = (rect * fitz.Matrix(scale, scale)).irect
            ink[y0:y1, x0:x1] = 0
    closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((5, 9), np.uint8))
    # Inspect nested contours too, in case a page border surrounds the figure.
    contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        x, y, width, height = cv2.boundingRect(contour)
        consider(fitz.Rect(x/scale, y/scale, (x+width)/scale, (y+height)/scale), 0.73)

    def padded(r: fitz.Rect, dx: float, dy: float) -> fitz.Rect:
        return fitz.Rect(r.x0-dx, r.y0-dy, r.x1+dx, r.y1+dy) & bounds

    def merge(items: list[tuple[fitz.Rect, float]], gap: float) -> list[tuple[fitz.Rect, float]]:
        merged = []
        for rect, score in items:
            # Recheck after each union because it can enclose a previous component.
            i = 0
            while i < len(merged):
                other, confidence = merged[i]
                if padded(rect, gap*w, gap*h).intersects(other):
                    rect = rect | other
                    score = max(score, confidence)
                    merged.pop(i)
                    i = 0
                else:
                    i += 1
            merged.append((rect, score))
        return merged

    candidates = []
    for frame, score in merge(boxes, 0.012):
        nearby = padded(frame, 0.055*w, 0.04*h)
        for label in labels:
            if nearby.intersects(label) and label.width <= frame.width*1.2:
                frame = frame | label
        candidates.append((padded(frame, 0.024*w, 0.022*h), score))
    ranked = sorted(merge(candidates, 0), key=lambda item: (-item[1], -item[0].get_area()))
    return sorted(ranked[:6], key=lambda item: (item[0].y0, item[0].x0))


def detect_pdf_regions(pdf_id: str, page_num: int) -> PdfRegionsResponse:
    path = _path(pdf_id, "pdf")
    try:
        with fitz.open(path) as doc:
            if not 1 <= page_num <= doc.page_count:
                raise ValueError("Invalid page number")
            page = doc[page_num-1]
            w, h = page.rect.width, page.rect.height
            regions = []
            for i, (rect, score) in enumerate(_figure_boxes(page), 1):
                crop = Crop(x=rect.x0/w, y=rect.y0/h, width=rect.width/w, height=rect.height/h)
                regions.append(PdfRegion(id=f"fig-{i}", label=f"Figure {i}", crop=crop,
                                         confidence=score))
            return PdfRegionsResponse(pdf_id=pdf_id, page_num=page_num, regions=regions)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Could not analyze this PDF page") from exc
