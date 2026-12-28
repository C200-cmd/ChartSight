"""Stage 2. Recover coordinates from color masks in plot-local pixels."""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .calibration import compute_calibration_metrics, pixel_to_data
from .schemas import (ExtractedPoint, ExtractedSeries, ExtractRequest, ExtractResponse,
                      SampleColorResponse)
from .vision import Foreground, components, hex_rgb, read_rgb, runs


def sample_pixel_color(image_path: Path, px: float, py: float,
                       radius: int = 2) -> SampleColorResponse:
    with Image.open(image_path) as image:
        w, h = image.size
        x, y = min(w-1, max(0, round(px))), min(h-1, max(0, round(py)))
        region = image.crop((max(0, x-radius), max(0, y-radius),
                             min(w, x+radius+1), min(h, y+radius+1)))
        rgb = np.median(np.asarray(region), axis=(0, 1)).astype(np.uint8)
    return SampleColorResponse(color_hex=hex_rgb(rgb), rgb=rgb.tolist())


def _point(req: ExtractRequest, series: ExtractedSeries, x: float, y: float,
           confidence: float, group: int | None = None) -> ExtractedPoint:
    px, py = float(x + req.plot_box.x), float(y + req.plot_box.y)
    dx, dy = pixel_to_data(px, py, req.calibration)
    label = None
    if group is not None:
        dx = group
        label = req.category_labels[group] if group < len(req.category_labels) else ""
        label = label or f"Category {group+1}"
    return ExtractedPoint(id=f"{series.id}-pt-{len(series.points)+1}", px=px, py=py,
                          x=dx, y=dy, label=label, confidence=confidence)


def _baseline(req: ExtractRequest, column: float) -> float:
    box, c = req.plot_box, req.calibration
    a, b = c.y1, c.y2
    dx, dy = b.px-a.px, b.py-a.py
    if c.y_scale == "linear" and abs(dy) > 1e-6:
        t = -a.value / (b.value-a.value)
        y = a.py + (t*(dx*dx+dy*dy) - (box.x+column-a.px)*dx)/dy
        if box.y <= y <= box.bottom:
            return y - box.y
    return box.height


def extract_bar(req: ExtractRequest, series: list[ExtractedSeries], fg: Foreground) -> None:
    bars = []
    for i, spec in enumerate(req.series_specs):
        mask = fg.mask(spec.color_hex, spec.tolerance)
        _, stats, _ = components(mask)
        for x, y, w, h, area in stats:
            if area < req.options.min_blob_area or min(w, h) < 2 or area < 0.65*w*h:
                continue
            center = x + (w-1)/2
            base = _baseline(req, center)
            limit = max(4, req.plot_box.height * 0.035)
            if min(abs(y+h-base), abs(y+h-req.plot_box.height)) > limit:
                continue
            bars.append((center, i, float(y), int(w)))
    if not bars:
        return
    # When each series covers all categories, order determines the group
    # even for thin bars separated by more than one bar width.
    count = len(req.category_labels)
    per_series = [[] for _ in series]
    for center, i, top, _ in sorted(bars):
        per_series[i].append((center, top))
    if count and all(len(items) == count for items in per_series):
        for target, items in zip(series, per_series):
            for group, (center, top) in enumerate(items):
                target.points.append(_point(req, target, center, top, 0.95, group))
        return
    # Otherwise use spacing to cluster adjacent bars. Repeated series
    # always start a new group, even if the category gap is narrow.
    gap = 1.65 * float(np.median([w for _, _, _, w in bars]))
    group, last, seen = -1, -float("inf"), set()
    for center, i, top, width in sorted(bars):
        if center - last > gap or i in seen:
            group += 1
            seen.clear()
        seen.add(i)
        last = center
        target = series[i]
        target.points.append(_point(req, target, center, top, 0.95, group))


