"""Readable synchronous samples, with separate sources for theory and runs."""

import csv
import science
import trace_report


def make(height):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = Figure(figsize=(10, height), dpi=190, layout="constrained")
    FigureCanvasAgg(fig)
    return fig


def write_reference(wd, rows):
    with (wd / "theory.csv").open("w", encoding="ascii", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def theory(wd, s):
    rows = s["reference_rows"]
    write_reference(wd, rows)
    bits = max(1, max(max(r["before"], r["state"]) for r in rows).bit_length())
    with science.LOCK:
        science.environment()
        fig, title = trace_report.state_plot(make, rows, bits)
        fig.savefig(wd / "theory_state.png")
        signals = [("x", "x"), ("state", "q"), ("target", "y")]
        panel(wd / "theory_wave.png", [("Theory", rows[:12])], signals)
    return dict(
        theory_state="理论推演 · " + title.replace("采样", "推演"),
        theory_wave="理论推演 · 参考机前段时序（从第 1 拍起）",
    )


def panel(path, groups, signals):
    """Independent panels avoid joining traces across initialization or omitted clocks."""
    fig = make(len(groups) * (0.5 + len(signals) * 0.45) + 0.25)
    axes = fig.subplots(len(groups), 1, squeeze=False)
    for (name, rows), ax in zip(groups, axes[:, 0]):
        length = len(rows)
        ax.set(xlim=(0, length), ylim=(-0.15, len(signals) + 0.15))
        ax.set_title(name, loc="left", size=13, color="#183049")
        ax.set_xticks(
            [i + 0.5 for i in range(length)],
            [r.get("tick", r["index"] + 1) for r in rows],
        )
        ax.set_yticks(
            [i + 0.44 for i in range(len(signals))], [p[1] for p in reversed(signals)]
        )
        ax.tick_params(length=0, labelsize=11, pad=4)
        for spine in ax.spines.values():
            spine.set_visible(False)
        for i, r in enumerate(rows):
            if r.get("hit"):
                ax.axvspan(i, i + 1, color="#ffeedf")
            ax.axvline(
                i,
                lw=1 if r["reset"] else 0.5,
                color="#cc5a16" if r["reset"] else "#d3dfe5",
            )
        for level, (key, label) in enumerate(reversed(signals)):
            vals = [r[key] for r in rows]
            color = "#b44614" if key == "hit" else "#006d78"
            if key in ("bit", "hit") or max(vals) <= 1:
                ys = [level + 0.15 + 0.57 * v for v in vals]
                ax.step(
                    range(length + 1), ys + ys[-1:], where="post", color=color, lw=1.8
                )
            else:
                ax.axhline(level + 0.01, lw=0.6, color="#ccdce2")
            for i, v in enumerate(vals):
                text = f"{v:02d}" if key == "count" else str(v)
                y = (
                    level + (0.31 if v else 0.57)
                    if key in ("bit", "hit") or max(vals) <= 1
                    else level + 0.42
                )
                ax.text(
                    i + 0.5,
                    y,
                    text,
                    ha="center",
                    va="center",
                    color=color,
                    fontsize=min(12, 82 / len(text)),
                    family="DejaVu Sans Mono",
                )
    fig.savefig(path)


def serial_figures(wd, info, passing, tests, mode):
    files = {}
    info["figure_sources"] = {}
    with science.LOCK:
        science.environment()

        def save(key, title, stage):
            files[key] = title
            info["figure_sources"][key] = stage

        if mode == "仅设计图":
            fig = make(1.7)
            ax = fig.subplots()
            ax.axis("off")
            ax.set(xlim=(0, 3), ylim=(0, 1))
            for i, title in enumerate(["74161 + 74151", "JK / 101", "BCD 00-99"]):
                ax.text(
                    i + 0.5,
                    0.55,
                    title,
                    fontsize=15,
                    ha="center",
                    va="center",
                    bbox=dict(boxstyle="round,pad=.6", fc="#edf6f7", ec="#146d85"),
                )
            for i, name in enumerate(["X", "Z"], 1):
                ax.annotate(
                    "",
                    (i + 0.22, 0.55),
                    (i - 0.17, 0.55),
                    arrowprops=dict(arrowstyle="->", color="#146d85", lw=2),
                )
                ax.text(i, 0.66, name, ha="center", fontsize=12)
            fig.savefig(wd / "circuit.png")
            return {"circuit": "设计框图 · 循环选址、序列检测与两位计数"}
        live = info["validated"]
        if not live:
            for stage, rows in passing.items():
                if stage == "system":
                    continue
                label = info["modules"][stage]["name"]
                panel(
                    wd / (stage + ".png"),
                    [(stage + "  /  cycle", rows[:12])],
                    [("x", "x"), ("state", "q"), ("actual", "y")],
                )
                save(stage, label + "单模块时序（前12拍）", stage)
        if live:
            rows = passing["system"]
            source = "system"
        else:
            rows = tests["system"][1]
            write_reference(wd, rows)
            source = "theory"
        edges = [
            dict(
                before=r["fsm_before"] if live else r["before"],
                state=r["fsm_after"] if live else r["state"],
                x=r["bit"],
                index=r["index"],
                reset=r["reset"],
            )
            for r in rows
            if r["x"] & 256
        ]
        fig, _ = trace_report.state_plot(make, edges, 2)
        fig.savefig(wd / "circuit.png")
        save(
            "circuit",
            "检测器状态转换（x 为输入，# 为首次记录序号）",
            source,
        )
        words = info["analysis"]["words"]
        groups = []
        for i, word in enumerate(words[:4]):
            group = [dict(r, tick=j + 1) for j, r in enumerate(rows[8 * i : 8 * i + 8])]
            groups.append(
                (f"D0 ... D7    {word}    /    #{8 * i} - #{8 * i + 7}", group)
            )
        panel(wd / "wave.png", groups, [("bit", "X"), ("hit", "Z"), ("count", "BCD")])
        save(
            "wave",
            f"{len(groups)} 组输入的检测与累计（每组清零，橙色为命中）",
            source,
        )
        start = len(words) * 8
        stress = rows[start:-8]
        events = []
        for tick, title in [(9, "D7 to D0"), (21, "09 to 10"), (201, "99 to 00")]:
            if tick > len(stress):
                continue
            window = [
                dict(r, tick=r["index"] - start + 1)
                for r in stress[tick - 5 : tick + 3]
            ]
            events.append(
                (
                    f"{title}    /    #{window[0]['index']} - #{window[-1]['index']}",
                    window,
                )
            )
        if events:
            panel(
                wd / "boundary.png",
                events,
                [("address", "Addr"), ("bit", "X"), ("hit", "Z"), ("count", "BCD")],
            )
            save(
                "boundary",
                "连续输入 10101010 的边界时序（# 为记录序号）",
                source,
            )
    return files
