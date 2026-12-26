"""Ordered scientific plots for both structured reports and notebook scripts."""

from pathlib import Path
import io
import math
import re
import sys
import threading
import unicodedata
import warnings

LOCK = threading.RLock()


def environment():
    root = Path(__file__).resolve().parent / "vendor/plot312"
    if (
        sys.version_info[:2] == (3, 12)
        and sys.platform == "win32"
        and root.is_dir()
        and str(root) not in sys.path
    ):
        sys.path.insert(0, str(root))
    import matplotlib

    return matplotlib.__version__


def label(s):
    s = str(s)
    if "$" in s:
        return s
    return re.sub(
        "[₀₁₂₃₄₅₆₇₈₉ᵢₒ₊₋ₜᵣₛₚ]+",
        lambda m: "$_{" + unicodedata.normalize("NFKC", m[0]) + "}$",
        s,
    )


def validate(points, spec):
    if len(points) < 1 or not all(math.isfinite(v) for p in points for v in p):
        raise ValueError("绘图数据缺失或非有限值")
    for i, key in enumerate(("log_x", "log_y")):
        if spec.get(key) and min(p[i] for p in points) <= 0:
            raise ValueError("对数轴数值必须大于零")
    rules = spec.get("constraints") or {}
    if rules.get("closed") and points[0] != points[-1]:
        raise ValueError("指定的闭合路径未闭合")
    jumps = [
        (a, 1 if d > b else -1)
        for (a, b), (c, d) in zip(points, points[1:])
        if a == c and b != d
    ]
    for x, sign in rules.get("jumps", []):
        if not any(
            math.isclose(a, float(x), abs_tol=1e-7) and s == int(sign) for a, s in jumps
        ):
            raise ValueError("门限或翻转方向与约束不符")
    if rules.get("levels") and any(
        not any(math.isclose(y, float(v), abs_tol=1e-6) for v in rules["levels"])
        for _, y in points
    ):
        raise ValueError("输出平台不符")
    return jumps


def draw(rows, spec, record=None):
    with LOCK, warnings.catch_warnings():
        environment()
        import numpy as np
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib import font_manager, rc_context

        fonts = {f.name for f in font_manager.fontManager.ttflist}
        family = next(
            (
                f
                for f in ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "SimSun"]
                if f in fonts
            ),
            "DejaVu Sans",
        )
        panels = spec.get("panels") or [spec]
        if len(panels) > 9:
            raise ValueError("最多九个子图")
        cols = min(2, len(panels))
        nr = math.ceil(len(panels) / cols)
        with rc_context(
            {
                "font.family": [family, "DejaVu Sans"],
                "font.size": 12,
                "axes.unicode_minus": False,
            }
        ):
            fig = Figure(figsize=(7.4, 3.7 * nr), dpi=210, layout="constrained")
            FigureCanvasAgg(fig)
            traces = []
            for idx, panel in enumerate(panels):
                ax = fig.add_subplot(nr, cols, idx + 1)
                if panel.get("title"):
                    ax.set_title(
                        label(panel["title"]), pad=36 if panel.get("series") else 6
                    )
                if panel.get("mode") == "flow":
                    nodes = panel["nodes"]
                    ax.axis("off")
                    for i, n in enumerate(nodes):
                        xy = (n["x"], n["y"])
                        ax.text(
                            *xy,
                            n["text"],
                            ha="center",
                            va="center",
                            bbox=dict(boxstyle="round", fc="white"),
                        )
                    for a, b in panel["edges"]:
                        ax.annotate(
                            "",
                            (nodes[b]["x"], nodes[b]["y"]),
                            (nodes[a]["x"], nodes[a]["y"]),
                            arrowprops=dict(arrowstyle="->", shrinkA=20, shrinkB=20),
                        )
                    continue
                for j, series in enumerate(panel.get("series") or [{}]):
                    s = {**panel, **series}
                    i, k = s.get("x", 0), s.get("y", 1)
                    src = s.get("points")
                    if src is None:
                        if not rows:
                            raise ValueError("曲线缺少数据源")
                        src = [(r[i], r[k]) for r in rows[1:]]
                    points = [(float(x), float(y)) for x, y in src]
                    mode = s.get("mode", "line")
                    if (
                        s.get("sort_x")
                        and mode in ("line", "scatter")
                        and len({x for x, y in points}) == len(points)
                    ):
                        points.sort()
                    jumps = validate(points, s)
                    x, y = zip(*points)
                    name = label(s.get("name", ""))
                    color = "C" + str(j % 10)
                    (line,) = ax.plot(
                        x,
                        y,
                        label=name or None,
                        color=color,
                        ls="none"
                        if mode == "scatter"
                        else ["-", "--", "-.", ":"][j % 4],
                        marker="os^D"[j % 4]
                        if mode == "scatter" or len(points) < 22 and not jumps
                        else "",
                        ms=4,
                        drawstyle="steps-post"
                        if mode in ("logic", "step")
                        else "default",
                    )
                    if list(zip(line.get_xdata(), line.get_ydata())) != points:
                        raise ValueError("绘图顺序异常")
                    if s.get("yerr") is not None:
                        ax.errorbar(
                            x, y, yerr=s["yerr"], fmt="none", capsize=3, color=color
                        )
                    if s.get("fit"):
                        deg = int(s["fit"])
                        xx = np.linspace(min(x), max(x), 200)
                        if not 1 <= deg < min(len(set(x)), 10):
                            raise ValueError("拟合阶数无效")
                        ax.plot(
                            xx,
                            np.polyval(np.polyfit(x, y, deg), xx),
                            "--",
                            label=name + "拟合",
                        )
                    if s.get(
                        "arrows",
                        mode == "hysteresis" or "滞回" in spec.get("caption", ""),
                    ):
                        for (a, b), (c, d) in zip(points, points[1:]):
                            if a == c and b == d:
                                continue
                            ax.annotate(
                                "",
                                ((a + c) / 2, (b + d) / 2),
                                (a * 0.62 + c * 0.38, b * 0.62 + d * 0.38),
                                arrowprops=dict(
                                    arrowstyle="-|>", color=color, mutation_scale=15
                                ),
                            )
                    traces.append(
                        dict(points=points, jumps=jumps, mode=mode, name=name)
                    )
                for a in panel.get("annotations", []):
                    ax.annotate(
                        label(a["text"]),
                        (a["x"], a["y"]),
                        xytext=(4, 6),
                        textcoords="offset points",
                    )
                ax.set_xlabel(
                    label(panel.get("xlabel") or (rows[0][i] if rows else "x"))
                )
                ax.set_ylabel(
                    label(panel.get("ylabel") or (rows[0][k] if rows else "y"))
                )
                if panel.get("log_x"):
                    ax.set_xscale("log")
                if panel.get("log_y"):
                    ax.set_yscale("log")
                if ax.get_legend_handles_labels()[1]:
                    ax.legend(
                        loc="lower center",
                        bbox_to_anchor=(0.5, 1.02),
                        ncol=min(2, len(ax.get_legend_handles_labels()[1])),
                        fontsize=10,
                    )
                ax.margins(0.09, 0.18)
                ax.grid(alpha=0.24)
            buf = io.BytesIO()
            warnings.filterwarnings("error", message="Glyph .* missing.*")
            fig.savefig(buf, format="png", bbox_inches="tight")
            buf.seek(0)
            if record is not None:
                record.append(
                    dict(
                        caption=spec.get("caption"), traces=traces, engine="Matplotlib"
                    )
                )
            return buf
