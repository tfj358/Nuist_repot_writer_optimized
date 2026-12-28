"""Restricted experiment compiler. Only host templates reach external programs."""

import ast
import csv
import math
import operator as op
import os
import re
import subprocess
import tempfile
from pathlib import Path

from labtools import discover


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def integer(n, lo, hi):
    require(type(n) is int and lo <= n <= hi, f"整数必须在 {lo}..{hi}")
    return n


def num(v):
    require(type(v) in (int, float) and abs(v) <= 1e15, "数值越界或非有限")
    return float(v)


def check(s):
    require(
        all(isinstance(s.get(k), str) and s[k].strip() for k in ("brief", "source")),
        "缺少需求或来源",
    )
    if s["domain"] == "digital":
        require(s.get("logic") in (None, "seq", "comb"), "逻辑类型必须为 seq 或 comb")
        b = integer(s["bits"], 1, 10 if s.get("logic") == "comb" else 32)
        w = integer(s["width"], 1, 64)
        require(integer(s["period_ns"], 2, 10000) % 2 == 0, "周期须为偶数")
        n = len(s["vectors"])
        require(1 <= n <= 4096 and n == len(s["expected"]), "向量数或参考结果长度不符")
        for k, size in [("vectors", b), ("expected", w)]:
            for x in s[k]:
                integer(x, 0, 2**size - 1)
        for i in s.get("resets", []):
            integer(i, 0, n - 1)
        if s.get("logic") == "comb":
            require(
                len(s["vectors"]) <= 1024 and len(set(s["vectors"])) == 2**b,
                "组合逻辑要求穷举输入，最多1024项",
            )
        if s.get("logic") == "seq":
            require(8 <= n <= 4096, "时序测试须有8到4096拍")
        return
    require(
        s["domain"] == "analog" and s["kind"] in ("dc", "ac", "tran"), "未知分析类型"
    )
    cases = s["cases"]
    require(3 <= len(cases) <= (512 if s["kind"] == "tran" else 64), "工况数量不符")
    count = integer(len(cases[0]["v"]), 1, 8)
    prev = -1
    for c in cases:
        require(len(c["v"]) == count and num(c["tol"]) > 0, "输入或容差错误")
        num(c["target"])
        for x in c["v"]:
            num(x)
        if s["kind"] == "ac":
            require(num(c["hz"]) > 0 and c["target"] >= 0, "频率或幅度错误")
        if s["kind"] == "tran":
            now = num(c["t"])
            require(now == 0 if prev < 0 else now > prev, "时间轴不合法")
            prev = now
    require(
        len({(tuple(c["v"]), c.get("hz"), c.get("t")) for c in cases}) >= 3,
        "有效工况不足",
    )
    if "limit" in s:
        require(num(s["limit"]) > 0, "限幅错误")


def spice():
    path = discover("ngspice") or discover("ngspice_con")
    if path or os.name != "nt":
        return path
    for root in [Path(d + ":/Program Files/ti") for d in "CDEFG"]:
        for exe in sorted(
            root.glob("ccs*/sysconfig*/spice*/bin/ngspice_con.exe"), reverse=True
        ):
            if exe.is_file():
                return exe.resolve()


def run(wd, commands, files):
    with tempfile.TemporaryDirectory() as tmp:
        for name in files:
            (Path(tmp) / name).write_bytes((wd / name).read_bytes())
        log = ""
        for args in commands:
            r = subprocess.run(
                args,
                cwd=tmp,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                timeout=45,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            log += r.stdout.decode("utf8", "replace").replace("\r", "") + "\n"
            (wd / "simulation.log").write_text(log, "utf8")
            if r.returncode:
                raise RuntimeError("仿真器执行失败，见 simulation.log")
        vcd = Path(tmp) / "trace.vcd"
        if vcd.is_file() and vcd.stat().st_size < 8 * 1024 * 1024:
            (wd / "trace.vcd").write_bytes(vcd.read_bytes())
        return log


OPS = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.BitOr: op.or_,
    ast.BitAnd: op.and_,
    ast.BitXor: op.xor,
    ast.LShift: op.lshift,
    ast.RShift: op.rshift,
    ast.Eq: op.eq,
    ast.NotEq: op.ne,
    ast.Lt: op.lt,
    ast.Gt: op.gt,
    ast.LtE: op.le,
    ast.GtE: op.ge,
}


