"""Build report evidence from accepted samples only. Indices always refer to trace.csv."""

import re


def cases(info):
    if "targets" in info:
        for i, result in enumerate(info["targets"], 1):
            yield f"target-{i}/", result
    else:
        yield "", info


def origin(result):
    engine = result["engine"]
    if "Multisim" in engine:
        return "等效电路仿真", "Multisim"
    if "ModelSim" in engine:
        return "等效功能仿真", "ModelSim"
    if "ngspice" in engine:
        return "等效电路仿真", "ngspice"
    return "本地计算", "本地求解"


def figure_caption(caption, result, key):
    source = result.get("figure_sources", {}).get(key)
    if source:
        number = re.match(r"图\s*[\d.．-]+", caption)
        title = result["files"][key]
        if source != "theory":
            kind, engine = origin(result["modules"][source])
            title = f"{engine} {kind} · {title}"
        else:
            title = "理论推演 · " + title.removeprefix("理论推演 · ")
        return (number[0] + "  " if number else "") + title
    kind, engine = origin(result)
    number = re.match(r"图\s*[\d.．-]+", caption)
    title = caption[number.end() :].strip() if number else caption
    if (
        not title
        or re.search("实测|上板|硬件测试|下载结果|原始截图", title)
        or (kind == "本地计算" and re.search("仿真|ModelSim|ngspice", title))
    ):
        title = result["files"][key]
    if kind not in title:
        title = f"{engine} {kind} · {title}"
    return ((number[0] + "  ") if number else "") + title


def sample_indices(rows, limit):
    if len(rows) <= limit:
        return list(range(len(rows)))
    # Spend the available rows on reset, hold, release and wrap before uniform samples.
    picks = [0, len(rows) - 1]
    # Reserve a position for the largest backward jump even after many enable changes.
    jumps = [i for i, r in enumerate(rows) if r["before"] > r["state"]]
    if jumps:
        picks.append(max(jumps, key=lambda i: rows[i]["before"] - rows[i]["state"]))
    seen = set()
    for i, row in enumerate(rows):
        edge = row["before"], row["x"], row["state"]
        if row["reset"] and i:
            picks.extend([i, i - 1])
        if edge in seen:
            continue
        seen.add(edge)
        if row["state"] < row["before"]:
            picks.extend([i, i - 1] if i and not row["reset"] else [i])
        if i and rows[i - 1]["x"] != row["x"]:
            picks.append(i)
        if row["state"] == row["before"] and (
            not i or rows[i - 1]["before"] != row["before"]
        ):
            picks.append(i)
    picks.extend(round(i * (len(rows) - 1) / (limit - 1)) for i in range(limit))
    return sorted(list(dict.fromkeys(picks))[:limit])


def prepare(result, rows, detail):
    kind, _ = origin(result)
    result["trace"] = f"attempt-{result['selected']}/trace.csv"
    result["evidence_kind"] = kind
    if result["domain"] != "digital" or not result["design"]["state_bits"]:
        return
    limit = {"精简": 4, "详细": 16}.get(detail, 8)
    if result.get("profile") == "serial101_bcd":
        words = result["analysis"]["words"]
        start = 8 * len(words)
        indices = [i * 8 + 7 for i in range(len(words))]
        indices.extend(
            start + j - 1
            for j in (9, 20, 21, 200, 201, 3, 5, 7, 8, 19, 199, 202)
            if start + j <= len(rows) - 8
        )
        picks = sorted(indices[:limit])
        table = [["序号", "组内拍次", "地址", "X", "现态→次态", "Z", "预期", "累计"]]
        for i in picks:
            r = rows[i]
            tick = i % 8 + 1 if i < start else i - start + 1
            table.append(
                [
                    str(i),
                    str(tick),
                    str(r["address"]),
                    str(r["bit"]),
                    f"{r['fsm_before']:02b}→{r['fsm_after']:02b}",
                    str(r["hit"]),
                    f"{r['expected_count']:02d}",
                    f"{r['count']:02d}",
                ]
            )
        result["samples"] = dict(
            indices=picks,
            rows=table,
            total=len(rows),
            legend="地址、X、Z 取沿前值，累计为沿后十进制读数",
        )
        result["analysis"]["continuous_start_index"] = start
        result["analysis"]["continuous_cycles"] = len(rows) - start - 8
        return
    indices = sample_indices(rows, limit)
    bits = result["design"]["state_bits"]

    def state_value(value):
        return format(value, f"0{bits}b") if bits <= 10 else hex(value)

    table = [["序号", "时间/ns", "输入 x", "现态", "次态", "期望 y", "输出 y"]]
    for i in indices:
        r = rows[i]
        table.append(
            [
                str(i) + ("*" if r["reset"] else ""),
                str(r["sample_ns"]),
                str(r["x"]),
                state_value(r["before"]),
                state_value(r["state"]),
                str(r["target"]),
                str(r["actual"]),
            ]
        )
    result["samples"] = dict(indices=indices, rows=table, total=len(rows))
    if bits > 10:
        result["samples"]["legend"] = "状态为十六进制，* 表示采样前初始化"


