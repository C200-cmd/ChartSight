import csv
import io
import os
import re
import shutil
import subprocess
import sys
from html import escape
from xml.etree import ElementTree

import pymupdf as fitz
import pytest
from PIL import Image

from app import storage
from app.schemas import Crop, PixelPoint, PlotBox


def test_health_demos_and_cors(client):
    response = client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.json() == dict(status="ok", version="1.0.0", ocr_available=True,
                                   pdf_available=True)
    assert [d["id"] for d in client.get("/api/v1/demos").json()["demos"]] == [
        "demo_line", "demo_bar", "demo_scatter"]
    assert client.post("/api/v1/demos/absent/load").status_code == 400


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_upload_and_sample_color(client, fmt):
    data = io.BytesIO()
    Image.new("RGB", (32, 24), "#DC2626").save(data, format=fmt)
    r = client.post("/api/v1/upload", files={"file": ("test.img", data.getvalue())})
    assert r.status_code == 200
    info = r.json()
    assert re.fullmatch(r"[0-9a-f]{32}", info["image_id"])
    assert (info["width"], info["height"], info["source_type"]) == (32, 24, "image")
    png = client.get(info["image_url"])
    assert png.headers["content-type"] == "image/png"
    image = Image.open(io.BytesIO(png.content))
    assert image.format == "PNG" and image.mode == "RGB"
    sample = client.post("/api/v1/sample-color", json=dict(image_id=info["image_id"],
                                                            px=-100, py=500, radius=2)).json()
    assert sample["rgb"] == list(image.getpixel((0, 23)))
    if fmt == "PNG":
        assert sample == dict(color_hex="#DC2626", rgb=[220, 38, 38])


def test_browser_numbers():
    box = PlotBox(x=110.0, y=50, width=620.0, height=400.0)
    assert box.model_dump() == dict(x=110, y=50, width=620, height=400)
    assert all(type(v) is int for v in box.model_dump().values())
    assert PixelPoint(px=110, py=10.5).py == 10.5
    with pytest.raises(ValueError):
        PlotBox(x=110.5, y=50, width=620, height=400)
    with pytest.raises(ValueError):
        PixelPoint(px=1, py=2, extra=3)


@pytest.mark.parametrize("value", [True, False, "invalid", float("nan"), float("inf"), -float("inf")])
def test_reject_invalid_numbers(value):
    with pytest.raises(ValueError):
        PlotBox(x=value, y=50, width=620, height=400)
    with pytest.raises(ValueError):
        PixelPoint(px=1, py=value)


def test_rejected_files_and_paths(client):
    for route in ("upload", "pdf/upload"):
        r = client.post("/api/v1/" + route, files={"file": ("broken", b"garbage")})
        assert r.status_code == 400
        assert client.post("/api/v1/" + route, files={"file": ("big", b"0" * (20*1024**2+1))}
                           ).status_code == 400
    assert client.get("/api/v1/images/" + "f"*32).status_code == 404
    assert client.get("/api/v1/images/..%5Csecret").status_code in (400, 404)
    for identifier in ("../other", "F"*32, "a"*32+"\n", "..\\secrets"):
        r = client.post("/api/v1/analyze", json=dict(image_id=identifier))
        assert r.status_code == 400
        with pytest.raises(ValueError):
            storage.image_path(identifier)


def test_reject_password_protected_pdf(client):
    with fitz.open() as doc:
        doc.new_page()
        data = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="reader")
    response = client.post("/api/v1/pdf/upload", files={"file": ("locked.pdf", data)})
    assert response.status_code == 400


def test_repaired_pdf_upload_and_render(client):
    with fitz.open() as doc:
        doc.new_page(width=200, height=100)
        data = re.sub(rb"startxref\s+\d+", b"startxref\n0", doc.tobytes())
    with fitz.open(stream=data, filetype="pdf") as repaired:
        assert repaired.is_repaired
    response = client.post("/api/v1/pdf/upload", files={"file": ("repaired.pdf", data)})
    assert response.status_code == 200, response.text
    assert response.json()["page_count"] == 1
    preview = client.get(f"/api/v1/pdf/{response.json()['pdf_id']}/page/1?dpi=72")
    assert preview.status_code == 200
    assert Image.open(io.BytesIO(preview.content)).size == (200, 100)


