"""Publication figures and the source observations used to draw them."""
from functools import lru_cache
from io import BytesIO
from math import exp
from threading import Lock

import matplotlib

matplotlib.use("Agg")
from matplotlib.figure import Figure

from .schemas import Demo

_RENDER = Lock()
_CATEGORIES = ("ResNet", "ViT", "VLM-Zero", "ChartSight")
_STYLES = {
    "demo_line": ("Model Convergence vs Epoch", "Epoch", "Accuracy (%)",
                  ("#2563EB", "#DC2626")),
    "demo_bar": ("Benchmark F1-Score by Method", "Method", "F1 Score (%)",
                 ("#0D9488", "#EA580C")),
    "demo_scatter": ("Latency vs Precision Trade-off", "Latency (ms)", "Precision (%)",
                     ("#7C3AED", "#16A34A")),
}


def list_demos() -> list[Demo]:
    return [
        Demo(id="demo_line", name="双折线实验收敛曲线 (Line)", chart_type="line",
             description="模拟顶会论文训练收敛对比折线图（含精确真值校验）"),
        Demo(id="demo_bar", name="多模型消融柱状图 (Bar)", chart_type="bar",
             description="模拟论文分组柱状对比图（含多系列与类别标签）"),
        Demo(id="demo_scatter", name="特征相关性散点图 (Scatter)", chart_type="scatter",
             description="模拟实验双组散点分布图（含像素级质心反推）"),
    ]


def get_demo_ground_truth(demo_id: str) -> dict[str, list[tuple[float, float]]]:
    """Return ordered (x, y) pairs by legend name. Bar x is the zero-based group."""
    if demo_id == "demo_line":
        return {
            "Ours (Hybrid-CV)": [(i, 96 - 44 * exp(-i / 25)) for i in range(101)],
            "Baseline (VLM-Only)": [(i, 87 - 42 * exp(-i / 36)) for i in range(101)],
        }
    if demo_id == "demo_bar":
        return {"Clean": list(enumerate([76, 84, 69, 95])),
                "Noisy": list(enumerate([58, 68, 51, 86]))}
    if demo_id == "demo_scatter":
        return {
            "Group A": [(15, 62), (21, 69), (29, 72), (35, 79), (42, 76),
                        (48, 85), (59, 87), (65, 92), (74, 90), (84, 96)],
            "Group B": [(17, 55), (26, 61), (32, 65), (39, 63), (46, 70),
                        (55, 73), (61, 79), (69, 77), (78, 83), (86, 86)],
        }
    raise ValueError("Unknown demo")


@lru_cache(maxsize=3)
def generate_demo_png_bytes(demo_id: str) -> bytes:
    data = get_demo_ground_truth(demo_id)
    title, xlabel, ylabel, colors = _STYLES[demo_id]
    with _RENDER:
        fig = Figure(figsize=(9, 6), dpi=180, facecolor="white")
        ax = fig.add_axes((0.12, 0.16, 0.83, 0.64))
        ink = "#172338"
        fig.text(0.535, 0.94, title, ha="center", va="center", fontsize=18,
                 color=ink, weight="bold")
        ax.set_axisbelow(True)
        ax.grid(axis="y" if demo_id == "demo_bar" else "both", color="#DDE3EC", lw=0.75)
        for spine in ax.spines.values():
            spine.set(color=ink, linewidth=1)
        if demo_id == "demo_line":
            ax.set(xlim=(0, 100), ylim=(40, 100), xticks=range(0, 101, 20),
                   yticks=range(40, 101, 10))
        elif demo_id == "demo_bar":
            ax.set(xlim=(-0.5, 3.5), ylim=(0, 100), yticks=range(0, 101, 20))
            ax.set_xticks(range(4), _CATEGORIES)
        else:
            ax.set(xlim=(10, 90), ylim=(50, 100), xticks=range(10, 91, 10),
                   yticks=range(50, 101, 10))
        for i, ((name, points), color) in enumerate(zip(data.items(), colors)):
            x, y = zip(*points)
            if demo_id == "demo_line":
                ax.plot(x, y, label=name, color=color, lw=2.6)
            elif demo_id == "demo_bar":
                ax.bar([v + (i - 0.5) * 0.36 for v in x], y, width=0.33,
                       label=name, color=color)
            else:
                ax.scatter(x, y, label=name, color=color, s=95, edgecolors="none")
        ax.tick_params(colors=ink, labelsize=12, pad=6, length=4)
        ax.set_xlabel(xlabel, color=ink, fontsize=13, labelpad=10)
        ax.set_ylabel(ylabel, color=ink, fontsize=13, labelpad=10)
        ax.legend(loc="center", bbox_to_anchor=(0.5, 1.095), ncol=2,
                  fontsize=12, frameon=False, labelcolor=ink)
        stream = BytesIO()
        fig.savefig(stream, format="png", dpi=180)
        return stream.getvalue()