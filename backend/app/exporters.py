"""Tabular, reproducible plotting and accessible representations of one state."""
import csv
import io
import json
from html import escape
from statistics import fmean, median

from .calibration import compute_calibration_metrics
from .schemas import (Accessibility, ChartProjectState, ExtractedPoint, ExtractedSeries,
                      SeriesStatistics)


def export_csv(state: ChartProjectState) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["series", "label", "x", "y", "px", "py"])
    for s in state.series:
        writer.writerows((s.name, p.label, p.x, p.y, p.px, p.py) for p in s.points)
    return output.getvalue()


def _category(p: ExtractedPoint) -> str:
    return p.label or f"{p.x:g}"


def _categories(state: ChartProjectState) -> list[str]:
    points = sorted((p for s in state.series for p in s.points), key=lambda p: p.x)
    return list(dict.fromkeys(map(_category, points)))


def export_csv_wide(state: ChartProjectState) -> str:
    categorical = state.calibration.x_is_categorical
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["label" if categorical else "x", *(s.name for s in state.series)])
    # Preserve multiple observations at a shared x, e.g. vertical scatter groups.
    groups: dict[float | str, list[list[float]]] = {}
    for i, s in enumerate(state.series):
        for p in s.points:
            key = _category(p) if categorical else round(p.x, 6)
            if key not in groups:
                groups[key] = [[] for _ in state.series]
            groups[key][i].append(p.y)
    for key in (_categories(state) if categorical else sorted(groups)):
        cols = groups[key]
        for row in range(max(map(len, cols))):
            writer.writerow([key, *(col[row] if row < len(col) else "" for col in cols)])
    return output.getvalue()


def export_matplotlib(state: ChartProjectState) -> str:
    meta, c = state.metadata, state.calibration
    code = ["import matplotlib.pyplot as plt", "", "plt.rcParams['text.parse_math'] = False",
            "fig, ax = plt.subplots(figsize=(9, 5))",
            "ax.set_axisbelow(True)", "ax.grid(True, alpha=0.25)"]
    categories = _categories(state) if c.x_is_categorical else []
    indices = {name: i for i, name in enumerate(categories)}
    n = max(1, len(state.series))
    for i, s in enumerate(state.series):
        x = [indices[_category(p)] if c.x_is_categorical else p.x for p in s.points]
        y = [p.y for p in s.points]
        style = f"label={s.name!r}, color={s.color_hex!r}"
        if meta.chart_type == "bar":
            width = 0.8 / n
            positions = [v + (i - (n-1)/2)*width for v in x]
            code.append(f"ax.bar({positions!r}, {y!r}, width={width!r}, {style})")
        else:
            method = "plot" if meta.chart_type == "line" else "scatter"
            code.append(f"ax.{method}({x!r}, {y!r}, {style})")
    if c.x_is_categorical:
        code.append(f"ax.set_xticks(range({len(categories)}), {categories!r})")
    elif c.x_scale == "log10":
        code.append("ax.set_xscale('log')")
    if c.y_scale == "log10":
        code.append("ax.set_yscale('log')")
    code.extend([f"ax.set_title({meta.title!r})", f"ax.set_xlabel({meta.x_label!r})",
                 f"ax.set_ylabel({meta.y_label!r})"])
    if state.series:
        code.append("ax.legend()")
    return "\n".join([*code, "fig.tight_layout()", "plt.show()", ""])


def _r(value: str) -> str:
    # R does not allow NUL inside character strings.
    return json.dumps(value.replace("\x00", "\ufffd"), ensure_ascii=False)


def _vector(values: list[str], empty: str = "character(0)") -> str:
    return "c(" + ", ".join(values) + ")" if values else empty


def export_r_ggplot2(state: ChartProjectState) -> str:
    meta, c = state.metadata, state.calibration
    rows = [(i, p) for i, s in enumerate(state.series, 1) for p in s.points]
    names = _vector([_r(s.name) for s in state.series])
    colors = _vector([_r(s.color_hex) for s in state.series])
    ids = _vector([str(i) for i, _ in rows], "integer(0)")
    xs = _vector([_r(_category(p)) if c.x_is_categorical else repr(p.x) for _, p in rows],
                 "character(0)" if c.x_is_categorical else "numeric(0)")
    ys = _vector([repr(p.y) for _, p in rows], "numeric(0)")
    if c.x_is_categorical:
        levels = _vector([_r(name) for name in _categories(state)])
        xs = f"factor({xs}, levels = {levels})"
    code = ["library(ggplot2)", f"df <- data.frame(x = {xs}, y = {ys},",
            f"                 series = factor({ids}, levels = seq_len({len(state.series)})))"]
    aesthetic = "fill" if meta.chart_type == "bar" else "colour"
    geom = {"line": "geom_line()", "scatter": "geom_point(size = 3)",
            "bar": 'geom_col(position = "dodge")'}[meta.chart_type]
    layers = [f"ggplot(df, aes(x = x, y = y, group = series, {aesthetic} = series))", geom,
              f"scale_{aesthetic}_manual(values = {colors}, labels = {names}, drop = FALSE)"]
    if not c.x_is_categorical and c.x_scale == "log10":
        layers.append("scale_x_log10()")
    if c.y_scale == "log10":
        layers.append("scale_y_log10()")
    layers.extend([f"labs(title = {_r(meta.title)}, x = {_r(meta.x_label)}, "
                   f"y = {_r(meta.y_label)}, {aesthetic} = NULL)", "theme_minimal()"])
    return "\n".join([*code, "p <- " + " +\n  ".join(layers), "print(p)", ""])


