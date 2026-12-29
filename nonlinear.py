"""Bounded nonlinear transient experiments. No executable model output."""

import csv
import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import bench14
from bench14 import num, require

PARTS = """
电路用 parts 二维数组，每行 [器件名,节点...,数值或型号]。名=类型大写字母+1到4位数字。节点只用小写字母数字，地用字符串"0"。输入电压由宿主在 x 到地注入，禁止再接输入源。主测节点必须叫 out。支持以下行格式，均用 SI 数值：
["R1","x","a",1000] 同理 C、L，独立直流偏置 V 或 I。二极管 ["D1","阳极","阴极","signal"] 型号只可选 signal（开关二极管近似）、ideal、z5v1（稳压管近似）。运放 ["A1","同相","反相","输出","op"] 型号 op 表示压摆率有限的运放，fast 表示快速比较器，oc 表示开集电极输出须上拉。运放饱和电平由全局 rails 给定，无额外电源脚。开关 ["S1","正","负","控正","控负",中心电压,半回差]。禁止代码、公式、模板指令及用合成信号冒充输出。
"""
PLAN = (
    """
非线性模电优先采用 domain="nonlinear"，覆盖比较、整流、限幅、振荡、二极管非线性等，不能用线性 analog 冒充。多个独立非线性拓扑可返回 targets 最多8项。同一拓扑的多个工况合并到 jobs。每项给出 source、brief（电路约束、连接和测量含义，勿把历史测量当作目标）、domain、rails:[负饱和电平,正饱和电平]、slew(正数V/s)、jobs、mode。缺省工程模型参数请明确是假设。若要求复现或已提供完整电路图，mode="replay"，逐条从材料抄录 locked（按下列 parts 格式的数组）锁定连接及元件。找不到明确连接就标 mode="design" 给出候选等效设计或 skip，禁止捏造原图。全新设计 mode="design" 不提供 locked，在 brief 中写明给定参数，可用 fixed={"C1":1e-7} 锁定必须保持的 RLC 值。
"""
    + PARTS
    + """
jobs 每项必须有 drive、stop（总时间秒）、step（最大步长秒）、checks。drive 可为 ["dc",电压]、["sin",直流偏置,幅值,Hz]、["ramp",最低电压,最高电压]（从低到高再回低一个往返）、["pulse",低,高,Hz,占空比0到1]。可有 set={"R1":数值} 仅改变题目要求扫参的RLC。可有 watch=["节点"] 最多4个辅助测量节点。每项时长/步长约5000至50000。振荡器只能用直流激励，按不同控制电压各列一个job，osc=true，至少覆盖20个预期周期，采用物理合理的周期范围。相同测试条件可用顶层 defaults 对象继承公共字段，各job可覆盖。
checks 是独立验收条件数组，每行 ["指标",下限,上限]，不得为空，按物理原理给出区间，不把历史数据作为必须命中的值。指标只可选 min,max,pp,mean,rms,frequency(Hz),duty(高电平占比0..1),period,high_time,low_time,rise_time,fall_time,up(输入升高时输出过中点门限),down(输入降低时门限),width(两门限差绝对值),polarity(上扫翻转输出变化符号±1),edges(稳定翻转次数),first(输入升高第一次翻转门限),second(输入升高第二次翻转门限),slope_up,slope_down(V/s，下降取负),corr(输入输出相关系数)。辅助节点用 "节点.指标"。周期量需要完整8周期以上；慢扫使用 ramp；窗口上下界用 first 和 second。可附 job.reference={"frequency":数值} 等历史参考值仅用于对比。可附顶层 trend="frequency" 等要求各档该量严格递增。禁止省略材料中的明确指标。受限于指定积分斜率的三角或锯齿波按题目可附 integration={"r":欧姆,"c":法,"v":输入伏,"pp":峰峰值,"hz":频率} 作可行性核查。
"""
)
DESIGN = (
    PARTS
    + """
仅返回 {"parts":[...],"rationale":"设计依据及推导","limits":"适用范围"}。依公开指标自行选择拓扑及参数，给定元件名、值和测量节点必须一致。可选 tune={"R1":[候选值,...]} 给出至多两个可调阻容、每个至多5个标准值，由宿主在原始方案不达标时搜索。不得修改固定值或工况。电容应有真实充放电通路，自激振荡必须依靠反馈，不能用隐含振荡源。"""
)


def save(p, o):
    p.write_text(json.dumps(o, ensure_ascii=False, allow_nan=False, indent=2), "utf8")


def array():
    import science

    science.environment()
    import numpy as np

    return np


def node(n):
    require(
        isinstance(n, str)
        and re.fullmatch("0|[a-z][a-z0-9]{0,13}", n)
        and not n.startswith("rw"),
        "非法节点",
    )
    return n


def bounded(v, lo, hi):
    v = num(v)
    require(lo <= v <= hi, "数值超出可执行范围")
    return v


def jobs(s):
    items = s["jobs"]
    require(
        isinstance(items, list) and 1 <= len(items) <= 16, "每个目标支持 1~16 个工况"
    )
    require(
        s["mode"] in ("design", "replay") and s["brief"] and s["source"],
        "缺少模式、依据或题目",
    )
    if s.get("integration"):
        a = s["integration"]
        for k in ["r", "c", "pp", "hz", "v"]:
            bounded(a[k], 1e-15, 1e12)
        if num(a["r"]) * a["c"] * a["pp"] * a["hz"] >= a["v"]:
            raise ValueError(
                f"积分扫幅所需时间不小于周期，需放宽约束。忽略回扫时 C 上界 {a['v'] / (a['pp'] * a['r'] * a['hz']):.6g} F"
            )
    result = []
    for item in items:
        j = {**s.get("defaults", {}), **item}
        drive = j["drive"]
        kind = drive[0]
        require(
            len(drive) == {"dc": 2, "sin": 4, "ramp": 3, "pulse": 5}.get(kind),
            "激励格式错误",
        )
        for v in drive[1:]:
            bounded(v, -1e8, 1e8)
        if kind in ("sin", "pulse"):
            bounded(drive[3], 1e-3, 1e8)
        if kind == "pulse":
            bounded(drive[4], 0.005, 0.995)
        if kind == "ramp":
            require(drive[2] > drive[1], "往返电压范围无效")
        stop = bounded(j["stop"], 1e-9, 20)
        step = bounded(j["step"], 1e-12, 0.1)
        require(100 <= stop / step <= 100001, "采样步数应在100至100000之间")
        require(1 <= len(j["checks"]) <= 24, "缺少独立量测判据")
        for key, a, b in j["checks"]:
            require(isinstance(key, str) and num(a) <= num(b), "无效验收范围")
        requires_frequency = any(
            k.endswith(("frequency", "period")) for k, *_ in j["checks"]
        )
        if requires_frequency and (kind == "dc" or "自激" in s["brief"]):
            j["osc"] = True
        if j.get("osc"):
            require(
                kind == "dc"
                and any(
                    k.endswith("frequency") or k.endswith("period")
                    for k, *_ in j["checks"]
                ),
                "自激验证只接受直流输入且必须验频",
            )
        result.append(j)
    return result


