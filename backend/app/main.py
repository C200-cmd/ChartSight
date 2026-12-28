"""ChartSight v2 contract on the backward-compatible /api/v1 routes."""
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, FastAPI, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from . import analyzer, demos, exporters, extractors, storage
from .calibration import compute_calibration_metrics, recalibrate_series
from .schemas import (AnalyzeRequest, AnalyzeResponse, ChartProjectState, DemosResponse,
                      ExportResponse, ExtractRequest, ExtractResponse, HealthResponse,
                      PDFCropRequest, PdfRegionsResponse, RecalibrateRequest, RecalibrateResponse,
                      SampleColorRequest, SampleColorResponse, UploadImageResponse,
                      UploadPDFResponse)

app = FastAPI(title="ChartSight", version="2.0.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["GET", "POST"], allow_headers=["*"],
)
api = APIRouter(prefix="/api/v1")
_pdf_lock = Lock()


@app.exception_handler(ValueError)
async def invalid_input(request: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(FileNotFoundError)
async def missing_file(request: Request, exc: FileNotFoundError) -> JSONResponse:
    return JSONResponse({"detail": "Session file not found"}, status_code=404)


@api.get("/health")
def health() -> HealthResponse:
    return HealthResponse(ocr_available=analyzer.ocr_available(), pdf_available=True)


@api.get("/demos")
def demo_list() -> DemosResponse:
    return DemosResponse(demos=demos.list_demos())


@api.post("/demos/{demo_id}/load")
def load_demo(demo_id: str) -> UploadImageResponse:
    return storage.store_image(demos.generate_demo_png_bytes(demo_id), f"{demo_id}.png", "demo")


@api.post("/upload")
def upload(file: UploadFile) -> UploadImageResponse:
    return storage.store_image(file.file.read(storage.MAX_BYTES + 1), file.filename or "image.png")


@api.get("/images/{image_id}", response_class=FileResponse)
def image(image_id: str) -> FileResponse:
    return FileResponse(storage.image_path(image_id), media_type="image/png")


@api.post("/pdf/upload")
def upload_pdf(file: UploadFile) -> UploadPDFResponse:
    data = file.file.read(storage.MAX_BYTES + 1)
    with _pdf_lock:
        return storage.store_pdf(data, file.filename or "paper.pdf")


@api.get("/pdf/{pdf_id}/page/{page_num}", responses={200: {"content": {"image/png": {}}}})
def pdf_page(pdf_id: str, page_num: int, dpi: Annotated[int, Query(gt=0)] = 150) -> Response:
    with _pdf_lock:
        png, _, _ = storage.render_pdf(pdf_id, page_num, dpi)
    return Response(content=png, media_type="image/png")


@api.get("/pdf/{pdf_id}/page/{page_num}/regions")
def pdf_regions(pdf_id: str, page_num: int) -> PdfRegionsResponse:
    with _pdf_lock:
        return storage.detect_pdf_regions(pdf_id, page_num)


@api.post("/pdf/{pdf_id}/crop")
def pdf_crop(pdf_id: str, req: PDFCropRequest) -> UploadImageResponse:
    with _pdf_lock:
        return storage.crop_pdf(pdf_id, req.page_num, req.dpi, req.crop)


@api.post("/analyze")
def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    return analyzer.analyze(storage.image_path(req.image_id), req.image_id, req.chart_type_hint)


@api.post("/extract")
def extract(req: ExtractRequest) -> ExtractResponse:
    return extractors.extract(storage.image_path(req.image_id), req)


@api.post("/sample-color")
def sample_color(req: SampleColorRequest) -> SampleColorResponse:
    return extractors.sample_pixel_color(storage.image_path(req.image_id), req.px, req.py, req.radius)


@api.post("/recalibrate")
def recalibrate(req: RecalibrateRequest) -> RecalibrateResponse:
    return RecalibrateResponse(metrics=compute_calibration_metrics(req.calibration),
                               series=recalibrate_series(req.calibration, req.series))


@api.post("/export")
def export(state: ChartProjectState) -> ExportResponse:
    csv = exporters.export_csv(state)
    return ExportResponse(csv=csv, csv_wide=exporters.export_csv_wide(state),
                          matplotlib_code=exporters.export_matplotlib(state),
                          r_code=exporters.export_r_ggplot2(state),
                          latex_pgfplots_code=exporters.export_latex_pgfplots(state),
                          provenance_json=exporters.export_provenance_json(state, csv),
                          accessibility=exporters.export_accessibility(state))


app.include_router(api)
