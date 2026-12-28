import math

import numpy as np
import pytest

from app.analyzer import _fit, parse_tick
from app.calibration import (compute_calibration_metrics, data_to_pixel, pixel_to_data,
                             recalibrate_series)
from app.schemas import CalibrationConfig, ExtractedSeries


def config(**updates):
    fields = dict(x1=dict(px=110, py=450, value=0), x2=dict(px=730, py=450, value=100),
                  y1=dict(px=110, py=450, value=0), y2=dict(px=110, py=50, value=1))
    return CalibrationConfig(**(fields | updates))


def test_linear_and_metrics():
    c = config()
    assert pixel_to_data(420, 350, c) == (50, 0.25)
    assert data_to_pixel(50, 0.25, c) == (420, 350)
    m = compute_calibration_metrics(c)
    assert (m.pixels_per_unit_x, m.pixels_per_unit_y, m.axis_angle_deg) == (6.2, 400, 0)
    assert m.estimated_error_x == pytest.approx(0.5 / 6.2)
    assert m.estimated_error_y == 0.00125


def test_logarithmic_both_axes():
    c = config(x_scale="log10", y_scale="log10", x1=dict(px=110, py=450, value=1),
               y1=dict(px=110, py=450, value=0.01))
    assert pixel_to_data(420, 250, c) == pytest.approx((10, 0.1))
    assert data_to_pixel(10, 0.1, c) == pytest.approx((420, 250))
    assert compute_calibration_metrics(c).estimated_error_y == pytest.approx(10**(0.5/200)-1)
    with pytest.raises(ValueError, match="log10"):
        data_to_pixel(0, 1, c)


def test_tilted_and_skewed_axes():
    c = config(x2=dict(px=510, py=490, value=100), y2=dict(px=150, py=50, value=1))
    assert pixel_to_data(320, 370, c) == pytest.approx((50, 0.25))
    assert data_to_pixel(50, 0.25, c) == pytest.approx((320, 370))
    assert compute_calibration_metrics(c).axis_angle_deg == pytest.approx(math.degrees(math.atan(.1)))
    c.y1.px += 17
    assert data_to_pixel(*pixel_to_data(200, 163, c), c) == pytest.approx((200, 163))


def test_categorical_preserves_edits():
    c = config(x_is_categorical=True)
    s = ExtractedSeries(id="s", name="S", color_hex="#abcdef",
                        points=[dict(id="p", px=420, py=350, x=3, y=0, label="Cat",
                                     manually_adjusted=True)])
    p = recalibrate_series(c, [s])[0].points[0]
    assert (p.x, p.y, p.label, p.manually_adjusted) == (3, 0.25, "Cat", True)
    assert s.points[0].y == 0
    metrics = compute_calibration_metrics(c)
    assert metrics.estimated_error_x is None
    assert metrics.pixels_per_unit_x is None


def test_categorical_equal_values_still_use_axis_geometry():
    c = config(x_is_categorical=True, x2=dict(px=510, py=490, value=0))
    assert pixel_to_data(420, 350, c) == (0, 0.25)
    with pytest.raises(ValueError, match="no unique inverse"):
        data_to_pixel(0, 0.25, c)
    metrics = compute_calibration_metrics(c)
    assert metrics.axis_angle_deg == pytest.approx(math.degrees(math.atan(0.1)))
    assert metrics.pixels_per_unit_x is metrics.estimated_error_x is None
    assert metrics.pixels_per_unit_y == 400
    c.x_is_categorical = False
    with pytest.raises(ValueError, match="span"):
        compute_calibration_metrics(c)


@pytest.mark.parametrize("c", [
    config(x_scale="log10"), config(y_scale="log10", y1=dict(px=110, py=450, value=-1)),
    config(x2=dict(px=110, py=450, value=10)),
    config(x_is_categorical=True, x2=dict(px=110, py=450, value=0)),
    config(y2=dict(px=110, py=450.0009, value=1)),
])
def test_invalid_axes(c):
    with pytest.raises(ValueError):
        pixel_to_data(10, 10, c)
    with pytest.raises(ValueError):
        compute_calibration_metrics(c)


def test_tick_formats():
    assert [parse_tick(t) for t in ("−2", "0.1", "30%", "1e-3", "10^2", "ViT")] == [
        -2, 0.1, 30, 0.001, 100, None]


def test_refined_inlier_fit_and_manual_diagnostics():
    ticks = [(0, 0), (101, 1), (199, 2), (250, 999), (301, 3), (402, 4)]
    diagnostics = {}
    warnings = []
    x1, u1, x2, u2, scale = _fit(ticks, 0, 402, warnings, "X", diagnostics)
    assert scale == "linear" and (u1, u2) == (0, 4) and warnings
    pixels = np.array([0, 101, 199, 301, 402])
    fit = np.polyval(np.polyfit(np.arange(5), pixels, 1), np.arange(5))
    assert (x1, x2) == pytest.approx((fit[0], fit[-1]))
    assert diagnostics["matched_ticks_x"] == 5
    assert diagnostics["rms_residual_px_x"] == pytest.approx(np.sqrt(np.mean((fit-pixels)**2)))
    assert diagnostics["r2_x"] == pytest.approx(1 - np.mean((fit-pixels)**2)/pixels.var())
    _fit([(300, 1), (12, 2)], 300, 12, warnings, "Y", diagnostics)
    assert diagnostics["matched_ticks_y"] == 2 and diagnostics["r2_y"] == 1
    assert diagnostics["rms_residual_px_y"] == 0
    manual = compute_calibration_metrics(config())
    assert manual.rms_residual_px_x is manual.r2_y is None
    assert manual.matched_ticks_x == manual.matched_ticks_y == 0


@pytest.mark.parametrize("reversed_axis", [False, True])
def test_recalibrate_tilted_log_bounds(reversed_axis):
    c = config(y_scale="log10", y1=dict(px=110, py=450, value=100 if reversed_axis else 1),
               y2=dict(px=130, py=50, value=1 if reversed_axis else 100))
    series = ExtractedSeries(id="s", name="S", color_hex="#112233", points=[
        dict(id="p", x=0, y=0, px=225, py=220, py_err_low=251, py_err_high=184,
             y_err_low=0, y_err_high=0),
        dict(id="q", x=0, y=0, px=225, py=220, py_err_high=184)])
    p, q = recalibrate_series(c, [series])[0].points
    expected = sorted(pixel_to_data(225, py, c)[1] for py in (251, 184))
    assert (p.y_err_low, p.y_err_high) == pytest.approx(expected)
    assert p.y_err_low < p.y < p.y_err_high
    assert (p.py_err_low, p.py_err_high) == (251, 184)
    assert (q.y_err_high if reversed_axis else q.y_err_low) is None
    assert (q.y_err_low if reversed_axis else q.y_err_high) == pixel_to_data(225, 184, c)[1]
    assert series.points[0].y_err_low == 0