def expression(text):
    require(isinstance(text, str) and 0 < len(text) <= 1000, "表达式长度无效")
    root = ast.parse(text.strip(), mode="eval")
    require(len(list(ast.walk(root))) <= 200, "表达式过大")

    def compile_node(a):
        if isinstance(a, ast.Name) and a.id in ("q", "x"):
            return (lambda q, x: q) if a.id == "q" else (lambda q, x: x)
        if isinstance(a, ast.Constant):
            v = integer(a.value, 0, 2**64 - 1)
            return lambda q, x: v
        if isinstance(a, ast.IfExp):
            t, y, n = map(compile_node, [a.test, a.body, a.orelse])
            return lambda q, x: (y if t(q, x) else n)(q, x)
        if isinstance(a, ast.UnaryOp) and isinstance(a.op, (ast.Invert, ast.USub)):
            f = compile_node(a.operand)
            return lambda q, x: ~f(q, x) if isinstance(a.op, ast.Invert) else -f(q, x)
        if isinstance(a, ast.BinOp):
            left, right, kind = a.left, a.right, type(a.op)
        elif isinstance(a, ast.Compare) and len(a.ops) == 1:
            left, right, kind = a.left, a.comparators[0], type(a.ops[0])
        else:
            raise ValueError("逻辑表达式只接受受限整数运算")
        require(kind in OPS, "运算符不受支持")
        lfun, rfun = compile_node(left), compile_node(right)

        def calc(q, x):
            v = rfun(q, x)
            if kind in (ast.LShift, ast.RShift):
                integer(int(v), 0, 63)
            return integer(int(OPS[kind](lfun(q, x), v)), -(2**127), 2**127 - 1)

        return calc

    return compile_node(root.body)


def verilog(text):
    """Lower the already validated integer AST. Never splice model text into HDL."""
    symbols = {
        ast.Add: "+",
        ast.Sub: "-",
        ast.BitOr: "|",
        ast.BitAnd: "&",
        ast.BitXor: "^",
        ast.LShift: "<<<",
        ast.RShift: ">>>",
        ast.Eq: "==",
        ast.NotEq: "!=",
        ast.Lt: "<",
        ast.Gt: ">",
        ast.LtE: "<=",
        ast.GtE: ">=",
    }

    def emit(a):
        if isinstance(a, ast.Name) and a.id in ("x", "q"):
            return "wide_" + a.id
        if isinstance(a, ast.Constant):
            return f"128'sd{integer(a.value, 0, 2**64 - 1)}"
        if isinstance(a, ast.IfExp):
            return f"({emit(a.test)} ? {emit(a.body)} : {emit(a.orelse)})"
        if isinstance(a, ast.UnaryOp):
            return (
                "("
                + {ast.Invert: "~", ast.USub: "-"}[type(a.op)]
                + emit(a.operand)
                + ")"
            )
        if isinstance(a, ast.Compare):
            return f"(({emit(a.left)} {symbols[type(a.ops[0])]} {emit(a.comparators[0])}) ? 128'sd1 : 128'sd0)"
        return f"({emit(a.left)} {symbols[type(a.op)]} {emit(a.right)})"

    return emit(ast.parse(text.strip(), mode="eval").body)


def compile_logic(s, d):
    b, w = s["bits"], s["width"]
    n = d.get("state_bits")
    require(
        type(n) is int and 0 <= n <= 64,
        "请给出内部寄存器位宽 1～64，组合电路填 0。" + str(d.get("limits", ""))[:180],
    )
    require(
        s.get("logic", "seq" if n else "comb") == ("seq" if n else "comb"),
        "时序/组合类型与任务不一致",
    )
    init = integer(d["initial"], 0, 2**n - 1)
    if n:
        require(8 <= len(s["vectors"]) <= 4096, "时序测试须有8到4096拍")
    else:
        require(
            len(s["vectors"]) <= 1024 and len(set(s["vectors"])) == 2**b,
            "组合逻辑要求穷举输入",
        )
    h = max(n, 1)
    nf, yf = expression(d["next"]), expression(d["output"])
    lines = [
        f"module dut(input clk,rst,input [{b - 1}:0] x, output reg [{h - 1}:0] q, output reg [{w - 1}:0] y);",
        "wire signed [127:0] wide_x = x;",
        "wire signed [127:0] wide_q = q;" if n else "wire signed [127:0] wide_q = 0;",
        f"wire [{h - 1}:0] nq = {verilog(d['next'])};",
        f"wire [{w - 1}:0] ny = {verilog(d['output'])};",
        f"always @(posedge clk or posedge rst) if(rst) begin q<={h}'d{init}; y<=0; end else begin q<=nq; y<=ny; end"
        if n
        else "always @* begin q=0; y=ny; end",
        "endmodule",
    ]

    def step(q, x):
        return integer(nf(q, x), 0, 2**n - 1), integer(yf(q, x), 0, 2**w - 1)

    return h, init, step, "\n".join(lines)


