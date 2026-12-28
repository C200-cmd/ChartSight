"""Independent fixtures for geometry not present in the publication demos."""
import cv2
import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image

from app import analyzer
from app.extractors import extract
from app.schemas import ExtractRequest, PlotBox
from app.vision import Foreground, _is_fringe, hex_rgb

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


def _measure(image, kind, tmp_path, color="#E12828", **options):
    path = tmp_path / "observations.png"
    Image.fromarray(image).save(path)
    req = ExtractRequest(image_id="0"*32, chart_type=kind,
                         plot_box=dict(x=50, y=30, width=410, height=240),
                         calibration=dict(x1=dict(px=50, py=270, value=0),
                                          x2=dict(px=460, py=270, value=410),
                                          y1=dict(px=50, py=270, value=0),
                                          y2=dict(px=50, py=30, value=240)),
                         series_specs=[dict(id="s", name="S", color_hex=color)],
                         options=options)
    return extract(path, req).series[0].points


@pytest.mark.parametrize("ink", [(0, 0, 0), (31, 41, 55), (75, 85, 99), (107, 114, 128)])
def test_neutral_mask_and_interior_legend(ink):
    image = canvas()
    cv2.line(image, (50, 160), (460, 160), (208,)*3, 1)
    cv2.line(image, (250, 30), (250, 270), (220,)*3, 1)
    cv2.line(image, (60, 227), (440, 125), ink, 3)
    cv2.rectangle(image, (275, 43), (450, 97), (155,)*3, 1)
    cv2.line(image, (290, 70), (333, 70), ink, 3)
    cv2.putText(image, "Data", (352, 78), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (20,)*3, 2)
    fg = Foreground(image, PlotBox(x=50, y=30, width=410, height=240))
    target = hex_rgb(np.array(ink))
    assert [hex_rgb(c) for c in fg.palette()] == [target]
    assert len(fg.legend) == 1
    mask = fg.mask(target, 35)
    assert mask[146, 200] and not mask[130, 200]
    assert not mask[:70, 220:].any()
    assert not mask[:, :2].any() and not mask[-2:].any()


@pytest.mark.parametrize("kind", ["line", "scatter"])
@pytest.mark.parametrize("whisker", [(15, 20, 20), RED])
def test_asymmetric_observed_caps(tmp_path, kind, whisker):
    image = canvas()
    cv2.line(image, (255, 95), (255, 176), whisker, 2)
    for y in (95, 176):
        cv2.line(image, (246, y), (264, y), whisker, 2)
    if kind == "line":
        cv2.line(image, (65, 145), (445, 145), RED, 3)
    cv2.circle(image, (255, 145), 7, RED, -1)
    points = _measure(image, kind, tmp_path)
    center, = [p for p in points if abs(p.px-255) < 1]
    assert center.py == pytest.approx(145, abs=1)
    assert (center.py_err_high, center.py_err_low) == pytest.approx((95, 176), abs=1)
    assert (center.y_err_high, center.y_err_low) == pytest.approx((175, 94), abs=1)
    assert sum(p.y_err_high is not None for p in points) == 1
    if kind == "scatter":
        assert len(points) == 1


def test_bar_rejects_annotation_grid_border_and_missing_lower_cap(tmp_path):
    image = canvas()
    for x in (110, 190, 270, 350, 420):
        cv2.rectangle(image, (x-20, 150), (x+20, 269), RED, -1)
    # One observed upper cap, with no evidence below the bar top.
    cv2.line(image, (110, 130), (110, 150), (0,)*3, 1)
    cv2.line(image, (100, 130), (120, 130), (0,)*3, 1)
    cv2.line(image, (190, 82), (190, 150), (0,)*3, 1)
    cv2.line(image, (50, 82), (460, 82), (0,)*3, 1)
    cv2.line(image, (270, 30), (270, 150), (0,)*3, 1)
    cv2.line(image, (260, 30), (280, 30), (0,)*3, 1)
    cv2.putText(image, "42", (335, 142), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,)*3, 2)
    cv2.line(image, (420, 148), (420, 150), (0,)*3, 1)
    cv2.line(image, (412, 148), (428, 148), (0,)*3, 1)
    points = _measure(image, "bar", tmp_path)
    assert len(points) == 5
    assert points[0].py_err_high == 130 and points[0].y_err_high == 140
    assert all(p.py_err_low is p.y_err_low is None for p in points)
    assert all(p.py_err_high is p.y_err_high is None for p in points[1:])