def transitions(rows):
    """Keep first occurrences of observed edges, never join nonconsecutive samples."""
    observed = {}
    for r in rows:
        key = (r["before"], r["x"], r["state"])
        observed.setdefault(key, r["index"])
    return observed


def cycle_plot(make, observed, bits):
    """Draw a single closed path only when every arrow is present in the trace."""
    from matplotlib.patches import Arc

    moves, holds = {}, {}
    for q, x, nxt in observed:
        group = holds if q == nxt else moves
        if q in group:
            return None
        group[q] = (nxt, x)
    if not 3 <= len(moves) <= 16 or bits > 5 or not holds.keys() <= moves.keys():
        return None
    order = []
    q = next(iter(moves))
    while q in moves and q not in order:
        order.append(q)
        q = moves[q][0]
    if q != order[0] or len(order) != len(moves):
        return None
    top = (len(order) + 1) // 2
    bottom = len(order) - top
    coords = [(j, 1) for j in range(top)] + [(top - 1 - j, 0) for j in range(bottom)]
    points = dict(zip(order, coords))
    blue, orange = "#146d85", "#b44b20"
    fig = make(3.05 if holds else 2.35)
    ax = fig.subplots()
    ax.axis("off")
    pad = 0.88 if holds else 0.38
    ax.set(xlim=(-0.58, top - 0.42), ylim=(-pad, 1 + pad))
    for q, (a, b) in points.items():
        nxt, x = moves[q]
        c, d = points[nxt]
        ax.text(
            a,
            b,
            format(q, f"0{bits}b"),
            ha="center",
            va="center",
            fontsize=12,
            family="DejaVu Sans Mono",
            color="#183049",
            bbox=dict(boxstyle="round,pad=.35", fc="#edf6f7", ec=blue, lw=1.3),
        )
        gap = 14 if c == a else 5 + bits * 3.8
        ax.annotate(
            "",
            (c, d),
            (a, b),
            arrowprops=dict(
                arrowstyle="->",
                lw=1.6,
                color=blue,
                shrinkA=gap,
                shrinkB=gap,
                mutation_scale=13,
            ),
        )
        ax.text(
            (a + c) / 2,
            (b + d) / 2 + (0.19 if b == d else 0),
            f"x={x}",
            ha="center",
            va="center",
            fontsize=10,
            color=blue,
            backgroundcolor="white",
        )
        if q in holds:
            sign = 1 if b else -1
            y = b + sign * 0.27
            start = 0 if b else 180
            ax.add_patch(
                Arc(
                    (a, y),
                    0.35,
                    0.43,
                    theta1=start,
                    theta2=start + 180,
                    color=orange,
                    lw=1.5,
                )
            )
            ax.plot(
                [a + sign * 0.175] * 2,
                [y, b + sign * 0.1],
                color=orange,
                lw=1.5,
                zorder=1,
            )
            ax.annotate(
                "",
                (a - sign * 0.175, b + sign * 0.115),
                (a - sign * 0.175, y + sign * 0.035),
                arrowprops=dict(arrowstyle="->", lw=1.5, color=orange, shrinkB=0),
            )
            ax.text(
                a,
                b + sign * 0.67,
                f"x={holds[q][1]}",
                ha="center",
                va="center",
                color=orange,
                fontsize=11,
            )
    return fig, "状态转换图（二进制状态，仅绘出采样覆盖的转移）"