def digital(s, d, wd, mode):
    return run_digital(s, wd, mode, *compile_logic(s, d))


def cascade(s, parts, wd, mode):
    """Link the same registered outputs used in the standalone HDL checks."""
    stages = []
    definitions = []
    wires = []
    h = init = 0
    previous = "x"
    states = []
    for i, (spec, design) in enumerate(parts):
        n, initial, step, module = compile_logic(spec, design)
        require(n + h <= 64, "级联寄存器总宽度超过64位")
        definitions.append(module.replace("module dut(", f"module stage{i}(", 1))
        wires.extend(
            [
                f"wire [{n - 1}:0] q{i}; wire [{spec['width'] - 1}:0] y{i};",
                f"stage{i} u{i}(clk,rst,{previous},q{i},y{i});",
            ]
        )
        states.append(f"q{i}")
        previous = f"y{i}"
        stages.append((h, (1 << n) - 1, step))
        init |= initial << h
        h += n
    definitions.append(
        f"module dut(input clk,rst,input [{s['bits'] - 1}:0] x,output [{h - 1}:0] q,output [{s['width'] - 1}:0] y);"
    )
    definitions.extend(wires)
    definitions.append("assign q={" + ",".join(reversed(states)) + "};")
    definitions.append(f"assign y={previous}; endmodule")
    outputs = [0] * len(parts)

    def tick(q, x):
        after = 0
        for i, (shift, mask, advance) in enumerate(stages):
            state, value = advance((q >> shift) & mask, x)
            x, outputs[i] = outputs[i], value
            after |= state << shift
        return after, outputs[-1]

    def reset():
        outputs[:] = [0] * len(parts)

    engine, rows = run_digital(
        s, wd, mode, h, init, tick, "\n".join(definitions), reset
    )
    return record(wd, engine, rows, s)


def run_digital(s, wd, mode, h, init, step, hdl, on_reset=None):
    b, w = s["bits"], s["width"]
    (wd / "design.v").write_text(hdl + "\n", "ascii")
    if mode == "仅设计图":
        return "仅设计", []
    half = s["period_ns"] // 2
    tb = [
        "`timescale 1ns/1ps",
        f"module tb; reg clk,rst; reg [{b - 1}:0] x; wire [{h - 1}:0] q; wire [{w - 1}:0] y; dut u(clk,rst,x,q,y);",
        "initial begin clk=0; rst=0;",
    ]
    q = init
    trace = []
    resets = 0
    reset_indices = set(s.get("resets", []))
    for i, x in enumerate(s["vectors"]):
        reset = i == 0 or i in reset_indices
        if reset:
            if on_reset:
                on_reset()
            resets += 1
            tb.append("rst=1; #1; rst=0;")
            q = init
        before = q
        q, y = step(before, x)
        trace.append(
            dict(
                index=i,
                reset=int(reset),
                sample_ns=i * s["period_ns"] + resets + half + 0.5,
                x=x,
                before=before,
                state=q,
                actual=y,
                target=s["expected"][i],
            )
        )
        tb.append(
            f"x={b}'d{x}; "
            + f'#{half} clk=1; #0.5; $display("RW {i} %0d %0d",q,y); #{half - 0.5} clk=0;'
        )
    tb.append("$finish; end endmodule\n")
    (wd / "testbench.v").write_text("\n".join(tb), "ascii")
    vsim = discover("vsim")
    require(mode != "ngspice", "数电不适用 ngspice")
    if mode == "ModelSim" and not vsim:
        raise RuntimeError("未安装 ModelSim 或未加入 PATH")
    if vsim and mode != "本地求解":
        log = run(
            wd,
            [
                [vsim.with_name("vlib" + vsim.suffix), "work"],
                [vsim.with_name("vlog" + vsim.suffix), "design.v", "testbench.v"],
                [
                    vsim,
                    "-c",
                    "-onfinish",
                    "stop",
                    "-do",
                    "vcd file trace.vcd; vcd add -r /tb/*; run -all; vcd flush; quit -f",
                    "work.tb",
                ],
            ],
            ["design.v", "testbench.v"],
        )
        out = re.findall(r"(?m)^(?:#\s*)?RW (\d+) (\d+) (\d+)\s*$", log)
        if len(out) != len(trace):
            raise RuntimeError("ModelSim 采样不完整或含未知态")
        for row, (i, q, y) in zip(trace, out):
            require(
                (int(i), int(q), int(y)) == (row["index"], row["state"], row["actual"]),
                f"HDL 与本地状态演算不一致，序号 {i}，状态/输出 {q}/{y}，本地 {row['state']}/{row['actual']}",
            )
            row["actual"] = int(y)
        return "ModelSim + 本地状态演算", trace
    return "本地逻辑求解（无 HDL 执行）", trace


