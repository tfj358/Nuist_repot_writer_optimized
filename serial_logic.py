"""Structural serial source, overlapping JK detector and two-digit BCD counter."""

import re
from pathlib import Path

import bench14
from bench14 import require, integer


# Widths of x, q and y. Extra sampled probes are independent of the physical pins.
STAGES = {
    "source": (9, 4, 5, "循环选址"),
    "detector": (1, 2, 1, "重叠检测"),
    "counter": (1, 8, 8, "两位 BCD 计数"),
    "system": (9, 14, 14, "整机联测"),
}


def hdl(stage):
    b, n, w, _ = STAGES[stage]
    modules = (Path(__file__).parent / "tools/logic/serial.v").read_text("ascii")
    lines = [
        modules,
        f"module dut(input clk,rst,input [{b - 1}:0] x,output [{n - 1}:0] q,output [{w - 1}:0] y);",
    ]
    if stage in ("source", "system"):
        lines += [
            "wire clear = rst | ~x[8];",
            "wire [3:0] addr; wire serial;",
            "source8 src(clk,clear,x[7:0],addr,serial);",
            "reg sample; always @(posedge clk or posedge clear) if(clear) sample<=0; else sample<=serial;",
        ]
    else:
        lines += ["wire clear = rst;"]
    if stage in ("detector", "system"):
        if stage == "detector":
            lines += ["wire serial = x[0];"]
        lines += [
            "wire [1:0] state; wire hit;",
            "detect101 fsm(clk,clear,serial,state,hit);",
            "reg matched; always @(posedge clk or posedge clear) if(clear) matched<=0; else matched<=hit;",
        ]
    if stage in ("counter", "system"):
        if stage == "counter":
            lines += ["wire hit = x[0];"]
        lines += ["wire [3:0] tens,units;", "bcd_pair count(clk,clear,hit,tens,units);"]
    lines.append(
        {
            "source": "assign q=addr; assign y={sample,addr};",
            "detector": "assign q=state; assign y=matched;",
            "counter": "assign q={tens,units}; assign y=q;",
            "system": "assign q={tens,units,state,addr}; assign y={matched,sample,tens,units,addr};",
        }[stage]
    )
    return "\n".join(lines + ["endmodule"])


def local_step(stage, q, x):
    if stage == "counter":
        tens, units = divmod(q, 16)
        units += x
        if units == 10:
            units = 0
            tens = (tens + 1) % 10
        return tens * 16 + units, tens * 16 + units
    if stage == "detector":
        # JK characteristic equations, with bit 0 as Q0.
        lo, hi = q & 1, q >> 1
        j = lo & (1 - x)
        k = int(lo == x)
        nxt = (j & (1 - hi)) | ((1 - k) & hi)
        return 2 * nxt + x, x & hi & (1 - lo)
    if not x & 256:
        return 0, 0
    address = (q + 1) & 15
    bit = (x >> (q & 7)) & 1
    if stage == "source":
        return address, bit * 16 + address
    state, hit = local_step("detector", (q >> 4) & 3, bit)
    bcd, _ = local_step("counter", q >> 6, hit)
    return (bcd << 6) | (state << 4) | address, (hit << 13) | (bit << 12) | (
        bcd << 4
    ) | address


