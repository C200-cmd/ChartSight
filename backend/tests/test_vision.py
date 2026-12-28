"""Independent fixtures for geometry not present in the publication demos."""
import cv2
import numpy as np
import pytest
from matplotlib.figure import Figure
from PIL import Image

from app import analyzer
from app.extractors import extract
from app.schemas import ExtractRequest
from app.vision import Foreground

RED = (225, 40, 40)
BLUE = (31, 75, 222)


def canvas():
    image = np.full((320, 500, 3), 255, np.uint8)
    cv2.line(image, (50, 30), (50, 270), (0, 0, 0), 2)
    cv2.line(image, (50, 270), (460, 270), (0, 0, 0), 2)
    return image


def run_extraction(image, kind, tmp_path):
    path = tmp_path / "chart.png"
    Image.fromarray(image).save(path)
    box, found = analyzer.detect_plot_box(image)
    assert found
    fg = Foreground(image, box)
    colors = fg.palette()
    assert analyzer._classify(fg, colors) == kind
    specs = [dict(id="red", name="Red", color_hex="#E12828")]
    if kind == "line":
        specs.append(dict(id="blue", name="Blue", color_hex="#1F4BDE"))
    req = ExtractRequest(image_id="0"*32, chart_type=kind, plot_box=box,
                         calibration=dict(x1=dict(px=50, py=270, value=0),
                                          x2=dict(px=460, py=270, value=410),
                                          y1=dict(px=50, py=270, value=0),
                                          y2=dict(px=50, py=30, value=240)),
                         series_specs=specs)
    return extract(path, req).series


def test_open_axes_with_ticks():
    image = canvas()
    for x in range(50, 461, 41):
        cv2.line(image, (x, 270), (x, 275), (0, 0, 0), 1)
    for y in range(30, 271, 40):
        cv2.line(image, (44, y), (50, y), (0, 0, 0), 1)
    box, found = analyzer.detect_plot_box(image)
    assert found
    assert (box.x, box.y, box.right, box.bottom) == pytest.approx((50, 30, 460, 270), abs=2)


def test_marker_split_and_interior_legend(tmp_path):
    image = canvas()
    centers = [(105, 145), (180, 130), (197, 130), (283, 80), (360, 170)]
    for center in centers:
        cv2.circle(image, center, 10, RED, -1)
    cv2.rectangle(image, (295, 43), (450, 97), (150, 150, 150), 1)
    cv2.circle(image, (323, 70), 10, RED, -1)
    cv2.putText(image, "Data", (352, 78), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (20, 20, 20), 2)
    series, = run_extraction(image, "scatter", tmp_path)
    assert len(series.points) == len(centers)
    for point, expected in zip(series.points, centers):
        assert (point.px, point.py) == pytest.approx(expected, abs=1)


def test_line_crossing(tmp_path):
    image = canvas()
    cv2.line(image, (60, 220), (450, 60), RED, 4)
    cv2.line(image, (60, 60), (450, 220), BLUE, 4)
    red, blue = run_extraction(image, "line", tmp_path)
    for series in (red, blue):
        assert len(series.points) == 25
        assert series.points[12].py == pytest.approx(140, abs=1)
    assert red.points[0].y < red.points[-1].y
    assert blue.points[0].y > blue.points[-1].y


def test_log_consensus_and_missing_ocr(tmp_path, monkeypatch):
    ticks = [(0, 0.1), (100, 1), (200, 10), (300, 400), (400, 1000)]
    warnings = []
    assert analyzer._fit(ticks, 0, 400, warnings, "X") == (0, 0.1, 400, 1000, "log10")
    assert warnings
    monkeypatch.setattr(analyzer, "_engine", lambda: None)
    path = tmp_path / "blank.png"
    Image.new("RGB", (200, 120), "white").save(path)
    result = analyzer.analyze(path, "f"*32, "bar")
    assert not analyzer.ocr_available()
    assert result.detected_chart_type == "bar"
    assert result.confidence < 0.5
    assert any("OCR unavailable" in w for w in result.warnings)


def test_ocr_superscripts_on_log_axes(tmp_path):
    fig = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = fig.subplots()
    ax.spines[["top", "right"]].set_visible(False)
    x = np.geomspace(0.01, 10, 200)
    ax.plot(x, x**2, label="Quadratic")
    ax.plot(x, 10*x, label="Linear")
    ax.set(xlabel="Time (s)", ylabel="Distance (m)", title="Test of curves",
           xlim=(0.01, 10), ylim=(0.001, 100), xscale="log", yscale="log")
    ax.legend()
    path = tmp_path / "powers.png"
    fig.savefig(path, format="png")
    result = analyzer.analyze(path, "f"*32)
    c = result.calibration
    assert c.x_scale == c.y_scale == "log10"
    assert (c.x1.value, c.x2.value, c.y1.value, c.y2.value) == (0.01, 10, 0.001, 100)
    assert [s.name for s in result.detected_series] == ["Quadratic", "Linear"]