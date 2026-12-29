"""Host-owned experiments. No user-supplied script, path or command is executed."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import trace_report

TOOLS = Path(__file__).resolve().parent / "tools" / "logic"
TITLES = {
    "divide": "JK 与 D 二分频接线",
    "div": "二分频功能仿真",
    "right": "模八计数与八路输出功能仿真",
    "control": "可逆计数器逻辑接线",
    "dir": "换向功能仿真",
    "jk": "JK 功能仿真",
}


def discover(name):
    # Avoid resolving executables from a task or from a changed working directory.
    for entry in os.get_exec_path():
        folder = Path(entry.strip('"'))
        if not folder.is_absolute():
            continue
        exe = folder / (name + (".exe" if os.name == "nt" else ""))
        if exe.is_file():
            return exe.resolve()


def trace_check(path):
    """Independently recompute the synchronous and ripple steady-state trajectories."""
    import csv

    with path.open(encoding="ascii", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 341:
        raise ValueError("采样不完整")
    reverse = 0
    for i, row in enumerate(rows):
        if int(row["ns"]) != i:
            raise ValueError("时基不连续")
        if i < 2:
            continue
        direction = int(161 <= i < 321)
        if i % 20 == 10:
            reverse = (reverse + 1 - 2 * direction) % 8
        fixed = ((i + 10) // 20) % 8
        for col, value in [
            ("dir", direction),
            ("r", fixed),
            ("s", reverse),
            ("cp", (i // 10) % 2),
            ("jd", (i // 20) % 2),
            ("jt", int(20 <= i < 40 or 60 <= i < 100 or i >= 105)),
        ]:
            if int(row[col]) != value:
                raise ValueError("采样值与预期不符 " + col)
        for col, state in [("yr", fixed), ("ys", reverse)]:
            if int(row[col], 16) != (255 ^ (1 << state)):
                raise ValueError("译码状态错误")
    return dict(
        model="counter.v",
        log="simulation.log",
        traces=path.name,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        samples=len(rows) - 2,
        timing="CP 20 ns, 2.5..340.5 ns, step 1 ns, 339 checks, errors 0",
        key_states=[
            {k: rows[i][k] for k in ("ns", "r", "yr", "dir", "s", "ys")}
            for i in (10, 70, 150, 170, 310, 330)
        ],
    )


def run_logic(dest, simulate=True):
    vsim = discover("vsim") if simulate else None
    info = dict(
        engine="逻辑接线图",
        validated=False,
        files={},
        status="未检测到 ModelSim" if simulate else "仅设计图",
    )
    with tempfile.TemporaryDirectory(prefix="rwlogic-") as tmp:
        wd = Path(tmp)
        log = []

        def call(cmd):
            proc = subprocess.run(
                cmd,
                cwd=wd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=45,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            log.append(proc.stdout.decode("utf8", "replace"))
            proc.check_returncode()

        if vsim:
            shutil.copyfile(TOOLS / "counter.v", wd / "counter.v")
            try:
                for name, args in [
                    ("vlib", ["work"]),
                    ("vlog", ["counter.v"]),
                    (
                        "vsim",
                        [
                            "-c",
                            "-onfinish",
                            "stop",
                            "-do",
                            "run -all; quit -f",
                            "work.tb",
                        ],
                    ),
                ]:
                    call([str(vsim.with_name(name + vsim.suffix)), *args])
                run = log[-1]
                if (
                    "SAMPLES=339 ERRORS=0" not in run
                    or "JK_VECTORS=8 ERRORS=0" not in run
                    or len(re.findall(r"JK [01]{3} => [01]", run)) != 8
                    or not (wd / "trace.csv").exists()
                ):
                    raise ValueError("仿真校验未通过")
                info["simulation"] = trace_check(wd / "trace.csv")
                info.update(
                    validated=True,
                    engine="ModelSim",
                    status="8 组独立初态测试及 339 个时序采样通过",
                    vectors=re.findall(r"JK [01]{3} => [01]", run),
                )
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                (wd / "trace.csv").unlink(missing_ok=True)
                info["status"] = "仿真未通过或工具不可用 " + type(exc).__name__
            clean = "\n".join(log).replace("\r", "")
            clean = "\n".join(
                line
                for line in clean.splitlines()
                if not re.search(r"[A-Za-z]:[/\\]", line)
            )
            (dest / "simulation.log").write_text(clean, "utf8")
            shutil.copyfile(wd / "counter.v", dest / "counter.v")
        call([sys.executable, "-I", str(TOOLS / "draw.py")])
        for name in TITLES:
            if (wd / (name + ".png")).exists():
                shutil.copyfile(wd / (name + ".png"), dest / (name + ".png"))
                info["files"][name] = TITLES[name]
        if info["validated"]:
            shutil.copyfile(wd / "trace.csv", dest / "trace.csv")
        (dest / "result.json").write_text(
            json.dumps(info, ensure_ascii=False, indent=2), "utf8"
        )
    return info


def read(task, rel):
    if not rel:
        return ""
    p = (task.path / rel).resolve()
    if (
        p.is_relative_to(task.path.resolve())
        and p.is_file()
        and p.suffix.lower() in (".txt", ".md")
    ):
        return p.read_text("utf-8-sig", errors="replace")[:120000]
    return ""


def inline_title(t):
    template = getattr(t, "template", None) or {}
    if getattr(t, "cover_template", None) or not str(
        template.get("path", "")
    ).lower().endswith(".pdf"):
        return False
    mode = getattr(t, "opts", {}).get("cover_mode", "自动")
    if mode != "自动":
        return mode == "首页题头"
    first = re.split(r"##\s*第\s*2\s*页|\f", read(t, template.get("text")))[0]
    return bool(
        re.search("实验目的|实验原理|实验内容", first) and re.search("姓名|作者", first)
    )


PROJECT = ("rtl.v", "rtl.qpf", "rtl.qsf", "quartus.log")


def quartus(dest):
    """Elaborate only the supplied synthesizable modules; never program hardware."""
    exe = discover("quartus_map")
    if exe is None and os.name == "nt":
        sim = discover("vsim")
        if sim and len(sim.parents) > 2:
            exe = sim.parents[2] / "quartus/bin/quartus_map.exe"
    if not exe or not exe.is_file():
        return "未检测到 Quartus II"
    with tempfile.TemporaryDirectory(prefix="rwrtl-") as temp:
        d = Path(temp)
        (d / "rtl.v").write_text(
            (TOOLS / "counter.v").read_text("ascii").split("// Test all")[0], "ascii"
        )
        (d / "rtl.qpf").write_text('PROJECT_REVISION = "rtl"\n', "ascii")
        (d / "rtl.qsf").write_text(
            'set_global_assignment -name FAMILY "Cyclone II"\nset_global_assignment -name DEVICE EP2C8Q208C8\nset_global_assignment -name TOP_LEVEL_ENTITY rtl\nset_global_assignment -name VERILOG_FILE rtl.v\n',
            "ascii",
        )
        proc = subprocess.run(
            [str(exe), "rtl", "--analysis_and_elaboration"],
            cwd=d,
            timeout=45,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        output = proc.stdout.decode("utf8", "replace").replace("\r", "")
        (d / "quartus.log").write_text(
            "\n".join(
                line
                for line in output.splitlines()
                if not re.search(r"[a-zA-Z]:[\\/]", line)
            ),
            "utf8",
        )
        for filename in PROJECT:
            shutil.copyfile(d / filename, dest / filename)
        summary = re.search(
            r"Analysis & Elaboration was successful\. (\d+ errors?, \d+ warnings?)",
            output,
        )
        return (
            "等效 RTL 分析与展开通过 " + summary[1]
            if proc.returncode == 0 and summary
            else "等效 RTL 分析未通过或摘要不可识别"
        )


def required_figures(raw):
    """Match requested functions, never an experiment name, path or file identity."""
    text = re.sub(r"\s+", "", raw).upper()
    text = re.sub(r"74(?:LS|HC|HCT)(?=\d)", "74", text)
    if not re.search("仿真|模拟波形", text):
        return []
    result = []
    if "7476" in text and "JK" in text and "触发器" in text and "功能" in text:
        result += ["jk"]
    if "7476" in text and "7474" in text and re.search("[二2]分频", text):
        result += ["divide", "div"]
    if (
        "7474" in text
        and "74138" in text
        and "流水灯" in text
        and "右移" in text
        and re.search("[1一]暗[7七]亮", text)
        and not re.search("[1一]亮[7七]暗", text)
    ):
        result += ["right"]
        if re.search("方向可控|换向|双向|可逆", text):
            result += ["control", "dir"]
    return result


def initialize(t):
    t.lab = None
    t.lab_hashes = {}
    t.preflight = {"报告首页": "按教师 PDF 题头排版" if inline_title(t) else "独立封面"}
    (t.work_dir / '工具选择.json').unlink(missing_ok=True)
    return ""


def prepare(t, opts, *, sources=None):
    """Run the legacy digital adapter only after the host accepts a request."""
    if not hasattr(t, "preflight"):
        initialize(t)
    mode = opts.get("lab_mode", "自动")
    raw = "\n".join(
        [
            opts.get("paste_text", "") if sources is None or '粘贴材料' in sources else '',
            *(
                read(t, m.get("text") or m.get("path"))
                for m in t.materials
                if not m.get("format_only") and (sources is None or m.get('path') in sources)
            ),
        ]
    )
    requested = required_figures(raw)
    if mode not in ("自动","仅设计图") or not requested:
        return ""
    if re.search(
        "不(?:需要|要|用|允许)?(?:做|运行)?仿真|仅用原图|只用原图|一亮七暗|1亮7暗",
        opts.get("extra", ""),
    ):
        return ""
    dest = Path(tempfile.mkdtemp(prefix="logic-", dir=t.work_dir))
    try:
        result = run_logic(dest, mode != "仅设计图")
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        t.preflight["实验工具"] = "绘图失败，保留原始材料 " + type(err).__name__
        return "宿主未能生成实验图，勿虚构结果。"
    if mode == "自动" and "right" in requested and "EP2C8Q208C8" in raw.upper():
        try:
            result["quartus"] = quartus(dest)
        except (OSError, subprocess.SubprocessError) as exc:
            result["quartus"] = "未完成 " + type(exc).__name__
        t.preflight["Quartus II"] = result["quartus"]
    result["required"] = requested
    result["files"] = {k: v for k, v in result["files"].items() if k in requested}
    (dest / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf8"
    )
    t.lab = (dest, result)
    t.lab_hashes = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in dest.iterdir()
        if p.is_file()
    }
    t.preflight["实验工具"] = result["status"]
    prefix = dest.relative_to(t.path).as_posix() + "/"
    prompt = "\n宿主已经执行了下述独立等效设计。以下是本次新证据，优先于缺项推测，不属于原始上板工程。请在对应章节全部使用以下图，每项按普通 image 块写出完整 path 及图号。不要用课件波形替代。\n"
    prompt += "\n".join(prefix + k + ".png " + v for k, v in result["files"].items())
    prompt += "\n保留用户实际提供的相关原图。以下为整套测试台条件，仅选与本实验要求对应的部分，勿扩展到其他任务。JK 每组重新建立初态。二分频 J=K=1 或 D=QN。三级 QN 级联，74138 低有效直连，高亮假设。扩展电路共同时钟，DIR=0 右移加一，1 左移减一；T1=Q0⊕DIR，X1=Q1⊕DIR，T2=T1·X1，D0=¬Q0，D1=Q1⊕T1，D2=Q2⊕T2。"
    if result["validated"]:
        prompt += (
            "ModelSim 已运行 counter.v 等效零延迟功能仿真，日志 simulation.log，trace.csv，结果见仿真附件。输入周期20 ns，1 ns清零，5 ns释放，Q0上升沿计数，JK下降沿更新，分频周期40 ns。150 ns回到000；DIR在161、321 ns切换，170 ns由000到111，330 ns由000到001。105 ns异步置位。区间起点后0.5 ns采样，2.5至340.5 ns共339点零错误。独立初态测试按初态、J、K => 次态，结果 "
            + str(result["vectors"])
            + "。请列全并区分时序波形和独立测试。此为新运行的仿真，绝不能称上板或 Quartus 工程实测。"
        )
    else:
        prompt += "仿真不可用，只列设计和理论，不得写成已仿真。"
    if result.get("quartus"):
        prompt += (
            "\nQuartus II "
            + result["quartus"]
            + "。仅限附件中由宿主独立创建的 EP2C8Q208C8 示例项目，未分配实物引脚、未适配、未下载。"
        )
    return prompt


def integrate(t, obj):
    if not getattr(t, "lab", None):
        return set()
    dest, info = t.lab
    for name, digest in getattr(t, "lab_hashes", {}).items():
        if (
            not (dest / name).resolve().is_relative_to(t.work_dir.resolve())
            or hashlib.sha256((dest / name).read_bytes()).hexdigest() != digest
        ):
            raise ValueError("实验工具证据已改变，请重新生成")
    paths = {
        k: (dest / (k + ".png")).relative_to(t.path).as_posix() for k in info["files"]
    }
    blocks = obj["blocks"]
    # Keep omitted figures in the methods/results section instead of after the conclusion.
    end = next((b for b in blocks if b["type"] == "heading" and
                re.search("实验总结|总结与|思考与?总结|实验心得|参考文献|附录|^六、附件", b["text"])), None)
    linked = {b.get("path") for b in blocks if b["type"] == "image"}
    count = max(
        [
            int(m[1])
            for b in blocks
            if (m := re.match(r"图\s*(\d+)", b.get("caption", "")))
        ]
        or [0]
    )
    for k, path in paths.items():
        if path not in linked:
            count += 1
            pos = blocks.index(end) if end else len(blocks)
            blocks[pos:pos] = [
                dict(type="paragraph", text=f"图{count}给出{info['files'][k]}。"),
                dict(type="image", path=path, caption=f"图{count}  " + info["files"][k]),
            ]
    if info.get("general"):
        eligible = {folder.strip("/") or "main" for folder, r in trace_report.cases(info)
                    if r.get("validated") and "samples" in r}
        for block in blocks[:]:
            if block["type"] == "table" and "trace_id" in block and block["trace_id"] not in eligible:
                blocks.remove(block)
                obj["notes"] += "\n已跳过无法匹配验证记录的采样表，请核对正文表号。"
        for prefix, result in trace_report.cases(info):
            for key in result["files"]:
                sourced = key in result.get("figure_sources", {})
                verified = result.get("validated") and (key == "wave" or "samples" in result)
                if not (sourced or verified):
                    continue
                path = paths[prefix + key]
                for block in blocks:
                    if block.get("path") == path and block["type"] == "image":
                        block["caption"] = trace_report.figure_caption(block.get("caption", ""), result, key)
            if result.get("validated") and "samples" in result:
                trace_report.add_samples(obj, prefix, result, paths.get(prefix + "wave"))
    obj["notes"] += (
        "\n宿主工具记录 " + info["status"] + "，独立设计与硬件实测分别验收。"
    )
    return {(t.path / path).resolve() for path in paths.values()}


def verify(task, doc):
    """Validate the pictures actually embedded in the delivered Word package."""
    dest, info = task.lab
    images = set()
    for s in doc.inline_shapes:
        blip = s._inline.graphic.graphicData.pic.blipFill.blip
        images.add(hashlib.sha256(doc.part.related_parts[blip.embed].blob).digest())
    checks = []
    if info.get("general"):
        intact = all((dest / name).is_file() and hashlib.sha256((dest / name).read_bytes()).hexdigest() == digest for name, digest in task.lab_hashes.items())
        checks.append(dict(item="自主实验核验", status=("pass" if info["validated"] else "unknown") if intact else "issue",evidence=info["status"] if intact else "实验附件与初检不符"))
        for key,title in info["files"].items():
            found = bytes.fromhex(task.lab_hashes[key+".png"]) in images
            checks.append(dict(item=title,status="pass" if found else "issue",evidence="已核对嵌入图" if found else "实验图未正确嵌入"))
        tables = None
        for prefix, result in trace_report.cases(info):
            if "targets" in info:
                checks.append(dict(item=prefix.rstrip("/"), status="pass" if intact and result["validated"] else "unknown", evidence=result["status"]))
            if result.get("validated") and "samples" in result:
                expected = result["samples"]["rows"]
                if tables is None:
                    tables = [[[c.text for c in row.cells] for row in table.rows] for table in doc.tables]
                found = expected in tables
                if found:
                    tables.remove(expected)
                checks.append(dict(item="关键采样表 · " + result["evidence_kind"],
                                   status="pass" if found and intact else "issue",
                                   evidence=prefix + result["trace"] + " · 序号 " + str(result["samples"]["indices"])))
        return checks
    if info.get("validated"):
        try:
            ok = trace_check(dest / "trace.csv") == info.get("simulation")
        except (OSError, ValueError, KeyError, TypeError):
            ok = False
        checks.append(
            dict(
                item="等效模型采样复算",
                status="pass" if ok else "issue",
                evidence="已逐点核对 339 组时钟、计数、触发输出与译码字"
                if ok
                else "采样数据与初检不符",
            )
        )
    for key in info.get("required", TITLES):
        title = TITLES[key]
        f = dest / (key + ".png")
        found = f.is_file() and hashlib.sha256(f.read_bytes()).digest() in images
        checks.append(
            dict(
                item="必做图 · " + title,
                status="pass" if found else "unknown",
                evidence=(
                    "已核对嵌入图与宿主源文件 " + f.name
                    if found
                    else "缺少对应验证图，" + info["status"]
                ),
            )
        )
    if "right" in info.get("required", TITLES):
        source_paths = [
            (task.path / m["path"]).resolve()
            for m in task.materials
            if not m.get("format_only")
        ]
        candidates = [
            p
            for p in source_paths
            if p.suffix.lower() in (".jpg", ".jpeg", ".png")
            and p.is_relative_to(task.mat_dir.resolve())
            and p.is_file()
        ]
        count = sum(
            hashlib.sha256(p.read_bytes()).digest() in images for p in candidates
        )
        checks.append(
            dict(
                item="原始电路图引用",
                status="pass" if count else "unknown",
                evidence=f"嵌入 {count} 张独立原图，电路对应关系需图文核对"
                if count
                else "未找到独立原图，需核对接线图来源",
            )
        )
    return checks


def attach(t, prompt):
    """A single ordered input for Codex instead of repeated full-context file calls."""
    t.writing_images = []
    if not getattr(t, "lab", None):
        return prompt
    from PIL import Image, ImageOps

    wd, info = t.lab
    images = [
        (t.path / m["path"]).resolve()
        for m in t.materials
        if not m.get("format_only")
        and Path(m["path"]).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
        and (t.path / m["path"]).resolve().is_relative_to(t.mat_dir.resolve())
    ]
    images.extend(wd / (k + ".png") for k in info["files"])
    names = []
    for i, p in enumerate(images[:10]):
        out = wd / ("input-%02d.png" % i)
        try:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im)
                im.thumbnail((1280, 900))
                im.convert("RGB").save(out)
        except (OSError, ValueError):
            continue
        names.append(p.relative_to(t.path).as_posix())
        t.writing_images.append(out)
    return (
        prompt.replace("使用 view_image 核对图片。", "直接查看随消息提供的实验图。")
        + "\n以下图片已随本次输入按顺序提供 "
        + str(names)
        + "。原文、图、工具记录已完整提供时直接作答，无需查找旧项目、遍历目录、读取仿真代码或重复查看图片。仅对尚未提供的必要证据使用工具。制作说明、图片笔记各控制在500字以内，按图列来源与依据。"
    )
