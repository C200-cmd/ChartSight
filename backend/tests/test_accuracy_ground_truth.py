"""Full PNG -> detector -> extractor benchmark, with no supplied calibration or hints."""
import numpy as np
import pytest

from app.demos import get_demo_error_bounds, get_demo_ground_truth


def analyze_demo(client, demo_id, kind):
    response = client.post(f"/api/v1/demos/{demo_id}/load")
    assert response.status_code == 200, response.text
    upload = response.json()
    assert client.get(upload["image_url"]).content.startswith(b"\x89PNG")
    response = client.post("/api/v1/analyze", json={"image_id": upload["image_id"]})
    assert response.status_code == 200, response.text
    analysis = response.json()
    assert analysis["detected_chart_type"] == kind
    assert len(analysis["detected_series"]) == 2
    assert analysis["metadata"]["chart_type"] == kind
    assert analysis["calibration"]["x_is_categorical"] == (kind == "bar")
    metrics = analysis["metrics"]
    assert metrics["matched_ticks_y"] >= 4
    assert metrics["r2_y"] > 0.999
    assert metrics["rms_residual_px_y"] < 1.5
    if kind != "bar":
        assert metrics["matched_ticks_x"] >= 4
        assert metrics["r2_x"] > 0.999
        assert metrics["rms_residual_px_x"] < 1.5
    data = {k: analysis[k] for k in ("image_id", "calibration", "plot_box", "category_labels")}
    data.update(chart_type=analysis["detected_chart_type"], series_specs=analysis["detected_series"],
                options={"num_samples": 25, "min_blob_area": 12})
    return data


def extract_demo(client, data):
    response = client.post("/api/v1/extract", json=data)
    assert response.status_code == 200, response.text
    return response.json()["series"]


@pytest.mark.parametrize("kind,y_range", [("line", 60), ("bar", 100), ("scatter", 50)])
def test_demo_accuracy(client, kind, y_range):
    demo_id = f"demo_{kind}"
    series = extract_demo(client, analyze_demo(client, demo_id, kind))
    truth = get_demo_ground_truth(demo_id)
    assert len(series) == 2
    assert {s["name"] for s in series} == set(truth)
    errors = []
    for item in series:
        expected_x, expected_y = np.array(truth[item["name"]]).T
        points = item["points"]
        assert all(p[key] is None for p in points for key in
                   ("y_err_low", "y_err_high", "py_err_low", "py_err_high"))
        x, y = np.array([(p["x"], p["y"]) for p in points]).T
        assert np.all(np.diff(x) > 0)
        if kind == "line":
            assert len(x) == 25
            assert np.allclose(x, np.linspace(0, 100, 25), atol=0.35)
            expected_y = np.interp(x, expected_x, expected_y)
        else:
            assert len(points) == len(expected_x)
            assert np.allclose(x, expected_x, atol=0.2)
        if kind == "bar":
            assert [p["label"] for p in points] == ["ResNet", "ViT", "VLM-Zero", "ChartSight"]
        error = np.mean(np.abs(y-expected_y)) / y_range * 100
        assert error < 3, (item["name"], points)
        errors.append(error)
    print(f"{demo_id} normalized Y MAE = {np.mean(errors):.6f}% "
          f"({errors[0]:.6f}%, {errors[1]:.6f}%)")


def test_sd_caps_and_bar_heights(client):
    data = analyze_demo(client, "demo_error_bar", "bar")
    assert data["category_labels"] == ["Base", "CV-Only", "VLM-Only", "ChartSight"]
    series = extract_demo(client, data)
    heights = get_demo_ground_truth("demo_error_bar")
    bounds = get_demo_error_bounds()
    assert {s["name"] for s in series} == set(heights)
    for s in series:
        name = s["name"]
        assert len(s["points"]) == 4
        for i, p in enumerate(s["points"]):
            assert p["x"] == i
            assert abs(p["y"] - heights[name][i][1]) < 2
            assert p["py_err_high"] < p["py"] < p["py_err_low"]
            assert abs(p["y_err_low"] - bounds[name][i][0]) < 3
            assert abs(p["y_err_high"] - bounds[name][i][1]) < 3
    data["options"]["extract_error_bars"] = False
    assert all(p["y_err_high"] is None for s in extract_demo(client, data) for p in s["points"])


def test_monochrome_log_decay(client):
    data = analyze_demo(client, "demo_log_mono", "line")
    assert data["calibration"]["y_scale"] == "log10"
    truth = get_demo_ground_truth("demo_log_mono")
    series = extract_demo(client, data)
    assert {s["name"]: s["color_hex"] for s in series} == {
        "Solid Decay": "#111827", "Dashed Reference": "#6B7280"}
    for s in series:
        xs, ys = np.asarray(truth[s["name"]]).T
        x, y = np.array([(p["x"], p["y"]) for p in s["points"]]).T
        assert len(x) == 25 and x[0] < 0.5 and x[-1] > 49
        expected = np.interp(x, xs, np.log10(ys))
        assert np.max(np.abs(np.log10(y) - expected)) / 3 < 0.03
        assert all(p["y_err_high"] is None for p in s["points"])
