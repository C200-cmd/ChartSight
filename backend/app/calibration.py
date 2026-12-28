"""Projection and inverse projection in the native (possibly log) axis scale."""
from dataclasses import dataclass
from math import atan2, degrees, expm1, isfinite, log, log10, sqrt

from .schemas import (CalibrationAnchor, CalibrationConfig, CalibrationMetrics,
                      ExtractedPoint, ExtractedSeries, Scale)


def _scaled(value: float, scale: Scale) -> float:
    if scale == "linear":
        return value
    if value <= 0:
        raise ValueError("log10 requires positive anchor and data values")
    return log10(value)


@dataclass(frozen=True)
class _Axis:
    start: CalibrationAnchor
    end: CalibrationAnchor
    scale: Scale
    categorical: bool = False

    def __post_init__(self) -> None:
        if self.length2 <= 1e-6 or not isfinite(self.length2):
            raise ValueError("Axis anchors must be more than 0.001 pixels apart")
        if not self.categorical and (not self.span or not isfinite(self.span)):
            raise ValueError("Axis values must have a finite nonzero span")

    @property
    def dx(self) -> float:
        return self.end.px - self.start.px

    @property
    def dy(self) -> float:
        return self.end.py - self.start.py

    @property
    def length2(self) -> float:
        return self.dx * self.dx + self.dy * self.dy

    @property
    def span(self) -> float:
        return _scaled(self.end.value, self.scale) - _scaled(self.start.value, self.scale)

    def project(self, px: float, py: float) -> float:
        t = ((px - self.start.px) * self.dx + (py - self.start.py) * self.dy) / self.length2
        value = _scaled(self.start.value, self.scale) + t * self.span
        try:
            if self.scale == "log10":
                value = 10.0 ** value
        except OverflowError as exc:
            raise ValueError("Projected value exceeds numeric range") from exc
        if not isfinite(value) or (self.scale == "log10" and value == 0):
            raise ValueError("Projected value outside numeric range")
        return value

    def dot_target(self, value: float) -> float:
        if self.span == 0:
            raise ValueError("Equal categorical values have no unique inverse pixel position")
        t = (_scaled(value, self.scale) - _scaled(self.start.value, self.scale)) / self.span
        return self.start.px * self.dx + self.start.py * self.dy + t * self.length2

    @property
    def density(self) -> float:
        return sqrt(self.length2) / abs(self.span)

    @property
    def error(self) -> float:
        half_pixel = 0.5 / self.density
        # For log axes the fractional upper error is constant across decades.
        try:
            return half_pixel if self.scale == "linear" else expm1(log(10) * half_pixel)
        except OverflowError as exc:
            raise ValueError("Logarithmic error exceeds numeric range") from exc


def _axes(c: CalibrationConfig) -> tuple[_Axis, _Axis]:
    x = _Axis(c.x1, c.x2, "linear" if c.x_is_categorical else c.x_scale,
              categorical=c.x_is_categorical)
    return x, _Axis(c.y1, c.y2, c.y_scale)


def pixel_to_data(px: float, py: float, calibration: CalibrationConfig) -> tuple[float, float]:
    a, b = _axes(calibration)
    return a.project(px, py), b.project(px, py)


def data_to_pixel(x: float, y: float, calibration: CalibrationConfig) -> tuple[float, float]:
    a, b = _axes(calibration)
    det = a.dx * b.dy - a.dy * b.dx
    if abs(det) < 1e-12 * sqrt(a.length2 * b.length2):
        raise ValueError("Parallel axes have no unique inverse")
    u, v = a.dot_target(x), b.dot_target(y)
    return (u * b.dy - v * a.dy) / det, (a.dx * v - b.dx * u) / det


def compute_calibration_metrics(calibration: CalibrationConfig,
                                **diagnostics: float | int) -> CalibrationMetrics:
    a, b = _axes(calibration)
    return CalibrationMetrics(
        pixels_per_unit_x=None if a.categorical else a.density,
        pixels_per_unit_y=b.density,
        axis_angle_deg=degrees(atan2(a.dy, a.dx)),
        estimated_error_x=None if a.categorical else a.error,
        estimated_error_y=b.error,
        **diagnostics,
    )


def project_bounds(point: ExtractedPoint, calibration: CalibrationConfig) -> None:
    """Project measured cap pixels. Keep their pixel coordinates for future edits."""
    if point.py_err_low is None and point.py_err_high is None:
        return
    axis = _Axis(calibration.y1, calibration.y2, calibration.y_scale)
    bounds = [axis.project(point.px, py) for py in (point.py_err_low, point.py_err_high)
              if py is not None]
    if len(bounds) == 2:
        point.y_err_low, point.y_err_high = sorted(bounds)
    elif bounds[0] < point.y:
        point.y_err_low, point.y_err_high = bounds[0], None
    else:
        point.y_err_low, point.y_err_high = None, bounds[0]


def recalibrate_series(calibration: CalibrationConfig,
                       series: list[ExtractedSeries]) -> list[ExtractedSeries]:
    a, b = _axes(calibration)
    result = []
    for item in series:
        points = [p.model_copy(update={
            "x": p.x if calibration.x_is_categorical else a.project(p.px, p.py),
            "y": b.project(p.px, p.py),
        }) for p in item.points]
        for point in points:
            project_bounds(point, calibration)
        result.append(item.model_copy(update={"points": points}))
    return result