def netlist(s, d, j, refine=0, start="zero", extend=1, method="gear"):
    parts = d["parts"]
    require(isinstance(parts, list) and 1 <= len(parts) <= 48, "电路元件数量不符")
    if s["mode"] == "replay":
        require(parts == s["locked"], "复现模式不允许改线或改值")
    lo, hi = s.get("rails", [-10, 10])
    require(-200 <= num(lo) <= 0 < num(hi) <= 200, "输出范围错误")
    sr = bounded(s.get("slew", 3e5), 1e2, 1e10)
    stop = j["stop"] * extend
    step = j["step"] / 2**refine
    kind, *arg = j["drive"]
    if kind == "dc":
        wave = str(num(arg[0]))
    elif kind == "sin":
        wave = "sin(" + " ".join(str(num(v)) for v in arg) + ")"
    elif kind == "ramp":
        wave = f"pwl(0 {arg[0]} {stop / 2} {arg[1]} {stop} {arg[0]})"
    else:
        a, b, f, duty = arg
        tr = min(step, 0.001 / f)
        wave = f"pulse({a} {b} 0 {tr} {tr} {duty / f - tr} {1 / f})"
    lines = [
        "ReportWriter nonlinear trial",
        "Vrwinput x 0 " + wave,
        ".model rwsignal D(is=2.5n n=1.75 rs=0.6 cjo=2p tt=4n)",
        ".model rwideal D(is=1e-9 n=0.08 rs=0.05)",
        ".model rwz5v1 D(is=1e-10 n=1.3 rs=2 bv=5.1 ibv=5m)",
    ]
    if s.get("zener_model", "knee") == "knee":
        lines[-1] = ".model rwzf D(is=1e-10 n=1.3 rs=2)"
    names = set()
    nodes = {}
    edges = {}
    controls = []
    currents = []
    for part in parts:
        name, *pins, v = part
        require(
            isinstance(name, str)
            and re.fullmatch("[RCLIVDAS][0-9]{1,4}", name)
            and name not in names,
            "元件名无效或重复",
        )
        names.add(name)
        k = name[0]
        if k == "S":
            center = bounded(pins.pop(), -200, 200)
        require(len(pins) == dict(S=4, A=3).get(k, 2), "引脚数量错误 " + name)
        for n in pins:
            node(n)
            nodes[n] = nodes.get(n, 0) + 1
        a, b = pins[:2]
        require(a != b or k == "A", "元件两端短接 " + name)
        for u in pins:
            edges.setdefault(u, set()).update(pins)
        if name in s.get("fixed", {}):
            require(v == s["fixed"][name], "锁定参数不符 " + name)
        if name in j.get("set", {}):
            require(k in "RLC", "只能扫描无源元件")
            require(
                name not in s.get("fixed", {}) or j["set"][name] == v,
                "不能扫描锁定参数",
            )
            v = j["set"][name]
        if k in "RLCVI":
            if k in "RLC":
                bounded(v, 1e-15, 1e12)
            else:
                bounded(v, -200, 200)
            lines.append(f"{name} {a} {b} {num(v)}")
        if k == "D":
            require(v in ("ideal", "signal", "z5v1"), "未登记的二极管模型")
            lines.extend([f"Vrw{name} {a} rw{name} 0", f"{name} rw{name} {b} rw{v}"])
            if v == "z5v1" and s.get("zener_model", "knee") == "knee":
                # Smooth reverse breakdown with 5.1 V knee / 10 ohm slope.
                z = f"(v({b})-v(rw{name})-5.1)"
                lines[-1] = f"{name} rw{name} {b} rwzf"
                lines.append(f"Bz{name} {b} rw{name} I=({z}+sqrt({z}*{z}+1e-8))/20")
            currents.append(f"i(vrw{name.lower()})")
        if k == "S":
            bounded(v, 0, 200)
            lines.extend(
                [
                    f".model rw{name} sw(ron=1 roff=1e10 vt={center} vh={v})",
                    name + " " + " ".join(pins) + f" rw{name}",
                ]
            )
        if k == "A":
            require(
                v in ("op", "fast", "oc") and pins[2] not in ("0", "x") and a != b,
                "运放端子或模型错误",
            )
            y = pins[2]
            controls.append((name, a, b, y, v))
            if v == "oc":
                lines.extend(
                    [
                        f".model rw{name} sw(ron=10 roff=1e10 vt=0 vh=1u)",
                        f"Srw{name} {y} 0 {b} {a} rw{name}",
                    ]
                )
                continue
            # Finite DC gain, dominant pole, rate-limited capacitor current and bounded swing.
            rate = sr if v == "op" or "slew" in s else 2e8
            gb = 6e5 if v == "op" else 4e7
            intnode = "rw" + name
            err = f"(v({a})-v({b})-v({intnode})/100000)"
            flow = f"{rate}*tanh({2 * math.pi * gb / rate}*{err})"
            lines.extend(
                [
                    f"Brw{name} 0 {intnode} I=1e-9*({flow}-1e9*(max(v({intnode})-({hi}),0)+min(v({intnode})-({lo}),0)))",
                    f"Crw{name} {intnode} 0 1n",
                    f"Rrw{name} {intnode} 0 1e12",
                    f"Blim{name} {y} 0 V=min({hi},max(({lo}),v({intnode})))",
                ]
            )
    require(
        set(j.get("set", {})) <= names and set(s.get("fixed", {})) <= names,
        "扫描或锁定对象不存在",
    )
    require({"0", "x", "out"} <= nodes.keys(), "输入、输出或地缺失")
    for n, c in nodes.items():
        require(
            c > 1 or n in ("x", "0", "out") or any(n == p[3] for p in controls),
            "悬空节点 " + n,
        )
    seen = {"x"}
    for _ in range(len(nodes)):
        seen.update(*(edges[n] - {"0"} for n in list(seen)))
    require("out" in seen, "输入与输出隔离")
    for name, a, b, y, v in controls:
        if v == "oc":
            require(
                any(
                    p[0].startswith("R") and y in p[1:3] and "0" not in p[1:3]
                    for p in parts
                ),
                "开集电极输出缺上拉",
            )
    watch = list(dict.fromkeys(["x", "out"] + j.get("watch", [])))
    require(
        len(watch) <= 6 and all(n in nodes and n != "0" for n in watch),
        "测量节点不存在或过多",
    )
    if start == "perturb":
        cap = next((p for p in parts if p[0].startswith("C")), None)
        require(cap is not None, "无可扰动的积分节点")
        lines.append(
            ".ic v(" + next(n for n in cap[1:3] if n not in ("0", "x")) + ")=0.001"
        )
    require(method in ("gear", "trap"), "未知求解方式")
    lines.extend(
        [
            f".options method={method} reltol=1e-5 itl4=200",
            ".control",
            "set noaskquit",
            "set wr_singlescale",
            "set numdgt=12",
            f"tran {step} {stop} 0 {step}" + (" uic" if start != "op" else ""),
            "wrdata data.txt " + " ".join([f"v({n})" for n in watch] + currents),
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )
    return "\n".join(lines), ["time"] + watch + currents


def run(t, folder, net, cols, stop, tool):
    if tool.name.lower() != "powershell.exe" or "reltol=1e-5" not in net:
        return _trial(t, folder, net, cols, stop, tool)
    # A fresh instance can fail on the same deck on different runs. First
    # retry unchanged, then adjust solver tolerance once. Never move criteria.
    for attempt in range(3):
        if t.run.cancel_requested:
            raise InterruptedError
        deck = net if attempt < 2 else net.replace("reltol=1e-5", "reltol=1e-4")
        try:
            return _trial(t, folder, deck, cols, stop, tool)
        except ValueError:
            log = folder / "simulation.log"
            if (
                attempt == 2
                or not log.is_file()
                or b"internal simulation error" not in log.read_bytes().lower()
            ):
                raise
            prefix = "failed-" if attempt == 0 else "failed-2-"
            for f in (log, folder / "network.cir"):
                f.replace(folder / (prefix + f.name))
            time.sleep(1.0 + attempt)


def _trial(t, folder, net, cols, stop, tool):
    np = array()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "network.cir").write_text(net, "ascii")
    key = hashlib.sha256(
        (net + str(tool) + str(tool.stat().st_mtime_ns) + str(cols)).encode()
    ).hexdigest()
    cache = t.work_dir / "transient-cache" / key
    hit = False
    ms = tool.name.lower() == "powershell.exe"
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        src = cwd / "data.txt"
        log = cwd / "run.log"
        if (
            not ms
            and (cache / "digest").is_file()
            and (cache / "data.txt").is_file()
            and (cache / "run.log").is_file()
        ):
            for p in [src, log]:
                shutil.copyfile(cache / p.name, p)
            hit = (
                hashlib.sha256(src.read_bytes() + log.read_bytes()).hexdigest()
                == (cache / "digest").read_text()
            )
        if ms:
            import multisim16

            try:
                deck = multisim16.execute(t, cwd, net, cols, tool, log)
                (folder / "network.cir").write_text(deck, "ascii")
            finally:
                if (cwd / "network.cir").is_file():
                    shutil.copyfile(cwd / "network.cir", folder / "network.cir")
                if log.exists():
                    shutil.copyfile(log, folder / "simulation.log")
        elif not hit:
            (cwd / "network.cir").write_text(net, "ascii")
            with log.open("wb") as stream:
                proc = subprocess.Popen(
                    [str(tool), "-n", "-b", "network.cir"],
                    cwd=cwd,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                begin = time.monotonic()
                try:
                    while proc.poll() is None:
                        if t.run.cancel_requested:
                            raise InterruptedError
                        require(
                            time.monotonic() - begin < 20
                            and log.stat().st_size < 2e6
                            and (not src.exists() or src.stat().st_size < 48e6),
                            "仿真超时或输出越界",
                        )
                        time.sleep(0.04)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
                    shutil.copyfile(log, folder / "simulation.log")
                require(proc.returncode == 0, "仿真器执行失败")
        shutil.copyfile(log, folder / "simulation.log")
        require(
            src.is_file()
            and src.stat().st_size < 48e6
            and not re.search(
                r"(?im)aborted|time.?step too small|^\s*(fatal|error)",
                log.read_text("utf8", errors="ignore"),
            ),
            "求解失败或未收敛",
        )
        arr = np.loadtxt(src, ndmin=2)
        require(
            arr.shape[1] == len(cols)
            and 100 <= len(arr) <= 420000
            and np.isfinite(arr).all()
            and np.all(np.diff(arr[:, 0]) > 0)
            and math.isclose(arr[-1, 0], stop, rel_tol=1e-6),
            "原始数据缺列、截断或时基异常",
        )
        if not hit and not ms:
            cache.mkdir(parents=True, exist_ok=True)
            for p in [src, log]:
                shutil.copyfile(p, cache / p.name)
            (cache / "digest").write_text(
                hashlib.sha256(src.read_bytes() + log.read_bytes()).hexdigest()
            )
        import gzip

        with gzip.open(
            folder / "trace.csv.gz", "wt", encoding="ascii", newline="", compresslevel=2
        ) as f:
            f.write(",".join(cols) + "\n")
            np.savetxt(f, arr, delimiter=",", fmt="%.12g")
        return dict(zip(cols, arr.T)), hit


def measure(data, j):
    np = array()
    ramp = j["drive"][0] == "ramp"
    t = data["time"]
    cut = t[-1] * (0.002 if ramp else 0.2 if j["drive"][0] == "dc" else 0.1)
    use = t >= cut
    t = t[use]
    x = data["x"][use]
    metrics = {}
    for key, value in data.items():
        if key in ("x", "time"):
            continue
        y = value[use]
        prefix = "" if key == "out" else key + "."

        def put(name, val):
            if math.isfinite(val):
                metrics[prefix + name] = float(val)

        lo, hi = min(y), max(y)
        span = hi - lo
        put("min", lo)
        put("max", hi)
        put("pp", span)
        dt = np.diff(t)
        avg = lambda v: np.sum((v[:-1] + v[1:]) * 0.5 * dt) / (t[-1] - t[0])
        mean = avg(y)
        put("mean", mean)
        put("rms", math.sqrt(avg(y * y)))
        if span < 1e-7:
            put("edges", 0)
            continue
        if np.ptp(x) > 1e-8:
            dx = x - avg(x)
            dy = y - mean
            den = math.sqrt(avg(dx * dx) * avg(dy * dy))
            if den:
                put("corr", max(-1, min(1, avg(dx * dy) / den)))

        def crossings(level, direction):
            above = y >= level
            ii = np.flatnonzero(
                (~above[:-1] & above[1:])
                if direction > 0
                else (above[:-1] & ~above[1:])
            )
            return t[ii] + (level - y[ii]) * dt[ii] / (y[ii + 1] - y[ii])

        mid = (lo + hi) / 2
        up = crossings(mid, 1)
        down = crossings(mid, -1)
        events = np.sort(np.r_[up, down])
        put("edges", len(events))
        put(
            "duty",
            np.diff(np.r_[t[0], events, t[-1]])[0 if y[0] >= mid else 1 :: 2].sum()
            / (t[-1] - t[0]),
        )
        if not ramp and len(up) > 1 and span >= 1e-4:
            periods = np.diff(up)
            period = periods.mean()
            put("cycles", len(periods))
            put("period", period)
            put("frequency", 1 / period)
            put("cv", periods.std() / period)
            put("high_time", period * metrics[prefix + "duty"])
            put("low_time", period * (1 - metrics[prefix + "duty"]))
            if len(down) > 1:
                put("alt_frequency", 1 / np.median(np.diff(down)))
        for name, sign in [("rise", 1), ("fall", -1)]:
            a = crossings(mid - sign * 0.4 * span, sign)
            b = crossings(mid + sign * 0.4 * span, sign)
            if not len(a) or not len(b):
                continue
            ii = np.searchsorted(b, a)
            times = b[ii[ii < len(b)]] - a[ii < len(b)]
            if len(times) and min(times) > 0:
                delta = float(np.median(times))
                put(name + "_time", delta)
                put(
                    "slope_up" if sign == 1 else "slope_down", sign * 0.8 * span / delta
                )
        if ramp and len(events):
            forward = events[events < t[-1] / 2]
            back = events[events > t[-1] / 2]
            if len(forward):
                put("polarity", 1 if forward[0] in up else -1)
                put("first", np.interp(forward[0], t, x))
                if len(forward) > 1:
                    put("second", np.interp(forward[1], t, x))
                if len(forward) == len(back) == 1:
                    u = np.interp(forward[0], t, x)
                    v = np.interp(back[0], t, x)
                    put("up", u)
                    put("down", v)
                    put("width", abs(u - v))
    return metrics


def validate(j, m, prior):
    issues = []
    for k, a, b in j["checks"]:
        if k not in m:
            issues.append(k + " 缺少有效测量")
        elif not a <= m[k] <= b:
            issues.append(f"{k}={m[k]:.6g} 超出 [{a},{b}]")
    if j.get("osc"):
        if m.get("cycles", 0) < 8:
            issues.append("稳态周期不足8个")
        if m.get("cv", 1) > 0.01:
            issues.append("周期变异系数超限")
        if not math.isclose(
            m.get("frequency", 0), m.get("alt_frequency", -1), rel_tol=0.01
        ):
            issues.append("正反边沿测频不一致")
    stability = []
    for k in set([k for k, *_ in j["checks"]] + ["frequency", "pp"]):
        if k not in m and k not in prior:
            continue
        metric = k.split(".")[-1]
        if metric not in (
            "up",
            "down",
            "first",
            "second",
            "frequency",
            "period",
            "pp",
            "duty",
            "mean",
            "max",
            "min",
            "width",
        ):
            continue
        scale = (
            0.002
            if metric in ("up", "down", "first", "second")
            else max(
                abs(m.get(k, 0)) * 0.005,
                1e-10 if metric in ("frequency", "period") else 0.002,
            )
        )
        if k not in m or k not in prior or abs(m[k] - prior[k]) > scale:
            stability.append(k + " 对步长敏感")
    return issues, stability


def evaluate(t, folder, s, d, j, tool, start="zero"):
    history = []
    prev = None
    extension = 1
    # Consecutive successful grids are required. A solver error is never a pass.
    for level in range(4):
        if t.run.cancel_requested:
            raise InterruptedError
        target = folder / f"grid-{level}"
        net, cols = netlist(s, d, j, level, start, extension)
        if j["stop"] * extension / j["step"] * 2**level > 350001:
            break
        try:
            data, hit = run(t, target, net, cols, j["stop"] * extension, tool)
            m = measure(data, j)
        except InterruptedError:
            raise
        except ValueError as e:
            history.append(dict(grid=level, error=str(e)))
            if level >= 2:
                break
            continue
        history.append(
            dict(
                grid=level,
                solver_retry=(target / "failed-simulation.log").exists(),
                samples=len(data["time"]),
                cache=hit,
                step=j["step"] / 2**level,
            )
        )
        if (
            level == 0
            and j.get("osc")
            and 2 <= m.get("cycles", 0) < 8
            and j["stop"] / j["step"] < 40000
        ):
            extension = 2
            continue
        if prev is not None:
            issues, unstable = validate(j, m, prev)
            selected = dict(
                grid=level,
                extension=extension,
                metrics=m,
                issues=issues,
                unstable=unstable,
                history=history,
                start=start,
                passed=not issues and not unstable,
                delta={
                    k: m[k] - num(v)
                    for k, v in j.get("reference", {}).items()
                    if k in m
                },
            )
            if not unstable or level >= 2:
                return selected, data
        prev = m
    return locals().get(
        "selected",
        dict(
            passed=False,
            history=history,
            metrics={},
            issues=["未完成两次有效求解"],
            unstable=["未确认收敛"],
        ),
    ), None


def propose(t, opts, wd, s, i, feedback):
    import experiment

    public = {k: s[k] for k in ("brief", "rails", "slew", "fixed") if k in s}
    public["ports"] = sorted({n for j in jobs(s) for n in j.get("watch", [])})
    public["sweep"] = sorted({k for j in jobs(s) for k in j.get("set", {})})
    with tempfile.TemporaryDirectory() as private:
        return experiment.ask(
            t,
            opts,
            "非线性设计" if i == 1 else "非线性修订",
            experiment.RULES + DESIGN + experiment.encode(public) + feedback,
            Path(private),
        )


def candidates(d, s, js):
    import itertools

    yield d
    tune = d.get("tune") or {}
    if not tune or s["mode"] == "replay":
        return
    locked = set(s.get("fixed", {})).union(*(set(j.get("set", {})) for j in js))
    require(len(tune) <= 2 and not (set(tune) & locked), "扫描或锁定的参数不可调优")
    for k, vs in tune.items():
        require(
            k in [p[0] for p in d["parts"] if p[0][0] in "RC"] and 1 <= len(vs) <= 5,
            "仅支持一至两个阻容候选表",
        )
        for v in vs:
            bounded(v, 1e-15, 1e12)
    for vs in itertools.islice(itertools.product(*tune.values()), 8):
        values = dict(zip(tune, vs))
        parts = [[*p[:-1], values.get(p[0], p[-1])] for p in d["parts"]]
        if parts != d["parts"]:
            yield dict(
                d,
                parts=parts,
                adjusted=values,
                rationale="宿主在允许范围内调整阻容，最终数值见元件表",
            )


def summary(res, js):
    rows = []
    for j, r in zip(js, res):
        m = r["metrics"]
        wanted = {
            "frequency",
            "min",
            "max",
            "pp",
            "width",
            "up",
            "down",
            "period",
            "first",
            "second",
            "polarity",
            "cycles",
            "duty",
            "rise_time",
            "fall_time",
            "cv",
        } | {k for k, *_ in j["checks"]}
        row = dict(
            input=j["drive"],
            setting=j.get("set", {}),
            stop=j["stop"],
            passed=r["passed"],
            problems=r["issues"] + r["unstable"],
            metrics={k: float(f"{v:.7g}") for k, v in m.items() if k in wanted},
        )
        if j.get("reference"):
            row.update(reference=j["reference"], difference=r.get("delta"))
        if r.get("initial_test"):
            row["initial_test"] = r["initial_test"]
        if r.get("sensitivity"):
            row["sensitivity"] = r["sensitivity"]
        if r.get("cross"):
            row["cross"] = r["cross"]
            if r.get("cross_retry"):
                row["cross_retry"] = r["cross_retry"]
        if r.get("supplement"):
            row["slow_scan"] = r["supplement"]
        rows.append(row)
    return rows


def evaluate_set(t, opts, folder, s, d, js, tool):
    res = []
    views = []
    for ix, j in enumerate(js, 1):
        t.run.add("app", f"非线性工况 {ix}/{len(js)} · {j['drive'][0]}")
        p = folder / f"case-{ix}"
        r, data = evaluate(t, p, s, d, j, tool)
        if (
            j["drive"][0] == "ramp"
            and not r["passed"]
            and "width" in r["metrics"]
            and j["stop"] <= 0.2
        ):
            # Keep the dynamic verdict intact; this is an additional experiment.
            slow = dict(j, stop=j["stop"] * 100, step=j["step"] * 100)
            extra, _ = evaluate(t, p / "slow", s, d, slow, tool)
            r["supplement"] = {
                k: extra["metrics"].get(k) for k in ("up", "down", "width")
            }
            r["supplement"].update(stop=slow["stop"], passed=extra["passed"])
        if j.get("osc") and (not r["passed"] or opts.get("strategy") == "质量优先"):
            kind = "op" if r["passed"] else "perturb"
            try:
                test, _ = evaluate(t, p / "initial", s, d, j, tool, kind)
                r["initial_test"] = dict(
                    start=kind,
                    passed=test["passed"],
                    hz=test["metrics"].get("frequency"),
                )
            except ValueError as e:
                r["initial_test"] = dict(start=kind, error=str(e))
        if r["passed"] and opts.get("strategy") == "质量优先" and ix == 1:
            passive = next(
                (
                    q
                    for q in d["parts"]
                    if q[0].startswith(("R", "C")) and q[0] not in j.get("set", {})
                ),
                None,
            )
            if passive:
                r["sensitivity"] = []
                for idx, scale in enumerate([0.99, 1.01]):
                    trial = dict(
                        j, set={**j.get("set", {}), passive[0]: passive[-1] * scale}
                    )
                    try:
                        test, _ = evaluate(t, p / f"tol-{idx}", s, d, trial, tool)
                        r["sensitivity"].append(
                            dict(
                                component=passive[0],
                                scale=scale,
                                passed=test["passed"],
                                metrics={
                                    k: test["metrics"].get(k) for k, *_ in j["checks"]
                                },
                            )
                        )
                    except InterruptedError:
                        raise
                    except Exception as exc:
                        r["sensitivity"].append(dict(error=str(exc)[:80]))
        if (
            data is not None
            and opts.get("sim_cross")
            and tool.name.lower() != "powershell.exe"
        ):
            import multisim16

            other = multisim16.helper()
            if not other:
                r["cross"] = "未安装自动化接口"
            else:
                try:
                    ext = r.get("extension", 1)
                    net, cols = netlist(s, d, j, r.get("grid", 1), extend=ext)
                    alt, _ = run(t, p / "cross", net, cols, j["stop"] * ext, other)
                    if (p / "cross/failed-simulation.log").is_file():
                        r["cross_retry"] = (
                            "独立实例重试后将 reltol 调至 1e-4"
                            if (p / "cross/failed-2-simulation.log").is_file()
                            else "独立实例按原参数重试"
                        )
                    m = measure(alt, j)
                    bad, _ = validate(j, m, m)
                    for k, *_ in j["checks"]:
                        if (
                            k in m
                            and k in r["metrics"]
                            and not math.isclose(
                                m[k],
                                r["metrics"][k],
                                rel_tol=0.03,
                                abs_tol=0.005
                                if k
                                in (
                                    "up",
                                    "down",
                                    "mean",
                                    "min",
                                    "max",
                                    "first",
                                    "second",
                                )
                                else 1e-9,
                            )
                        ):
                            bad.append(k)
                    r["cross"] = (
                        "Multisim 一致"
                        if not bad
                        else "Multisim 差异 " + str(bad)[:150]
                    )
                    save(p / "cross" / "metrics.json", m)
                    if bad:
                        r["issues"].append(r["cross"])
                        r["passed"] = False
                except InterruptedError:
                    raise
                except Exception as e:
                    r["cross"] = "Multisim 未验证 " + str(e)[:80]
        save(p / "metrics.json", r)
        res.append(r)
        if data is not None:
            stride = max(1, len(data["time"]) // 15000)
            views.append((ix, j, {k: a[::stride].copy() for k, a in data.items()}))
    if s.get("trend"):
        k = s["trend"]
        for a, b in zip(res, res[1:]):
            if not (
                k in a["metrics"]
                and k in b["metrics"]
                and b["metrics"][k] > a["metrics"][k]
            ):
                b["issues"].append(str(k) + " 未随工况严格递增")
                b["passed"] = False
    return res, views


def solve(t, opts, wd, s):
    import multisim16
    from experiment import encode

    wd.mkdir(exist_ok=True)
    selected = opts.get("lab_mode", "自动")
    info = dict(
        domain="nonlinear",
        general=True,
        validated=False,
        source=s.get("source", ""),
        brief=s.get("brief", ""),
        attempts=[],
        files={},
        engine="未执行",
        status="未验证",
        model="参数化等效模型，非厂商器件宏模型",
        intent=s.get("mode"),
    )
    if "zener_model" not in s:
        s = dict(s, zener_model="knee")
    if selected in ("本地求解", "关闭", "ModelSim"):
        return dict(info, status="指定模式不支持非线性 SPICE 瞬态")
    tool = multisim16.helper() if selected == "Multisim" else bench14.spice()
    if selected != "仅设计图" and not tool:
        return dict(info, status="未发现所选非线性仿真器，未用线性结果替代")
    if opts.get("circuit_mode") == "锁定复现" and s.get("mode") != "replay":
        return dict(info, status="未提取完整原图，无法锁定复现")
    if opts.get("circuit_mode") == "自主设计" and s.get("mode") != "design":
        return dict(info, status="题意与自主设计模式不一致")
    require(s["zener_model"] in ("junction", "knee"), "稳压管模型无效")
    js = jobs(s)
    require(sum(j["stop"] / j["step"] for j in js) < 1.3e6, "单目标采样预算过大")
    ms = selected == "Multisim"
    info["engine"] = "Multisim" if ms else "ngspice"
    info["assumptions"] = dict(
        rails=s.get("rails", [-10, 10]),
        slew=s.get("slew", 3e5),
        fast_slew=s.get("slew", 2e8),
        diodes=s.get("zener_model", "junction"),
        initial="zero / uic",
    )
    seen = set()
    feedback = ""
    best = None
    attempts = 1 if s["mode"] == "replay" else 3
    for i in range(1, attempts + 1):
        if t.run.cancel_requested:
            raise InterruptedError
        record = {"attempt": i}
        info["attempts"].append(record)
        try:
            d = (
                {
                    "parts": s["locked"],
                    "rationale": "按材料中识别的节点清单锁定复现，器件使用工程等效模型",
                }
                if s["mode"] == "replay"
                else propose(t, opts, wd, s, i, feedback)
            )
            save(wd / f"design-{i}.json", d)
            if encode(d["parts"]) in seen:
                record["error"] = "未改变电路，停止"
                break
            seen.add(encode(d["parts"]))
            for n, candidate in enumerate(candidates(d, s, js)):
                folder = wd / f"attempt-{i}" / f"variant-{n}"
                for j in js:
                    netlist(s, candidate, j)
                folder.mkdir(parents=True, exist_ok=True)
                save(folder / "design.json", candidate)
                if selected == "仅设计图":
                    info.update(
                        engine="仅设计", design=candidate, status="仅设计，未运行"
                    )
                    info["files"] = draw(wd, candidate, [], [])
                    return info
                res, views = evaluate_set(t, opts, folder, s, candidate, js, tool)
                errors = [
                    f"工况{idx} " + bad
                    for idx, r in enumerate(res, 1)
                    for bad in r["issues"] + r["unstable"]
                ]
                score = (sum(r["passed"] for r in res), -len(errors))
                record.update(
                    total=len(js),
                    failed=len(res) - score[0],
                    first=errors[:1],
                    variants=n + 1,
                )
                if not best or score > best[0]:
                    best = (score, i, n, candidate, res, views, folder)
                if score[0] == len(js):
                    break
                feedback = (
                    "\n上一方案与反例 "
                    + encode(candidate)[:1900]
                    + str(errors[:2])
                    + "。保持题设约束，仅修订设计。"
                )
            if best and best[0][0] == len(js):
                break
        except InterruptedError:
            raise
        except Exception as e:
            record["error"] = str(e)[:240]
            feedback = "\n上次设计问题 " + record["error"]
            if isinstance(e, (OSError, RuntimeError)) or "预算" in feedback:
                break
    if not best:
        return dict(
            info,
            status="未验证 · " + str(info["attempts"][-1].get("error", "无有效记录")),
        )
    (passed, _), i, n, d, res, views, folder = best
    short = summary(res, js)
    info.update(
        design=d,
        selected=i,
        variant=n,
        validated=passed == len(js),
        measurements=short,
        trace=(folder / "summary.csv").relative_to(wd).as_posix(),
        evidence_kind="工程等效瞬态仿真",
    )
    info["status"] = f"{info['engine']} 等效仿真 {passed}/{len(js)} 工况通过"
    if passed != len(js):
        info["status"] += " · " + next(
            (e for r in short for e in r["problems"]), "未验证"
        )
    if (
        s.get("trend")
        and len(js) > 2
        and len({j["drive"][1] for j in js}) > 1
        and all(
            j["drive"][0] == "dc" and s["trend"] in r["metrics"]
            for r, j in zip(res, js)
        )
    ):
        np = array()
        xs = np.array([j["drive"][1] for j in js])
        ys = np.array([r["metrics"][s["trend"]] for r in res])
        slope, intercept = np.polyfit(xs, ys, 1)
        residual = ys - (slope * xs + intercept)
        info["fit"] = dict(
            metric=s["trend"],
            slope=float(slope),
            intercept=float(intercept),
            max_residual=float(max(abs(residual))),
            r2=float(1 - np.sum(residual**2) / np.sum((ys - ys.mean()) ** 2))
            if np.ptp(ys) > 0
            else None,
        )
    if opts.get("sim_cross") and not ms:
        info["cross_validated"] = all(r.get("cross") == "Multisim 一致" for r in res)
        info["cross_status"] = (
            f"Multisim 一致 {sum(r.get('cross') == 'Multisim 一致' for r in res)}/{len(res)}"
        )
    save(folder / "results.json", res)
    fields = sorted({k for r in res for k in r["metrics"]})
    with (folder / "summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "passed", "drive", "grid", *fields])
        for ix, (j, r) in enumerate(zip(js, res), 1):
            w.writerow(
                [
                    ix,
                    r["passed"],
                    str(j["drive"]),
                    r.get("grid"),
                    *[r["metrics"].get(k, "") for k in fields],
                ]
            )
    if info["validated"]:
        keys = (
            ["min", "max", "pp", "frequency"]
            if not any("up" in r["metrics"] for r in res)
            else ["min", "max", "up", "down", "width"]
        )
        if any("second" in r["metrics"] for r in res):
            keys = ["min", "max", "first", "second"]
        rows = [
            [
                "序号",
                "输入 / V 或 Hz",
                *[
                    {
                        "min": "最低 / V",
                        "max": "最高 / V",
                        "pp": "峰峰 / V",
                        "frequency": "频率 / Hz",
                        "up": "上扫 / V",
                        "down": "下扫 / V",
                        "width": "回差 / V",
                        "first": "边界1 / V",
                        "second": "边界2 / V",
                    }[k]
                    for k in keys
                ],
            ]
        ]
        for ix, (j, r) in enumerate(zip(js, res), 1):
            drive = j["drive"]
            lab = {"ramp": "扫压", "dc": str(drive[1]) + " V"}.get(
                drive[0], str(drive[-1] if len(drive) == 4 else drive[-2]) + " Hz"
            )
            rows.append(
                [
                    str(ix),
                    lab,
                    *[
                        f"{r['metrics'][k]:.5g}"
                        if k in r["metrics"]
                        and not (
                            k == "frequency"
                            and (
                                drive[0] == "ramp"
                                or drive[0] == "sin"
                                and r["metrics"]["pp"] < 0.01
                            )
                        )
                        else "—"
                        for k in keys
                    ],
                ]
            )
        info["samples"] = dict(
            rows=rows,
            indices=list(range(1, len(rows))),
            total=len(res),
            legend="序号对应附件中的工况，— 表示未适用",
        )
    try:
        info["files"] = draw(wd, d, views, short)
    except Exception as e:
        info["status"] += " · 绘图异常 " + str(e)[:80]
    return info


def draw(wd, d, views, short):
    import science

    with science.LOCK:
        np = array()
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from matplotlib.patches import Arc, Polygon

        blue, orange, ink, green = "#086481", "#c7461b", "#162e47", "#338454"

        def fig(h):
            f = Figure(figsize=(10, h), dpi=175, layout="constrained")
            FigureCanvasAgg(f)
            return f

        parts = d["parts"]
        nc = 2 if len(parts) > 5 else 1
        nr = math.ceil(len(parts) / nc)
        f = fig(max(2.3, nr * 0.99))
        ax = f.subplots()
        ax.axis("off")
        ax.set(xlim=(0, 10 * nc), ylim=(0, nr))
        for i, (name, *pins, v) in enumerate(parts):
            k = name[0]
            x = i // nr * 10
            y = nr - i % nr - 0.54

            def wire(xs, ys):
                ax.plot(np.add(xs, x), np.add(ys, y), color=ink, lw=1.35)

            def label(u, h, s, color=ink, fs=10):
                ax.text(
                    x + u, y + h, s, va="center", ha="center", color=color, fontsize=fs
                )

            def tag(u, h, n):
                label(u, h, n, blue, min(11, 30 / max(1, len(n)) + 5))

            def poly(points):
                ax.add_patch(
                    Polygon(
                        [(x + a, y + b) for a, b in points],
                        ec=ink,
                        fc="#e3f2f6",
                        lw=1.25,
                    )
                )

            if k == "A":
                poly([(4, -0.34), (4, 0.34), (5.85, 0)])
                for off, sign, n in [(0.15, "+", pins[0]), (-0.15, "−", pins[1])]:
                    wire([2.5, 4], [off, off])
                    label(4.33, off, sign)
                    tag(1.5, off, n)
                wire([5.85, 7.2], [0, 0])
                tag(8.45, 0, pins[2])
                label(5.9, 0.34, name + " / " + v, orange)
                continue
            tag(1.5, 0, pins[0])
            tag(8.45, 0, pins[1])
            wire([2.6, 4], [0, 0])
            wire([6, 7.2], [0, 0])
            if k == "R":
                wire(
                    np.linspace(4, 6, 9),
                    [0] + [0.105 * (-1) ** i for i in range(7)] + [0],
                )
            elif k == "C":
                for u, b in ((4, 4.85), (6, 5.15)):
                    wire([u, b], [0, 0])
                    wire([b, b], [-0.17, 0.17])
            elif k == "L":
                for a in range(4):
                    ax.add_patch(
                        Arc(
                            (x + 4.25 + a * 0.5, y),
                            0.5,
                            0.3,
                            theta1=0,
                            theta2=180,
                            ec=ink,
                        )
                    )
            elif k == "D":
                poly([(4.3, -0.2), (4.3, 0.2), (5.65, 0)])
                wire([4, 4.3], [0, 0])
                wire([5.65, 6], [0, 0])
                wire([5.65, 5.65], [-0.2, 0.2])
                label(5, -0.31, "A    →    K", blue, 9)
            elif k == "S":
                wire([4, 6], [0, 0.16])
                label(5, -0.26, "ctrl " + pins[2] + " / " + pins[3])
            else:
                poly([(4, 0), (5, 0.21), (6, 0), (5, -0.21)])
                label(5, 0, "+  −" if k == "V" else "→")
            units = {"R": "Ω", "C": "F", "L": "H", "V": "V", "I": "A"}
            desc = (
                f"{v:.5g} {units[k]}"
                if k in units
                else (f"vt={pins[-1]}, vh={v}" if k == "S" else v)
            )
            label(5, 0.335, name + "  " + desc, orange)
        f.savefig(wd / "circuit.png")
        files = {"circuit": "模型接线图（同名节点相连，x 为输入，0 为地）"}
        if not views:
            return files
        shown = (
            views if len(views) <= 3 else [views[0], views[len(views) // 2], views[-1]]
        )
        f = fig(2.25 * len(shown) + 0.45)
        axes = f.subplots(len(shown), 2, squeeze=False)
        for (i, j, a), (left, right) in zip(shown, axes):
            t = a["time"]
            m = short[i - 1]["metrics"]
            mask = t >= 0
            ramp = j["drive"][0] == "ramp"
            if not ramp and m.get("frequency") and m.get("pp", 0) > 0.001:
                mask = t > t[-1] - 3.2 / m["frequency"]
            for k, col in [
                ("x", orange),
                ("out", blue),
                *[(n, c) for n, c in zip(j.get("watch", []), [green, "#704089"])],
            ]:
                left.plot(t[mask] * 1000, a[k][mask], label=k, color=col, lw=1.3)
            left.set_title(
                f"#{i}    " + str(j["drive"][0]) + "    " + str(j["drive"][1:]),
                fontsize=10,
            )
            left.set(xlabel="Time (ms)", ylabel="Voltage (V)")
            left.legend(fontsize=8, ncol=4, loc="upper right")
            if j["drive"][0] == "dc":
                right.plot(t * 1000, a["out"], lw=0.75, color=blue)
                right.set(xlabel="Time (ms)", ylabel="Output (V)", title="Full record")
            else:
                xs = a["x"][mask]
                ys = a["out"][mask]
                right.plot(xs, ys, lw=1.2, color=blue)
                for ix in [len(xs) // 6, 2 * len(xs) // 3]:
                    b = min(ix + max(1, len(xs) // 40), len(xs) - 1)
                    right.annotate(
                        "",
                        (xs[b], ys[b]),
                        (xs[ix], ys[ix]),
                        arrowprops=dict(arrowstyle="->", color=orange, lw=1.6),
                    )
                right.set(xlabel="Input (V)", ylabel="Output (V)", title="X–Y")
            for axis in (left, right):
                axis.grid(alpha=0.22)
                axis.margins(y=0.15)
        f.savefig(wd / "wave.png")
        files["wave"] = (
            "瞬态响应与轨迹（工况 " + "、".join(str(v[0]) for v in shown) + "）"
        )
        if len(short) >= 3 and all(
            r["input"][0] == "dc" and r["metrics"].get("frequency") for r in short
        ):
            xs = [r["input"][1] for r in short]
            ys = [r["metrics"]["frequency"] for r in short]
            if len(set(xs)) < 3:
                return files
            f = fig(4.3)
            ax, b = f.subplots(2, 1, sharex=True, height_ratios=[2, 1])
            coef = np.polyfit(xs, ys, 1)
            pred = np.polyval(coef, xs)
            ax.plot(xs, ys, "o-", color=blue, label="Transient")
            ax.plot(xs, pred, "--", color=green, label="Linear fit")
            if all("frequency" in r.get("reference", {}) for r in short):
                ax.plot(
                    xs,
                    [r["reference"]["frequency"] for r in short],
                    "s:",
                    color=orange,
                    label="Prior records",
                )
            b.plot(xs, ys - pred, "o-", color=blue)
            b.axhline(0, color=ink, lw=0.7)
            ax.set_ylabel("Frequency (Hz)")
            ax.legend()
            b.set(xlabel="Control (V)", ylabel="Residual (Hz)")
            ax.grid(alpha=0.25)
            b.grid(alpha=0.25)
            f.savefig(wd / "sweep.png")
            files["sweep"] = "控制电压与振荡频率、线性拟合及残差"
        return files