def network(s, d):
    parts = d["parts"]
    require(1 <= len(parts) <= 32, "元件数量不符")
    names = set()
    nodes = set()
    for part in parts:
        name, *pins, value = part
        require(
            re.fullmatch("[RLCVE][0-9]{1,4}", name) and name not in names,
            "元件名须唯一且为类型+数字",
        )
        names.add(name)
        require(
            len(pins) == (4 if name[0] == "E" else 2) and pins[0] != pins[1],
            "端口数量错误或短接",
        )
        for node in pins:
            require(re.fullmatch(r"0|[a-z][a-z0-9]{0,14}", node), "节点名非法")
            nodes.add(node)
        num(value)
        if name[0] in "RLC":
            require(value > 0, "无源元件数值须为正")
    inputs = [f"x{i + 1}" for i in range(len(s["cases"][0]["v"]))]
    require(
        {"out", *inputs} <= nodes
        and all(not re.fullmatch("x[0-9]+", k) or k in inputs for k in nodes),
        "输入或输出节点不匹配",
    )
    return inputs, sorted(nodes - {"0"})


def mna(s, parts, inputs, nodes):
    import science

    science.environment()
    import numpy as np

    # Ground is the last entry and its row/column are removed before solving.
    idx = {node: i for i, node in enumerate(nodes)}
    idx["0"] = -1
    tran = s["kind"] == "tran"
    size = (
        len(nodes)
        + len(inputs)
        + sum(p[0][0] in ("LEVC" if tran else "LEV") for p in parts)
    )
    old = np.zeros(size + 1, complex)
    last = 0
    values = []
    for c in s["cases"]:
        ac = s["kind"] == "ac"
        k = (
            2j * math.pi * c["hz"]
            if ac
            else (1 / (c["t"] - last) if tran and c["t"] > 0 else 0)
        )
        last = c.get("t", 0)
        A = np.zeros((size + 1, size + 1), complex)
        z = np.zeros(size + 1, complex)
        j = len(nodes)
        for name, a, b, *rest in parts + [
            ["Vin", x, "0", v] for x, v in zip(inputs, c["v"])
        ]:
            a, b = idx[a], idx[b]
            typ = name[0]
            val = rest[-1]
            # Extra branch equations keep the initial conditions exact at t=0.
            if typ == "C" and tran:
                A[a, j] += 1
                A[b, j] -= 1
                A[j, a] += 1
                A[j, b] -= 1
                A[j, j] -= 0 if last == 0 else 1 / (k * val)
                z[j] = old[a] - old[b]
                j += 1
                continue
            if typ == "L" and tran and last == 0:
                A[a, j] += 1
                A[b, j] -= 1
                A[j, j] = 1
                j += 1
                continue
            if typ in "RC":
                g = 1 / val if typ == "R" else k * val
                A[a, a] += g
                A[b, b] += g
                A[a, b] -= g
                A[b, a] -= g
                continue
            A[a, j] += 1
            A[b, j] -= 1
            A[j, a] += 1
            A[j, b] -= 1
            if typ == "V":
                z[j] = val if not ac or name == "Vin" else 0
            if typ == "E":
                A[j, idx[rest[0]]] -= val
                A[j, idx[rest[1]]] += val
            if typ == "L":
                A[j, j] -= val * k
                if tran:
                    z[j] -= val * k * old[j]
            j += 1
        old[:-1] = np.linalg.solve(A[:-1, :-1], z[:-1])
        require(np.isfinite(old).all(), "节点求解异常")
        v = old[idx["out"]]
        values.append(float(abs(v) if ac else v.real))
    return values


