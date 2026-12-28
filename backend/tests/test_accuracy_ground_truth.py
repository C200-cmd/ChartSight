"""Full PNG -> detector -> extractor benchmark, with no supplied calibration or hints."""
import numpy as np
import pytest

from app.demos import get_demo_ground_truth


@pytest.mark.parametrize("kind,y_range", [("line", 60), ("bar", 100), ("scatter", 50)])
def test_demo_accuracy(client, kind, y_range):
    demo_id = f"demo_{kind}"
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
    data = {k: analysis[k] for k in ("image_id", "calibration", "plot_box", "category_labels")}
    data.update(chart_type=analysis["detected_chart_type"], series_specs=analysis["detected_series"],
                options={"num_samples": 25, "min_blob_area": 12})
    response = client.post("/api/v1/extract", json=data)
    assert response.status_code == 200, response.text
    series = response.json()["series"]
    truth = get_demo_ground_truth(demo_id)
    assert len(series) == 2
    assert {s["name"] for s in series} == set(truth)
    errors = []
    for item in series:
        expected_x, expected_y = np.array(truth[item["name"]]).T
        points = item["points"]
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