"""Wire models for the frozen ChartSight v2 contract."""
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, model_validator

CROP_EPSILON = 1e-5


def _json_number(value: object) -> int | float:
    # Let Pydantic coerce exact floats to integers without treating true as 1.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a JSON number")
    return value


_numeric = BeforeValidator(_json_number)
Integer = Annotated[int, _numeric]
Number = Annotated[float, _numeric]
PositiveInt = Annotated[int, Field(gt=0), _numeric]
Probability = Annotated[float, Field(ge=0, le=1), _numeric]
RGBChannel = Annotated[int, Field(ge=0, le=255), _numeric]

ChartType = Literal["line", "bar", "scatter"]
Scale = Literal["linear", "log10"]
Color = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]


class Model(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")


class PixelPoint(Model):
    px: Number
    py: Number


class CalibrationAnchor(PixelPoint):
    value: Number


class PlotBox(Model):
    x: Integer = Field(ge=0)
    y: Integer = Field(ge=0)
    width: PositiveInt
    height: PositiveInt

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height


class CalibrationConfig(Model):
    x_scale: Scale = "linear"
    y_scale: Scale = "linear"
    x_is_categorical: StrictBool = False
    x1: CalibrationAnchor
    x2: CalibrationAnchor
    y1: CalibrationAnchor
    y2: CalibrationAnchor


class CalibrationMetrics(Model):
    pixels_per_unit_x: Number | None
    pixels_per_unit_y: Number
    axis_angle_deg: Number
    estimated_error_x: Number | None
    estimated_error_y: Number
    rms_residual_px_x: Number | None = None
    rms_residual_px_y: Number | None = None
    r2_x: Number | None = None
    r2_y: Number | None = None
    matched_ticks_x: Integer = 0
    matched_ticks_y: Integer = 0


class SeriesSpec(Model):
    id: str
    name: str
    color_hex: Color
    tolerance: Number = Field(default=35, gt=0)


class ExtractedPoint(PixelPoint):
    id: str
    x: Number
    y: Number
    label: str | None = None
    confidence: Probability = 1.0
    manually_adjusted: StrictBool = False
    y_err_low: Number | None = None
    y_err_high: Number | None = None
    py_err_low: Number | None = None
    py_err_high: Number | None = None


class ExtractedSeries(Model):
    id: str
    name: str
    color_hex: Color
    points: list[ExtractedPoint]


class ChartMetadata(Model):
    title: str
    x_label: str
    y_label: str
    chart_type: ChartType
    units_x: str = ""
    units_y: str = ""


class RecalibrateRequest(Model):
    calibration: CalibrationConfig
    series: list[ExtractedSeries]


class ChartProjectState(RecalibrateRequest):
    image_id: str
    metadata: ChartMetadata
    metrics: CalibrationMetrics | None = None
    language: Literal["zh", "en"] = "zh"


class HealthResponse(Model):
    status: Literal["ok"] = "ok"
    version: Literal["2.0.0"] = "2.0.0"
    ocr_available: StrictBool
    pdf_available: StrictBool


class Demo(Model):
    id: str
    name: str
    chart_type: ChartType
    description: str


class DemosResponse(Model):
    demos: list[Demo]


class UploadImageResponse(Model):
    image_id: str
    filename: str
    width: PositiveInt
    height: PositiveInt
    image_url: str
    source_type: Literal["image", "pdf", "demo"]


class UploadPDFResponse(Model):
    pdf_id: str
    filename: str
    page_count: PositiveInt


class Crop(Model):
    x: Probability
    y: Probability
    width: Number = Field(gt=0, le=1 + CROP_EPSILON)
    height: Number = Field(gt=0, le=1 + CROP_EPSILON)

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        right, bottom = self.x + self.width, self.y + self.height
        if self.x == 1 or self.y == 1 or right > 1 + CROP_EPSILON or bottom > 1 + CROP_EPSILON:
            raise ValueError("Crop must be inside the page")
        if right > 1:
            self.width = 1 - self.x
        if bottom > 1:
            self.height = 1 - self.y
        return self


class PdfRegion(Model):
    id: str
    label: str
    crop: Crop
    confidence: Probability


class PdfRegionsResponse(Model):
    pdf_id: str
    page_num: PositiveInt
    regions: list[PdfRegion]


class PDFCropRequest(Model):
    page_num: PositiveInt
    dpi: PositiveInt = 220
    crop: Crop | None = None


class AnalyzeRequest(Model):
    image_id: str
    chart_type_hint: ChartType | None = None


class AnalyzeResponse(Model):
    image_id: str
    plot_box: PlotBox
    detected_chart_type: ChartType
    metadata: ChartMetadata
    calibration: CalibrationConfig
    metrics: CalibrationMetrics
    detected_series: list[SeriesSpec]
    category_labels: list[str]
    confidence: Probability
    warnings: list[str]


class ExtractionOptions(Model):
    num_samples: Integer = Field(default=25, ge=2, le=10000)
    min_blob_area: PositiveInt = 12
    extract_error_bars: StrictBool = True
    bridge_dashed_gaps: StrictBool = True


class ExtractRequest(Model):
    image_id: str
    chart_type: ChartType
    plot_box: PlotBox
    calibration: CalibrationConfig
    series_specs: list[SeriesSpec]
    category_labels: list[str] = Field(default_factory=list)
    options: ExtractionOptions = Field(default_factory=ExtractionOptions)


class RecalibrateResponse(Model):
    metrics: CalibrationMetrics
    series: list[ExtractedSeries]


class ExtractResponse(RecalibrateResponse):
    image_id: str
    warnings: list[str]


class SampleColorRequest(PixelPoint):
    image_id: str
    radius: Integer = Field(default=2, ge=0)


class SampleColorResponse(Model):
    color_hex: Color
    rgb: list[RGBChannel] = Field(min_length=3, max_length=3)


class SeriesStatistics(Model):
    series_id: str
    series_name: str
    count: Integer = Field(ge=0)
    min_y: Number | None
    max_y: Number | None
    mean_y: Number | None
    median_y: Number | None
    std_y: Number | None = None
    slope: Number | None = None
    pearson_r: Number | None = None
    peak_x: Number | None = None
    peak_y: Number | None = None
    trough_x: Number | None = None
    trough_y: Number | None = None
    has_error_bars: StrictBool = False
    trend: Literal["increasing", "decreasing", "stable", "fluctuating"]


class Accessibility(Model):
    short_alt: str = Field(max_length=150)
    long_description_md: str
    aria_html: str
    speech_script: str
    statistics: list[SeriesStatistics]


class ExportResponse(Model):
    csv: str
    csv_wide: str
    matplotlib_code: str
    r_code: str
    latex_pgfplots_code: str
    provenance_json: str
    accessibility: Accessibility