def test_crop_clamps_only_small_overruns(client):
    edge = Crop(x=0.30000000000000004, y=0.30000000000000004, width=0.7, height=0.7)
    assert edge.x + edge.width == edge.y + edge.height == 1.0
    crop = Crop(x=0.30000000000000004, y=0.5, width=0.7000000000000002, height=0.50001)
    assert crop.width == 1 - crop.x
    assert crop.height == 1 - crop.y
    with pytest.raises(ValueError):
        Crop(x=1, y=0, width=0.000001, height=1)
    with fitz.open() as doc:
        doc.new_page(width=400, height=200)
        upload = client.post("/api/v1/pdf/upload", files={"file": ("page.pdf", doc.tobytes())})
    path = f"/api/v1/pdf/{upload.json()['pdf_id']}/crop"
    bounds = dict(x=0.3, y=0.5, width=0.700001, height=0.500001)
    response = client.post(path, json=dict(page_num=1.0, dpi=72.0, crop=bounds))
    assert response.status_code == 200, response.text
    assert (response.json()["width"], response.json()["height"]) == (280, 100)
    for overflow in ({"width": 0.700011}, {"height": 0.500011}):
        assert client.post(path, json=dict(page_num=1, crop=bounds | overflow)).status_code == 422


def test_pdf_render_and_normalized_crop(client):
    with fitz.open() as doc:
        doc.new_page(width=300, height=400)
        second = doc.new_page(width=400, height=200)
        second.draw_rect(fitz.Rect(200, 0, 400, 100), fill=(1, 0, 0), color=None)
        response = client.post("/api/v1/pdf/upload", files={"file": ("two.pdf", doc.tobytes())})
    assert response.status_code == 200, response.text
    assert response.json()["page_count"] == 2
    path = "/api/v1/pdf/" + response.json()["pdf_id"]
    page = client.get(path + "/page/1?dpi=144")
    assert page.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(page.content)).size == (600, 800)
    assert client.get(path + "/page/0").status_code == 400
    assert client.get(path + "/page/3").status_code == 400
    payload = dict(page_num=2, dpi=72, crop=dict(x=0.5, y=0, width=0.5, height=0.5))
    r = client.post(path + "/crop", json=payload)
    assert r.status_code == 200
    info = r.json()
    assert info["source_type"] == "pdf"
    image = Image.open(io.BytesIO(client.get(info["image_url"]).content))
    assert image.size == (200, 100) and image.getpixel((30, 30)) == (255, 0, 0)
    payload["crop"]["x"] = 0.7
    assert client.post(path + "/crop", json=payload).status_code == 422
    payload["crop"] = None
    assert client.post(path + "/crop", json=payload).json()["width"] == 400


def project(kind, language):
    categories = kind == "bar"
    cal = dict(x1=dict(px=0, py=100, value=1), x2=dict(px=100, py=100, value=100),
               y1=dict(px=0, py=100, value=1), y2=dict(px=0, py=0, value=100),
               x_is_categorical=categories, x_scale="linear" if categories else "log10",
               y_scale="linear" if categories else "log10")
    meta = dict(title='<script>alert(1)</script>', x_label='x"\\\n); stop("x") #',
                y_label="y'); raise AssertionError() #", chart_type=kind)
    series = []
    for i, name in enumerate(['A, "quoted" & <unsafe>', "B"]):
        points = [dict(id=f"p{i}{j}", x=j if categories else 10**j, y=j+1+i,
                       px=j*50, py=100-j*50, label=["one", "two, 2", "<three>"][j]
                       if categories else None) for j in range(3)]
        series.append(dict(id=f"s{i}", name=name, color_hex=["#DC2626", "#2563EB"][i],
                           points=points))
    return dict(image_id="f"*32, calibration=cal, series=series, language=language,
                metadata=meta, metrics=None)


def test_recalibrate_and_validation(client):
    state = project("line", "en")
    data = {k: state[k] for k in ("series", "calibration")}
    r = client.post("/api/v1/recalibrate", json=data)
    assert r.status_code == 200
    assert r.json()["series"][0]["points"][1]["y"] == 10
    for location, field in [("metadata", "chart_type"), ("calibration", "y_scale")]:
        bad = project("bar", "en")
        bad[location][field] = "invalid"
        assert client.post("/api/v1/export", json=bad).status_code == 422
    assert client.post("/api/v1/export", json=state | {"language": "fr"}).status_code == 422
    data["calibration"]["x1"]["value"] = 0
    assert client.post("/api/v1/recalibrate", json=data).status_code == 400