def test_dark_caps_on_grayscale_bars(tmp_path):
    image = canvas()
    cv2.rectangle(image, (115, 145), (165, 269), (107, 114, 128), -1)
    cv2.line(image, (140, 110), (140, 165), (17, 24, 39), 2)
    for y in (110, 165):
        cv2.line(image, (132, y), (148, y), (17, 24, 39), 2)
    fg = Foreground(image, PlotBox(x=50, y=30, width=410, height=240))
    assert [hex_rgb(c) for c in fg.palette()] == ["#6B7280"]
    point, = _measure(image, "bar", tmp_path, color="#6B7280")
    assert point.py == 145
    assert (point.py_err_high, point.py_err_low) == pytest.approx((110, 165), abs=1)


def test_dots_and_dashes_bridge_only_short_consistent_gaps(tmp_path):
    image = canvas()
    for x in range(70, 218, 16):
        cv2.circle(image, (x, 210-(x-70)//4), 2, RED, -1)
    for x in range(300, 435, 32):
        cv2.line(image, (x, 210-(x-70)//4), (x+10, 210-(x-60)//4), RED, 2)
    cv2.line(image, (115, 60), (125, 65), RED, 2)
    bridged = _measure(image, "line", tmp_path, num_samples=101)
    raw = _measure(image, "line", tmp_path, num_samples=101, bridge_dashed_gaps=False)
    assert len(bridged) > 2*len(raw)
    assert not any(217 < p.px < 298 for p in bridged)
    assert max(abs(p.py - (210-(p.px-70)/4)) for p in bridged) < 2


@pytest.mark.parametrize("kind", ["line", "scatter", "dashed"])
@pytest.mark.parametrize("dpi", [100, 150])
def test_matplotlib_markers_and_short_dashes(tmp_path, kind, dpi):
    fig = Figure(figsize=(6, 4), dpi=dpi)
    ax = fig.subplots()
    ax.grid(True, color="#CCCCCC")
    ax.set_axisbelow(True)
    ax.set(xlim=(0, 6), ylim=(0, 100))
    x, y = np.arange(1, 6), np.array([30, 45, 60, 70, 85])
    sd = np.array([6, 5, 4, 8, 4])
    if kind == "dashed":
        ax.plot(x, y, "--", color="#6B7280")
    else:
        ax.errorbar(x, y, fmt="o" if kind == "scatter" else "-o", color="#0072B2",
                    yerr=sd, ecolor="#111827", capsize=4, elinewidth=1.6)
    path = tmp_path / "markers.png"
    fig.savefig(path)
    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB"))
    box, found = analyzer.detect_plot_box(rgb)
    assert found
    fg = Foreground(rgb, box)
    colors = fg.palette()
    assert len(colors) == 1
    chart = analyzer._classify(fg, colors)
    assert chart == ("scatter" if kind == "scatter" else "line")
    req = ExtractRequest(image_id="0"*32, chart_type=chart, plot_box=box,
                         calibration=dict(x1=dict(px=box.x, py=box.bottom, value=0),
                                          x2=dict(px=box.right, py=box.bottom, value=6),
                                          y1=dict(px=box.x, py=box.bottom, value=0),
                                          y2=dict(px=box.x, py=box.y, value=100)),
                         series_specs=[dict(id="s", name="S", color_hex=hex_rgb(colors[0]))])
    points = extract(path, req).series[0].points
    assert len(points) == (5 if kind == "scatter" else 25)
    measured = [p for p in points if p.y_err_high is not None]
    if kind == "dashed":
        assert not measured
    else:
        assert len(measured) == 5
        assert np.allclose([p.x for p in measured], x, atol=0.02)
        assert np.allclose([p.y for p in measured], y, atol=0.5)
        assert np.allclose([p.y_err_low for p in measured], y-sd, atol=0.5)
        assert np.allclose([p.y_err_high for p in measured], y+sd, atol=0.5)


def _auto_extract(path, kind):
    result = analyzer.analyze(path, "scan")
    assert result.detected_chart_type == kind
    assert len(result.detected_series) == 1
    req = ExtractRequest(image_id=result.image_id, chart_type=kind, plot_box=result.plot_box,
                         calibration=result.calibration, series_specs=result.detected_series,
                         category_labels=result.category_labels)
    series, = extract(path, req).series
    return result, series.points


@pytest.mark.parametrize("dpi,color,errors", [
    (100, "#0072B2", True), (130, "#0072B2", True),
    (100, "#56B4E9", True), (150, "#0072B2", False),
])
def test_signed_bars_lossy_jpeg(tmp_path, dpi, color, errors):
    fig = Figure(figsize=(7, 4.5), dpi=dpi)
    ax = fig.subplots()
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#DDDDDD")
    ax.axhline(0, color="#444444", lw=1)
    ax.set(ylim=(-30, 60), yticks=range(-30, 61, 10), xlabel="Method", ylabel="Change (%)")
    values, sd = np.array([35, -18, 46, 22]), np.array([4, 5, 6, 3])
    ax.bar(["Alpha", "Beta", "Gamma", "Delta"], values, color=color, width=0.58,
           yerr=sd if errors else None, ecolor="#111827", capsize=5, error_kw={"elinewidth": 1.6})
    path = tmp_path / "signed.jpg"
    fig.savefig(path, format="jpeg", pil_kwargs={"quality": 68})
    analysis, points = _auto_extract(path, "bar")
    assert analysis.calibration.x_is_categorical
    assert len(points) == 4
    assert np.allclose([p.y for p in points], values, atol=0.8)
    if errors:
        assert all(p.py_err_high is not None and p.py_err_low is not None for p in points)
        assert all(p.py_err_high < p.py < p.py_err_low for p in points)
        assert np.allclose([p.y_err_low for p in points], values-sd, atol=0.8)
        assert np.allclose([p.y_err_high for p in points], values+sd, atol=0.8)
    else:
        assert all(p.py_err_high is p.py_err_low is p.y_err_low is p.y_err_high is None
                   for p in points)


@pytest.mark.parametrize("angle,closed,dpi", [(1.6, False, 130), (-2.9, True, 130), (1.6, False, 80)])
def test_tilted_noisy_paper_scatter(tmp_path, angle, closed, dpi):
    fig = Figure(figsize=(7, 4.5), dpi=dpi)
    ax = fig.subplots()
    ax.spines[["top", "right"]].set_visible(closed)
    ax.set(xlim=(0, 100), ylim=(0, 50), xticks=range(0, 101, 20), yticks=range(0, 51, 10),
           xlabel="Dose (mg)", ylabel="Response", title="Scanned measurements")
    x = [9, 22, 36, 55, 67, 83, 95]
    y = [8, 17, 11, 30, 21, 38, 44]
    ax.scatter(x, y, s=65, color="#0072B2")
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    rgb = np.asarray(canvas.buffer_rgba())[:, :, :3]
    h, w = rgb.shape[:2]
    rotation = cv2.getRotationMatrix2D((w/2, h/2), angle, 1)
    tilted = cv2.warpAffine(rgb, rotation, (w, h), borderValue=(255,)*3)
    noise = np.random.default_rng(7).integers(-4, 5, tilted.shape)
    scan = np.clip(tilted+noise, 0, 255).astype(np.uint8)
    path = tmp_path / "scan.png"
    Image.fromarray(scan).save(path)
    box, found = analyzer.detect_plot_box(scan)
    assert found
    analysis, points = _auto_extract(path, "scatter")
    assert analysis.plot_box == box
    assert abs(analysis.metrics.axis_angle_deg) > 0.8
    assert analysis.metrics.axis_angle_deg == pytest.approx(-angle, abs=0.35)
    assert analysis.metrics.matched_ticks_x >= 4 and analysis.metrics.matched_ticks_y >= 4
    assert len(points) == len(x)
    assert np.max(np.abs(np.array([p.x for p in points])-x)) / 100 < 0.03
    assert np.max(np.abs(np.array([p.y for p in points])-y)) / 50 < 0.03
    anchors = ax.transData.transform([(0, 0), (100, 0), (0, 50), (100, 50)])
    anchors[:, 1] = h-anchors[:, 1]
    corners = cv2.transform(anchors[None, :, :], rotation)[0]
    assert (box.x, box.y) == pytest.approx(corners.min(axis=0), abs=4)
    assert (box.right, box.bottom) == pytest.approx(corners.max(axis=0), abs=4)


def test_red_curve_over_uncertainty_band():
    image = canvas()
    x = np.arange(65, 445)
    y = (150 + 34*np.sin(x/28)).astype(int)
    for px, py in zip(x, y):
        image[py-22:py+23, px] = (211, 211, 211)
    # Two intermediate coverage levels along the edge of the red curve.
    curve = np.column_stack([x, y]).astype(np.int32)
    for width, color in [(7, (218, 174, 174)), (5, (240, 69, 69)), (3, (255, 0, 0))]:
        cv2.polylines(image, [curve], False, color, width, cv2.LINE_AA)
    fg = Foreground(image, PlotBox(x=50, y=30, width=410, height=240))
    assert [hex_rgb(c) for c in fg.palette()] == ["#FF0000"]
    base = np.array([255, 0, 0])
    assert _is_fringe(np.array([240, 69, 69]), base)
    assert _is_fringe(np.array([218, 174, 174]), base)
    assert not _is_fringe(np.array([240, 95, 0]), base)
    assert not _is_fringe(np.array([80, 80, 80]), np.array([20, 20, 20]))