def _statistics(s: ExtractedSeries) -> SeriesStatistics:
    ys = [p.y for p in sorted(s.points, key=lambda p: p.x)]
    up = any(a < b for a, b in zip(ys, ys[1:]))
    down = any(a > b for a, b in zip(ys, ys[1:]))
    if up and down:
        trend = "fluctuating"
    elif up:
        trend = "increasing"
    elif down:
        trend = "decreasing"
    else:
        trend = "stable"
    return SeriesStatistics(series_id=s.id, series_name=s.name, count=len(ys),
                            min_y=min(ys, default=None), max_y=max(ys, default=None),
                            mean_y=fmean(ys) if ys else None,
                            median_y=median(ys) if ys else None, trend=trend)


def _precision(error: float | None, scale: str, zh: bool) -> str:
    if error is None:
        return "分类" if zh else "categorical"
    if scale == "log10":
        return f"±{error:.3%}" + ("（对数，相对误差）" if zh else " (log10, relative)")
    return f"±{error:.4g}" + ("（线性）" if zh else " (linear)")


def _table(state: ChartProjectState, title: str, summary: str) -> str:
    zh = state.language == "zh"
    m = state.metadata
    headings = ["系列" if zh else "Series", m.x_label or "X", m.y_label or "Y"]
    parts = [f'<figure lang="{state.language}" aria-describedby="chart-summary">',
             f'<figcaption id="chart-summary">{escape(summary)}</figcaption>',
             f"<table><caption>{escape(title)}</caption><thead><tr>"]
    parts.extend(f'<th scope="col">{escape(h)}</th>' for h in headings)
    parts.append("</tr></thead><tbody>")
    for s in state.series:
        for p in s.points:
            x = p.label or f"{p.x:.8g}"
            parts.append(f'<tr><th scope="row">{escape(s.name)}</th>'
                         f'<td>{escape(x)}</td><td>{p.y:.8g}</td></tr>')
    return "".join([*parts, "</tbody></table></figure>"])


def export_accessibility(state: ChartProjectState) -> Accessibility:
    zh = state.language == "zh"
    m, c = state.metadata, state.calibration
    metrics = compute_calibration_metrics(c)
    stats = [_statistics(s) for s in state.series]
    active = [s for s in stats if s.count]
    title = m.title or ("未命名图表" if zh else "Untitled chart")
    x, y = m.x_label or "X", m.y_label or "Y"
    chart = {"line": ("折线图", "Line chart"), "bar": ("柱状图", "Bar chart"),
             "scatter": ("散点图", "Scatter plot")}[m.chart_type][0 if zh else 1]
    xp = _precision(metrics.estimated_error_x, c.x_scale, zh)
    yp = _precision(metrics.estimated_error_y, c.y_scale, zh)
    n = len(stats)
    if zh:
        headings = ["概览", "坐标轴与校准精度", "各系列结果与趋势", "系列对比"]
        overview = f"{title}。{chart}，共 {n} 个系列。横轴为{x}，纵轴为{y}。"
        precision = f"按 ±0.5 像素估计的量化误差为横轴 {xp}，纵轴 {yp}。"
        comparison = "至少需要两个有数据的系列才能比较。"
    else:
        headings = ["Overview", "Axes & Calibration Precision", "Per-Series Findings & Trends",
                    "Cross-Series Comparison"]
        overview = f"{title}. {chart} with {n} series. Horizontal axis: {x}. Vertical axis: {y}."
        precision = f"Quantization at ±0.5 px gives an X error of {xp} and a Y error of {yp}."
        comparison = "Comparison requires two series with data."
    trends = {"increasing": "上升", "decreasing": "下降", "stable": "平稳", "fluctuating": "波动"}
    findings = []
    for s in stats:
        name = s.series_name
        if not s.count:
            findings.append(f"{name} 暂无数据。" if zh else f"{name} has no observations.")
        elif zh:
            findings.append(f"{name} 有 {s.count} 个点，趋势{trends[s.trend]}。"
                            f"最小值 {s.min_y:.5g}，最大值 {s.max_y:.5g}，"
                            f"均值 {s.mean_y:.5g}，中位数 {s.median_y:.5g}。")
        else:
            article = "an" if s.trend == "increasing" else "a"
            findings.append(f"{name} has {s.count} points with {article} {s.trend} trend. "
                            f"Values range from {s.min_y:.5g} to {s.max_y:.5g}, "
                            f"with mean {s.mean_y:.5g} and median {s.median_y:.5g}.")
    if len(active) >= 2:
        ranked = sorted(active, key=lambda s: s.mean_y)
        lo, hi = ranked[0], ranked[-1]
        diff = hi.mean_y - lo.mean_y
        if diff == 0:
            comparison = "各系列均值相同。" if zh else "All series have the same mean."
        elif zh:
            comparison = f"{hi.series_name} 的均值最高，比最低的 {lo.series_name} 高 {diff:.5g}。"
        else:
            comparison = (f"{hi.series_name} has the highest mean, {diff:.5g} above "
                          f"{lo.series_name}, which has the lowest.")
    if not findings:
        findings.append("暂无数据。" if zh else "No observations.")
    sections = [overview, precision, "\n".join("- " + s for s in findings), comparison]
    markdown = "\n\n".join(f"## {h}\n\n{body}" for h, body in zip(headings, sections))
    speech = " ".join([overview, *findings, comparison])
    alt = overview if len(overview) <= 150 else overview[:149] + "…"
    return Accessibility(short_alt=alt, long_description_md=markdown,
                         aria_html=_table(state, title, speech), speech_script=speech,
                         statistics=stats)