def test_categorical_bars_with_equal_anchor_values(client):
    data = io.BytesIO()
    image = Image.new("RGB", (101, 101), "white")
    image.paste("#DC2626", (10, 30, 30, 100))
    image.paste("#DC2626", (60, 50, 80, 100))
    image.save(data, format="PNG")
    upload = client.post("/api/v1/upload", files={"file": ("bars.png", data.getvalue())})
    state = project("bar", "en")
    state["image_id"] = upload.json()["image_id"]
    cal = state["calibration"]
    cal["x1"]["value"] = cal["x2"]["value"] = cal["y1"]["value"] = 0
    payload = dict(image_id=state["image_id"], chart_type="bar", calibration=cal,
                   plot_box=dict(x=0.0, y=0.0, width=100.0, height=100.0),
                   category_labels=["Alpha", "Beta"],
                   series_specs=[dict(id="s", name="Scores", color_hex="#DC2626")])
    response = client.post("/api/v1/extract", json=payload)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["metrics"]["pixels_per_unit_x"] is None
    assert result["metrics"]["estimated_error_x"] is None
    points = result["series"][0]["points"]
    assert [(p["x"], p["label"], p["y"]) for p in points] == [(0, "Alpha", 70), (1, "Beta", 50)]
    cal["y2"]["value"] = 200
    recal = client.post("/api/v1/recalibrate", json=dict(calibration=cal, series=result["series"]))
    assert recal.status_code == 200, recal.text
    state.update(recal.json())
    points = state["series"][0]["points"]
    assert [(p["x"], p["label"], p["y"]) for p in points] == [(0, "Alpha", 140), (1, "Beta", 100)]
    exported = client.post("/api/v1/export", json=state)
    assert exported.status_code == 200, exported.text
    assert "categorical" in exported.json()["accessibility"]["long_description_md"]


@pytest.mark.parametrize("language", ["en", "zh"])
def test_scientific_text_in_markdown_and_html(client, language):
    state = project("line", language)
    title = "p < 0.05 & R^2 > 0.9"
    label = "A & B < C"
    state["metadata"].update(title=title, y_label=label)
    response = client.post("/api/v1/export", json=state)
    assert response.status_code == 200, response.text
    a = response.json()["accessibility"]
    for text in (title, label, state["series"][0]["name"]):
        assert text in a["long_description_md"]
        assert escape(text) in a["aria_html"]
        assert text not in a["aria_html"]


def check_r_syntax(code):
    if shutil.which("Rscript"):
        subprocess.run(["Rscript", "--vanilla", "-e", 'parse(file = "stdin")'],
                       input=code, text=True, check=True, capture_output=True, timeout=30)
    # Also check delimiters and string escapes on systems without R.
    stripped = re.sub(r'"(?:[^"\\\r\n]|\\.)*"', "", code)
    assert '"' not in stripped and "stop(" not in stripped and "raise AssertionError" not in stripped
    depth = 0
    for c in stripped:
        depth += (c == "(") - (c == ")")
        assert depth >= 0
    assert depth == 0 and "library(ggplot2)" in code


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("kind", ["line", "bar", "scatter"])
def test_exports(client, tmp_path, language, kind):
    state = project(kind, language)
    response = client.post("/api/v1/export", json=state)
    assert response.status_code == 200, response.text
    out = response.json()
    tidy = list(csv.reader(io.StringIO(out["csv"])))
    assert tidy[0] == ["series", "label", "x", "y", "px", "py"] and len(tidy) == 7
    assert tidy[1][0] == state["series"][0]["name"]
    wide = list(csv.reader(io.StringIO(out["csv_wide"])))
    assert len(wide) == 4 and wide[2][1:] == ["2.0", "3.0"]
    assert wide[2][0] == ("two, 2" if kind == "bar" else "10.0")
    a = out["accessibility"]
    assert len(a["short_alt"]) <= 150
    assert ("概览" if language == "zh" else "Overview") in a["long_description_md"]
    assert "±0.5" in a["long_description_md"]
    assert ("系列" if language == "zh" else "series") in a["speech_script"]
    assert a["statistics"][0] == dict(series_id="s0", series_name=tidy[1][0], count=3,
                                      min_y=1, max_y=3, mean_y=2, median_y=2, trend="increasing")
    html = a["aria_html"]
    assert "<script>" not in html and escape(state["metadata"]["title"]) in html
    figure = ElementTree.fromstring(html)
    assert figure.attrib["aria-describedby"] == figure.find("figcaption").attrib["id"]
    assert figure.find("table/caption") is not None
    assert len(figure.findall('.//th[@scope="row"]')) == 6
    assert len(figure.findall('.//th[@scope="col"]')) == 3
    check_r_syntax(out["r_code"])
    assert {"line": "geom_line", "scatter": "geom_point", "bar": "geom_col"}[kind] in out["r_code"]
    if kind != "bar":
        assert "scale_x_log10()" in out["r_code"] and "scale_y_log10()" in out["r_code"]
        assert "set_xscale('log')" in out["matplotlib_code"]
    script = ("import matplotlib.pyplot as plt\nplt.show = lambda: None\n"
              + out["matplotlib_code"] + "\nfig.canvas.draw()\n"
              + f"assert ax.get_title() == {state['metadata']['title']!r}\n")
    subprocess.run([sys.executable, "-I", "-c", script], cwd=tmp_path,
                   env={**os.environ, "MPLBACKEND": "Agg"}, timeout=60, check=True)