def baseline(stage, inputs, resets):
    """Independent string window + decimal arithmetic, without JK or BCD carry logic."""

    def prefix(bits):
        return next(k for k in (3, 2, 1, 0) if bits.endswith("101"[:k]))

    rows = []
    address = count = 0
    history = ""
    for i, x in enumerate(inputs):
        if i in resets:
            address = count = 0
            history = ""
        clear = stage in ("source", "system") and x < 256
        if clear:
            address = count = 0
            history = ""
        before = address
        if stage in ("source", "system"):
            bit = 0 if clear else int(format(x & 255, "08b")[::-1][address % 8])
            address = 0 if clear else (address + 1) % 16
        else:
            bit = x
        old = history
        if not clear:
            history = (history + str(bit))[-3:]
        hit = x if stage == "counter" else int(history == "101")
        count = (count + hit) % 100
        bcd = int(f"{count:02d}", 16)
        target = {
            "system": (hit << 13) | (bit << 12) | (bcd << 4) | address,
            "source": bit * 16 + address,
            "detector": hit,
            "counter": bcd,
        }[stage]

        rows.append(
            dict(
                index=i,
                x=x,
                reset=int(i in resets),
                before=prefix(old),
                state=prefix(history),
                address=before,
                bit=bit,
                hit=hit,
                count=count,
                target=target,
            )
        )
    return rows


def cases(spec, limit):
    require(
        spec["domain"] == "digital" and spec["logic"] == "seq",
        "序列模块需要数字时序规格",
    )
    require(
        not any(k in spec for k in ("vectors", "expected", "oracle", "runs", "resets")),
        "模块规格与自定义向量冲突，请使用通用时序规格",
    )
    words = spec["words"]
    require(
        isinstance(words, list)
        and 1 <= len(words) <= 12
        and all(isinstance(w, str) and re.fullmatch("[01]{8}", w) for w in words),
        "请提供按采样先后书写的8位输入字",
    )
    words = list(dict.fromkeys(words))
    require(
        all(
            isinstance(spec.get(k), str) and spec[k].strip()
            for k in ("brief", "source")
        ),
        "缺少电路依据",
    )
    cases = {}
    for stage, (b, _, w, label) in STAGES.items():
        resets = [0]
        if stage == "source":
            inputs = [256 + (1 << j) for j in range(8) for _ in range(16)]
        elif stage == "detector":
            inputs = [int(c) for x in range(16) for c in f"{x:04b}"]
            resets = list(range(0, 64, 4))
        elif stage == "counter":
            inputs = [1] * 9 + [0, 1] + [1] * 89 + [0, 1, 0]
        else:
            # Keep each supplied word independent, then drive a continuous stress test.
            inputs = []
            resets = []
            for word in words:
                resets.append(len(inputs))
                inputs.extend([256 + int(word[::-1], 2)] * 8)
            resets.append(len(inputs))
            inputs.extend([341] * (limit - len(inputs) - 8))
            # Active clear, then 100 (reject stale prefix) followed by 1010.
            inputs.extend([0, 511, 256, 256, 511, 256, 511, 256])
        require(len(inputs) <= limit, "时序上限不足以覆盖全部输入组")
        rows = baseline(stage, inputs, set(resets))
        s = dict(
            domain="digital",
            logic="seq",
            bits=b,
            width=w,
            source=spec["source"],
            brief=label,
            vectors=inputs,
            resets=resets,
            period_ns=spec.get("period_ns", 100),
            expected=[r["target"] for r in rows],
        )
        bench14.check(s)
        cases[stage] = (s, rows)
    return cases


def test_stage(stage, folder, s, ref, mode):
    n = STAGES[stage][1]

    def step(q, x):
        return local_step(stage, q, x)

    engine, rows = bench14.run_digital(s, folder, mode, n, 0, step, hdl(stage))
    if stage == "system":
        for r, goal in zip(rows, ref):
            if not r["x"] & 256:
                r["before"] = (
                    0  # CLR has already cleared the registers before this edge.
                )
            y = r["actual"]
            r.update(
                address=(r["before"] & 15) if r["x"] & 256 else 0,
                bit=(y >> 12) & 1,
                hit=y >> 13,
                count=10 * ((y >> 8) & 15) + ((y >> 4) & 15),
                fsm_before=((r["before"] >> 4) & 3) if r["x"] & 256 else 0,
                fsm_after=(r["state"] >> 4) & 3,
                expected_count=goal["count"],
            )
            require(
                r["fsm_after"] == goal["state"],
                f"第 {r['index'] + 1} 拍状态与独立前缀机不一致",
            )
    return bench14.record(folder, engine, rows, s)


