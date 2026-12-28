"""Stage 2. Recover coordinates from color masks in plot-local pixels."""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .calibration import compute_calibration_metrics, pixel_to_data, project_bounds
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


def _cap(ink: np.ndarray, marker: np.ndarray, cx: float, cy: float,
         direction: int, bar: bool) -> float | None:
    """Follow a straight stem from the observation out to a centered, isolated T."""
    h, w = ink.shape
    x, y = round(cx), round(cy)
    radius = min(48, max(8, w//10))
    left, right = max(0, x-radius), min(w, x+radius+1)
    rows = np.arange(y+direction, -1 if direction < 0 else h, direction)
    if len(rows) < 5:
        return None
    for dx in (0, -1, 1, -2, 2):
        col = x + dx
        if not left < col < right-1:
            continue
        spine = ink[rows, col]
        # A scatter marker or line can cover the central part of the stem.
        if not bar:
            spine |= marker[rows, col]
        # A softened bar edge may hide the very first pixel. Never bridge
        # a break within the stem, or count the missing pixel as evidence.
        join = int(bar and not spine[0])
        stop = np.flatnonzero(~spine[join:])
        if not len(stop) or stop[0] < 4:
            continue
        end = join + int(stop[0])
        tip = int(rows[end-1])
        if tip <= 2 or tip >= h-3 or not ink[tip, col]:
            continue
        # Measure contiguous horizontal ink through this column, from cap inward.
        patch = ink[rows[join:end][::-1], left:right]
        blank = ~patch
        a = col - np.argmax(blank[:, :col-left+1][:, ::-1], axis=1) + 1
        b = col + np.argmax(blank[:, col-left:], axis=1) - 1
        widths = b - a + 1
        centered = np.abs((a+b)*0.5 - cx) <= 2
        cap_width = int(widths[0])
        if not centered[0] or cap_width < 5 or cap_width > 2*radius-2:
            continue
        # A run reaching either edge of the patch (e.g. a gridline) has no
        # bounding blank on that side. Its width is invalid.
        bounded = (a <= col) & (b >= col)
        caps = centered & bounded & (widths >= max(5, cap_width*0.7))
        breaks = np.flatnonzero(~caps)
        if not len(breaks):
            continue
        depth = int(breaks[0])
        if depth < 1 or depth > min(8, cap_width/2):
            continue
        narrow = centered & bounded & (widths <= min(7, cap_width-4))
        breaks = np.flatnonzero(~narrow[depth:])
        stem = int(breaks[0]) if len(breaks) else len(patch)-depth
        if stem < 3 or (bar and stem+depth != len(patch)):
            continue
        if not bar and not marker[rows[:end-depth-stem], col].all():
            continue
        # No adjacent letters, or ink continuing through the outer cap edge.
        if ink[tip+direction, a[0]:b[0]+1].any():
            continue
        neighborhood = patch[depth:depth+stem, a[0]-left:b[0]-left+1]
        if neighborhood.sum() > widths[depth:depth+stem].sum() + 2:
            continue
        return tip - direction*(depth-1)/2
    return None


def _detect_vertical_error_bar(neutral: np.ndarray, mask: np.ndarray, cx: float, cy: float,
                               bar: bool = True, downward: bool = False) -> tuple[float | None, float | None]:
    """Return local (lower, upper) pixel bounds. Never infer an occluded cap."""
    outward = 1 if downward else -1
    for ink in (neutral, mask):
        outer = _cap(ink, mask, cx, cy, outward, bar)
        if outer is not None:
            inner = _cap(ink, mask, cx, cy, -outward, bar)
            return (outer, inner) if downward else (inner, outer)
    return None, None


def _measure_errors(req: ExtractRequest, series: ExtractedSeries, fg: Foreground,
                    mask: np.ndarray) -> None:
    box = req.plot_box
    # Separate a dark stem from a lighter gray bar or marker. For matching
    # ink the second pass can still observe the cap outside the filled area.
    bar = req.chart_type == "bar"
    neutral = fg.whisker_ink if bar else fg.neutral & ~mask
    for point in series.points:
        cx, cy = point.px-box.x, point.py-box.y
        downward = bar and cy > _baseline(req, cx)
        low, high = _detect_vertical_error_bar(neutral, mask, cx, cy, bar, downward)
        if high is not None or low is not None:
            point.py_err_high = None if high is None else box.y + high
            point.py_err_low = None if low is None else box.y + low
            project_bounds(point, req.calibration)


def extract_bar(req: ExtractRequest, series: list[ExtractedSeries], fg: Foreground) -> None:
    bars = []
    for i, spec in enumerate(req.series_specs):
        mask = fg.mask(spec.color_hex, spec.tolerance)
        _, stats, _ = components(mask)
        for x, y, w, h, area in stats:
            if area < req.options.min_blob_area or min(w, h) < 2:
                continue
            center = x + (w-1)/2
            base = _baseline(req, center)
            limit = max(4, req.plot_box.height * 0.035)
            internal = base < req.plot_box.height - limit
            if abs(y+h-base) > limit and not (internal and abs(y-base) <= limit):
                continue
            # A matching-color whisker can be attached to the bar. Its narrow
            # stem and isolated cap must not define the top of the filled body.
            coverage = mask[y:y+h, x:x+w].sum(axis=1) / w
            # A contrasting interior cap can temporarily occlude most of
            # the center. Track the remaining sides through that interruption.
            body = max(runs(coverage >= 0.25, gap=1), key=lambda r: r[1]-r[0], default=None)
            if body is None or body[1]-body[0] < 2:
                continue
            dense = np.flatnonzero(coverage[body[0]:body[1]] >= 0.65)
            if len(dense) < max(2, (body[1]-body[0])*0.6):
                continue
            top, bottom = y+body[0]+dense[[0, -1]]
            downward = internal and abs(top-base) < abs(bottom+1-base)
            if abs((top if downward else bottom+1)-base) <= limit:
                bars.append((center, i, float(bottom if downward else top), int(w)))
    if not bars:
        return
    # When each series covers all categories, order determines the group
    # even for thin bars separated by more than one bar width.
    count = len(req.category_labels)
    per_series = [[] for _ in series]
    for center, i, edge, _ in sorted(bars):
        per_series[i].append((center, edge))
    if count and all(len(items) == count for items in per_series):
        for target, items in zip(series, per_series):
            for group, (center, edge) in enumerate(items):
                target.points.append(_point(req, target, center, edge, 0.95, group))
        return
    # Otherwise use spacing to cluster adjacent bars. Repeated series
    # always start a new group, even if the category gap is narrow.
    gap = 1.65 * float(np.median([w for _, _, _, w in bars]))
    group, last, seen = -1, -float("inf"), set()
    for center, i, edge, width in sorted(bars):
        if center - last > gap or i in seen:
            group += 1
            seen.clear()
        seen.add(i)
        last = center
        target = series[i]
        target.points.append(_point(req, target, center, edge, 0.95, group))


def _line_samples(cols: np.ndarray, rows: np.ndarray, count: int, gap_limit: float,
                  fg: Foreground | None, mask: np.ndarray) -> np.ndarray:
    """Keep uniform samples, snapping to a verified stem within its sampling bin."""
    samples, step = np.linspace(cols[0], cols[-1], count, retstep=True)
    if fg is None:
        return samples
    # Use the trace for the observation and the vertical run for its x.
    # The marker may hide several pixels of a differently colored stem.
    candidates = {}
    for ink, length in ((fg.neutral & ~mask, 5), (mask, 9)):
        vertical = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_OPEN,
                                    np.ones((length, 1), np.uint8))
        _, stats, _ = components(vertical)
        for x, top, width, h, _ in stats:
            if width > 8 or h < 5:
                continue
            cx = x + (width-1)/2
            if not cols[0] <= cx <= cols[-1]:
                continue
            j = np.searchsorted(cols, cx)
            if j and cols[j]-cols[j-1] > gap_limit+1 and cols[j] != cx:
                continue
            y = np.interp(cx, cols, rows)
            if top > y-3 or top+h < y-24:
                continue
            i = round((cx-cols[0])/step)
            if i in candidates and abs(candidates[i]-samples[i]) <= abs(cx-samples[i]):
                continue
            if _cap(ink, mask, cx, y, -1, False) is not None:
                candidates[i] = cx
    for i, cx in candidates.items():
        samples[i] = cx
    return samples


def extract_line(req: ExtractRequest, series: ExtractedSeries, mask: np.ndarray,
                 fg: Foreground | None = None) -> None:
    labels, stats, _ = components(mask)
    keep = np.zeros(len(stats)+1, bool)
    bridge = req.options.bridge_dashed_gaps
    gap_limit = max(24, mask.shape[1]*0.08) if bridge else 1
    for i, (_, _, w, h, area) in enumerate(stats, 1):
        keep[i] = area >= 3 if bridge else area >= 5 and (w >= 3 or h > 2*w)
    clean = keep[labels]
    # Follow the nearest vertical run first, then sample the tracked path.
    # A short gap at an occlusion can be interpolated without jumping traces.
    cols, rows = [], []
    slopes, thickness = [], []
    for x in np.flatnonzero(clean.any(axis=0)):
        spans = runs(clean[:, x])
        if not cols or x-cols[-1] > gap_limit+1:
            slopes.clear()
            thickness.clear()
            segment_start = len(cols)
            a, b = max(spans, key=lambda s: s[1]-s[0])
            y = (a+b-1)/2
        else:
            distance = x-cols[-1]
            slope = float(np.median(slopes[-9:])) if slopes else 0
            predicted = rows[-1] + slope*distance
            a, b = min(spans, key=lambda s: max(s[0]-predicted, predicted-s[1]+1, 0))
            y = (a+b-1)/2
            if (b-a >= 12 and abs(y-predicted) > 3 and b-a > 2*np.median(thickness[-12:])
                    and a <= predicted < b):
                # A near-vertical attachment can bias the midpoint far from
                # the curve. Continue through its ink at the local slope.
                y = predicted
            separation = max(a-predicted, predicted-b+1, 0)
            if separation > max(6, thickness[-1], 0.55*distance + 3):
                continue
            j = max(segment_start, len(cols)-5)
            slopes.append((y - rows[j]) / (x-cols[j]))
        thickness.append(b-a)
        cols.append(x)
        rows.append(y)
    if len(cols) < 2:
        return
    cols, rows = np.asarray(cols), np.asarray(rows)
    samples = _line_samples(cols, rows, req.options.num_samples, gap_limit,
                            fg if req.options.extract_error_bars else None, mask.astype(bool))
    for x in samples:
        i = int(np.searchsorted(cols, x))
        if i and cols[i]-cols[i-1] > gap_limit+1 and cols[i] != x:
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
            if peaks and area/len(peaks) >= minimum:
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
    for target, spec in zip(series, req.series_specs):
        mask = fg.mask(spec.color_hex, spec.tolerance)
        if req.chart_type == "line":
            extract_line(req, target, mask, fg)
        elif req.chart_type == "scatter":
            extract_scatter(req, target, mask)
        if req.options.extract_error_bars:
            _measure_errors(req, target, fg, mask.astype(bool))
    warnings = [f"No {req.chart_type} data detected for {s.name}. Check color and plot bounds."
                for s in series if not s.points]
    if not series:
        warnings.append("Select at least one series color.")
    return ExtractResponse(image_id=req.image_id, metrics=metrics, series=series, warnings=warnings)