def analog(s, d, wd, mode):
    inputs, nodes = network(s, d)
    parts = d["parts"]
    ac = s["kind"] == "ac"
    lines = ["ReportWriter linear model"] + [" ".join(map(str, p)) for p in parts]
    for x in inputs:
        lines.append("Vsrc" + x + " " + x + " 0 dc 0 ac 0")
    lines += [".control", "set noaskquit", "set numdgt=13"]
    if s["kind"] != "tran":
        for c in s["cases"]:
            for x, v in zip(inputs, c["v"]):
                lines.append(
                    f"alter @vsrc{x}[acmag] = {abs(v)}"
                    if ac
                    else f"alter Vsrc{x} = {v}"
                )
                if ac:
                    lines.append(f"alter @vsrc{x}[acphase] = {180 if v < 0 else 0}")
            lines.extend(
                [f"ac lin 1 {c['hz']} {c['hz']}", "print mag(v(out))"]
                if ac
                else ["op", "print v(out)"]
            )
        (wd / "network.cir").write_text(
            "\n".join(lines + ["quit", ".endc", ".end", ""]), "ascii"
        )
    if mode == "仅设计图":
        return "仅设计", []
    require(mode != "ModelSim", "模电不适用 ModelSim")
    reference = mna(s, parts, inputs, nodes)
    engine = "本地改进节点分析" + ("（后向欧拉）" if s["kind"] == "tran" else "")
    tool = spice() if s["kind"] != "tran" else None
    if mode == "ngspice" and not tool:
        raise RuntimeError("未找到 ngspice 或分析类型不适用")
    values = reference
    if tool and mode != "本地求解":
        log = run(wd, [[tool, "-n", "-b", "network.cir"]], ["network.cir"])
        values = [
            float(v)
            for v in re.findall(
                r"(?im)^(?:mag\(v\(out\)\)|v\(out\))\s*=\s*([0-9+e.-]+)\s*$", log
            )
        ]
        if len(values) != len(reference) or re.search(
            r"(?im)^\s*(?:fatal|error|warning: singular)", log
        ):
            raise RuntimeError("ngspice 数据不完整或异常，见日志")
        engine = "ngspice + 本地改进节点分析"
    trace = []
    for i, (v, r, c) in enumerate(zip(values, reference, s["cases"])):
        require(
            math.isclose(v, r, abs_tol=min(c["tol"] / 10, 1e-7), rel_tol=1e-7),
            "外部仿真与节点复算不一致",
        )
        trace.append(
            dict(
                index=i,
                **dict(zip(inputs, c["v"])),
                **{k: c[k] for k in ("hz", "t") if k in c},
                actual=v,
                reference=r,
                target=c["target"],
                tol=c["tol"],
            )
        )
    return engine, trace


def simulate(s, d, wd, mode="自动"):
    check(s)
    require(
        mode in ("自动", "智能仿真", "本地求解", "仅设计图", "ModelSim", "ngspice"),
        "未知实验模式或实验已关闭",
    )
    engine, rows = (digital if s["domain"] == "digital" else analog)(s, d, wd, mode)
    return record(wd, engine, rows, s)


def record(wd, engine, rows, s):
    for row in rows:
        row["error"] = abs(row["actual"] - row["target"])
        row["passed"] = row["error"] <= row.get("tol", 0) and abs(
            row["actual"]
        ) <= s.get("limit", math.inf)
    if rows:
        with (wd / "trace.csv").open("w", encoding="ascii", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return engine, rows