def extract_line(req: ExtractRequest, series: ExtractedSeries, mask: np.ndarray) -> None:
    labels, stats, _ = components(mask)
    keep = np.zeros(len(stats)+1, bool)
    for i, (_, _, w, h, area) in enumerate(stats, 1):
        keep[i] = area >= 5 and (w >= max(3, mask.shape[1]*0.01) or h > 2*w)
    clean = keep[labels]
    # Follow the nearest vertical run first, then sample the tracked path.
    # A short gap at an occlusion can be interpolated without jumping traces.
    cols, rows = [], []
    previous = None
    for x in np.flatnonzero(clean.any(axis=0)):
        spans = runs(clean[:, x])
        if previous is None:
            a, b = max(spans, key=lambda s: s[1]-s[0])
        else:
            a, b = min(spans, key=lambda s: abs((s[0]+s[1]-1)/2 - previous))
        previous = (a+b-1)/2
        cols.append(x)
        rows.append(previous)
    if len(cols) < 2:
        return
    for x in np.linspace(cols[0], cols[-1], req.options.num_samples):
        i = int(np.searchsorted(cols, x))
        if i and cols[i]-cols[i-1] > max(12, mask.shape[1]*0.06) and cols[i] != x:
            continue
        y = np.interp(x, cols, rows)
        confidence = 0.93 if abs(cols[i]-x) <= 1 else 0.68
        series.points.append(_point(req, series, x, y, confidence))


def _peaks(blob: np.ndarray) -> list[tuple[float, float]]:
    dist = cv2.distanceTransform(np.pad(blob.astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    radius = float(dist.max())
    if radius < 2:
        return []
    size = max(3, 2 * int(radius * 0.6) + 1)
    peaks = (dist == cv2.dilate(dist, np.ones((size, size), np.uint8))) & (dist > radius*0.72)
    _, _, centers = components(peaks)
    result = []
    for x, y in centers:
        if all(np.hypot(x-u, y-v) > radius for u, v in result):
            result.append((x, y))
    return result


def extract_scatter(req: ExtractRequest, series: ExtractedSeries, mask: np.ndarray) -> None:
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    clean = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    labels, stats, centers = components(clean)
    minimum = req.options.min_blob_area
    maximum = max(minimum, mask.size * 0.025)
    areas = [a for *_, a in stats if minimum <= a <= maximum]
    if not areas:
        return
    typical = float(np.median(areas))
    points = []
    for i, ((x, y, w, h, area), (cx, cy)) in enumerate(zip(stats, centers), 1):
        if not minimum <= area <= maximum:
            continue
        if area > typical*1.45 or max(w, h) > 1.45*min(w, h):
            peaks = _peaks(labels[y:y+h, x:x+w] == i)
            if len(peaks) > 1 and area/len(peaks) >= minimum:
                points.extend((x+u, y+v, 0.8) for u, v in peaks)
                continue
        if max(w, h) < 3*min(w, h):
            points.append((cx, cy, 0.96))
    for x, y, confidence in sorted(points):
        series.points.append(_point(req, series, x, y, confidence))


def extract(image_path: Path, req: ExtractRequest) -> ExtractResponse:
    metrics = compute_calibration_metrics(req.calibration)
    fg = Foreground(read_rgb(image_path), req.plot_box)
    series = [ExtractedSeries(id=s.id, name=s.name, color_hex=s.color_hex, points=[])
              for s in req.series_specs]
    if req.chart_type == "bar":
        extract_bar(req, series, fg)
    else:
        routine = extract_line if req.chart_type == "line" else extract_scatter
        for target, spec in zip(series, req.series_specs):
            routine(req, target, fg.mask(spec.color_hex, spec.tolerance))
    warnings = [f"No {req.chart_type} data detected for {s.name}. Check color and plot bounds."
                for s in series if not s.points]
    if not series:
        warnings.append("Select at least one series color.")
    return ExtractResponse(image_id=req.image_id, metrics=metrics, series=series, warnings=warnings)