def state_plot(make, rows, bits):
    from matplotlib.patches import FancyBboxPatch

    observed = transitions(rows)
    cycle = cycle_plot(make, observed, bits)
    if cycle:
        return cycle
    edges = list(observed.items())
    # Each arrow carries its own source, destination and CSV index, including holds.
    # A bounded excerpt keeps labels legible on a portrait page.
    if len(edges) > 20:
        edges = [edges[i] for i in sample_indices([rows[idx] for _, idx in edges], 20)]
    cols = 1 if bits > 32 else 2 if bits > 12 else 4 if bits <= 5 else 3
    edges = edges[: cols * 6]
    lines = (len(edges) + cols - 1) // cols
    fig = make(0.94 * lines + 0.12)
    ax = fig.subplots()
    ax.set(xlim=(0, cols), ylim=(0, lines))
    ax.axis("off")
    for j, ((before, x, after), index) in enumerate(edges):
        left = j % cols
        y = lines - j // cols - 0.6
        for offset, q in [(0.19, before), (0.81, after)]:
            cx = left + offset
            box = FancyBboxPatch(
                (cx - 0.165, y - 0.22),
                0.33,
                0.44,
                boxstyle="round,pad=0.01,rounding_size=0.06",
                facecolor="#edf6f7",
                edgecolor="#146d85",
            )
            ax.add_patch(box)
            value = format(q, f"0{bits}b") if bits <= 5 else str(q)
            ax.text(
                cx,
                y,
                value,
                ha="center",
                va="center",
                color="#183049",
                fontsize=min(12, 335 / (cols * len(value))),
                family="DejaVu Sans Mono",
            )
        ax.annotate(
            "",
            (left + 0.63, y),
            (left + 0.37, y),
            arrowprops=dict(arrowstyle="->", lw=1.6, color="#bd4f22"),
        )
        ax.text(
            left + 0.5,
            y + 0.33,
            f"#{index}   x={x}",
            ha="center",
            fontsize=11,
            color="#183049",
            va="center",
        )
    base = "二进制" if bits <= 5 else "十进制"
    return (
        fig,
        f"状态转换图（{base}，# 为首次采样序号，展示 {len(edges)}/{len(observed)} 种已采样转移）",
    )


def add_samples(obj, prefix, result, wave):
    samples = result["samples"]
    source = prefix + result["trace"]
    kind, engine = origin(result)
    blocks = obj["blocks"]
    evidence = obj.setdefault("evidence", [])
    if not isinstance(evidence, list):
        raise ValueError("数据来源应为数组")
    label = prefix.strip("/") or "main"
    matches = [b for b in blocks if b.get("trace_id") == label and b["type"] == "table"]
    if len(matches) > 1:
        blocks[:] = [
            b for b in blocks if all(b is not duplicate for duplicate in matches[1:])
        ]
        obj["notes"] += "\n已合并重复引用的采样表，请核对正文表号。"
    if matches:
        table = matches[0]
    else:
        anchor = next(
            (i for i, b in enumerate(blocks) if wave and b.get("path") == wave),
            len(blocks) - 1,
        )
        table = dict(type="table", trace_id=label)
        blocks.insert(anchor + 1, table)
    number = re.match(r"表\s*\d+(?:[-.．]\d+)*", table.get("caption", ""))
    if number:
        ref = number[0]
    else:
        used = [
            int(m[1])
            for b in blocks
            if (m := re.match(r"表\s*(\d+)", b.get("caption", "")))
        ]
        ref = f"表{max(used, default=0) + 1}"
    table.update(
        rows=samples["rows"],
        hidden=False,
        caption=f"{ref}  {engine} {kind}关键采样（{samples.get('legend', '状态为二进制，* 表示采样前初始化')}）",
    )
    if result.get("profile") == "serial101_bcd":
        # Preserve the full transition string by narrowing the two one-bit columns.
        table["_rw_proportions"] = [2, 2.2, 2, 1.25, 2.65, 1.25, 2, 2]
    evidence[:] = [
        r for r in evidence if not isinstance(r, dict) or r.get("trace_id") != label
    ]
    evidence.append(
        dict(
            kind=kind,
            source=source,
            ref=ref,
            trace_id=label,
            value=samples["indices"],
            unit="采样序号",
            basis=result["source"],
        )
    )
    note = (
        f"{ref}摘自附件 {source}。共核对 {samples['total']} 组，输出均符合给定基准。"
        "结果仅适用于该模型和测试条件，硬件表现须另行验证。"
    )
    if not any(b.get("text") == note for b in blocks):
        blocks.insert(blocks.index(table) + 1, dict(type="paragraph", text=note))