def solve(t, opts, wd, s, dump, figures):
    mode = opts.get("lab_mode", "自动")
    require(
        mode in ("自动", "智能仿真", "ModelSim", "本地求解", "仅设计图"),
        "序列电路需要数字逻辑引擎",
    )
    limit = integer(opts.get("sim_cycles", 512), 128, 4096)
    tests = cases(s, limit)
    info = dict(
        general=True,
        domain="digital",
        profile="serial101_bcd",
        source=s["source"],
        brief=s["brief"],
        files={},
        validated=False,
        attempts=[],
        modules={},
        design=dict(state_bits=14, initial=0),
        analysis=dict(
            words=list(dict.fromkeys(s["words"])),
            period_ns=tests["system"][0]["period_ns"],
            tail="最后8拍先CLR=0，再释放并输入1001010，覆盖10输入0转00，检测状态不能保留失效前缀。",
            convention="D0先取，沿前X和Z、沿后状态与BCD，末组连续10101010，末8拍清零与变化输入。周期为测试台假设。输出y从高到低为Z、X、十位、个位、沿后地址。",
        ),
    )
    passing = {}
    for stage, (spec, ref) in tests.items():
        if t.run.cancel_requested:
            raise InterruptedError
        label = STAGES[stage][-1]
        folder = wd / ("attempt-1" if stage == "system" else stage)
        folder.mkdir(exist_ok=True)
        dump(folder / "spec.json", spec)
        t.run.add("app", f"{label} · {len(ref)} 拍 · {mode}")
        record = info["modules"][stage] = dict(
            name=label, validated=False, folder=folder.name
        )
        try:
            engine, rows = test_stage(stage, folder, spec, ref, mode)
            record.update(engine=engine, total=len(rows))
            if not rows:
                continue
            failure = next((r for r in rows if not r["passed"]), None)
            if failure:
                record["first_failure"] = failure
                raise ValueError(
                    f"采样 {failure['index']} 输出 {failure['actual']}，独立基准 {failure['target']}"
                )
            record.update(validated=True, trace=folder.name + "/trace.csv")
            passing[stage] = rows
        except InterruptedError:
            raise
        except Exception as exc:
            record["error"] = str(exc)[:240]
            t.run.add("app", label + " · " + record["error"])
    if t.run.cancel_requested:
        raise InterruptedError
    joint = info["modules"]["system"]
    log = wd / "attempt-1/simulation.log"
    if log.is_file():
        version = re.search(
            r"ModelSim [^\n]*?([0-9]+\.[0-9]+[a-z]?) Compiler", log.read_text("utf8")
        )
        if version:
            info["simulator_version"] = version[1]
    if len(passing) == len(tests):
        import trace_report

        rows = passing["system"]
        info.update(
            engine=joint["engine"],
            validated=True,
            selected=1,
            max_error=0,
            status=f"{joint['engine']} · 3 个模块通过，整机 {len(rows)} 拍全部通过",
        )
        trace_report.prepare(info, rows, opts.get("detail"))
        info["analysis"]["sampled_transitions"] = len(
            {(r["fsm_before"], r["bit"]) for r in rows if r["x"] & 256}
        )
        if info["analysis"]["continuous_cycles"] < 201:
            info["status"] += " · 连续段不足201拍，未覆盖整机99回绕，请提高时序上限"
    else:
        errors = [
            m["name"] + "：" + m["error"]
            for m in info["modules"].values()
            if "error" in m
        ]
        info["status"] = (
            "仅生成设计，未运行仿真"
            if mode == "仅设计图"
            else "整机验收未通过 · " + " / ".join(errors)
        )
    try:
        info["files"] = figures(wd, info, passing, tests, mode)
    except Exception as exc:
        info["status"] += " · 绘图失败 " + str(exc)[:120]
    return info
