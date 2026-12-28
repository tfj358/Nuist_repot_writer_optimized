"""Versioned local drafts. Never publish a Word file with another version's PDF."""

from pathlib import Path
import json
import math
import shutil
import uuid
import tempfile
import re
import hashlib
import docx
import layout12


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")


def options(opts, previous):
    out = {}
    for key, values in [
        ("sim_cycles", (128, 256, 512, 1024, 2048, 4096)),
        ("cover_mode", ("自动","独立封面","首页题头")),
        ("circuit_mode", ("跟随题意","锁定复现","自主设计")),
        ("sim_cross",(True,False)),
        ("lab_mode", ("自动","智能仿真","ModelSim","ngspice","Multisim","本地求解","仅设计图","关闭")),
        ("strategy", ("均衡", "节省 Token", "质量优先", "自定义")),
        ("detail", ("标准", "精简", "详细", "跟随模板")),
        ("content_rounds", (1, 2)),
        ("layout_rounds", (1, 2)),
    ]:
        if key not in opts and key not in previous:
            continue
        value = opts.get(key, previous.get(key))
        if value not in values:
            raise ValueError("无效生成选项 " + key)
        out[key] = value
    return out


def instruction(opts):
    strategy = opts.get("strategy", "均衡")
    length = opts.get("detail", "标准")
    return (
        "\n生成策略 "
        + strategy
        + "，篇幅 "
        + length
        + "。"
        + {
            "精简": "保留每项必做内容的关键推导、证据和结论，压缩背景和重复步骤。",
            "标准": "每项任务说明方法依据、关键过程、结果与原因。图表配合具体数据分析，避免只给结论。",
            "详细": "展开关键推导、参数选择、边界条件、典型数据复算和局限。缺少实测时可补充有依据的理论推演，注明条件。",
            "跟随模板": "沿用模板的分项、详略、篇幅及图表要求。",
        }.get(length, "")
        + {
            "节省 Token": "合并同类项，避免重复读取、转录和冗余输出，关键证据与必做项必须完整。",
            "质量优先": "交叉核对图文、理论与实测、推导条件和全部教师要求。",
        }.get(strategy, "推导按需要展开，相同数据仅完整展示一次。")
    )


def start(task, target, report):
    folder = task.work_dir / "修订记录" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    shutil.copy2(target, folder / "初稿.docx")
    report["archive"] = folder.name
    report["draft_hash"] = hashlib.sha256(
        (folder / "初稿.docx").read_bytes()
    ).hexdigest()
    if not task.is_note:
        for key, name in [("charts", "绘图核验"), ("sources", "数据来源")]:
            path = task.work_dir / (name + ".json")
            if path.is_file():
                data = json.loads(path.read_text("utf8"))
                if key == "charts":
                    report[key] = [
                        dict(caption=item.get("caption"), engine=item.get("engine"))
                        for item in data
                    ]
                shutil.copy2(path, folder / path.name)
        report["preflight"] = getattr(task, "preflight", {})
    return folder


def finish(task, report):
    if not report.get("archive"):
        return
    folder = task.work_dir / "修订记录" / report["archive"]
    if not folder.is_dir():
        return
    save(folder / "内容修订记录.json", report.get("content", {}))
    save(folder / "排版修订记录.json", report.get("changes", []))
    save(folder / "复查结果.json", report.get("recheck", {}))
    save(folder / "最终验收.json", report)
    if report.get("previous_available") or report.get("partial_path"):
        return
    content = report.get("content", {})
    lines = ["# 验收说明", report.get("message", ""), content.get("message", "")]
    if report.get("preflight"):
        lines.extend("- "+k+" · "+str(v) for k,v in report["preflight"].items())
    if content.get("requirements"):
        lines.extend("- "+r["item"]+" · "+r["evidence"] for r in content["requirements"])
    if report.get("photos",{}).get("skipped_embedded"):
        lines.append("未送独立复核的未引用内嵌图 "+str(len(report["photos"]["skipped_embedded"]))+" 张。")
    for row in content.get("recheck") or content.get("checks", []):
        if row["status"] != "pass":
            lines.append("- " + row["item"] + " · " + row["evidence"])
    for k, v in report.get("pending_pages", {}).items():
        lines.append("- " + k + " " + v)
    (task.out_dir / "验收说明.md").write_text("\n\n".join(lines), "utf8")


def restore(task):
    r = task.review
    if not re.fullmatch("[a-f0-9]{32}", r.get("archive", "")):
        raise ValueError("无可恢复初稿")
    folder = task.work_dir / "修订记录" / r["archive"]
    initial = folder / "初稿.docx"
    target = task.out_dir / Path(r["file"]).name
    if target.suffix.lower() != ".docx" or not target.is_file():
        raise ValueError("找不到当前交付文件")
    if hashlib.sha256(initial.read_bytes()).hexdigest() != r.get("draft_hash"):
        raise ValueError("初稿已被更改")
    backup = folder / ("恢复前-" + uuid.uuid4().hex)
    backup.mkdir()
    pdf = target.with_suffix(".pdf")
    for f in [target, pdf, task.out_dir / "验收说明.md"]:
        if f.exists():
            shutil.copy2(f, backup / f.name)
    staged = backup / "draft.tmp"
    shutil.copy2(initial, staged)
    staged.replace(target)
    try:
        if pdf.exists():
            pdf.unlink()
    except OSError:
        shutil.copy2(backup / target.name, target)
        raise
    task.review = dict(
        status="unverified",
        file=target.name,
        pdf=False,
        message="已恢复 Word 初稿，原稿及 PDF 已备份，请重新验收",
    )
    task.save()
    save(task.path / "验收.json", task.review)
    (task.out_dir / "验收说明.md").write_text(task.review["message"], "utf8")


def preflight(task, export):
    info = {}
    with tempfile.TemporaryDirectory(dir=task.work_dir) as tmp:
        path = Path(tmp) / "cover.docx"
        doc = docx.Document(task.cover_path)
        marks = doc.element.body.xpath("./w:p[w:pPr/w:sectPr]")
        if not marks:
            return {"提示": "未定位封面边界"}
        for tag in ["bookmarkStart", "bookmarkEnd"]:
            item = layout12.E("w:" + tag)
            item.set(layout12.qn("w:id"), "31001")
            if tag == "bookmarkStart":
                item.set(layout12.qn("w:name"), "RWCoverEnd")
            marks[-1].append(item)
        doc.add_paragraph("正文")
        doc.save(path)
        pages = export(path).get("cover_pages", 0)
        info["封面页数"] = pages or "未确认"
        if pages > 1 and len(marks) == 1:
            source = docx.Document(task.cover_path)
            for p in source.paragraphs:
                if not p.text and not p._p.xpath(".//w:drawing|.//w:pict|.//w:sectPr"):
                    p.paragraph_format.space_after = 0
                    p.paragraph_format.space_before = 0
            for p, q in zip(source.paragraphs, doc.paragraphs):
                q.paragraph_format.space_after = p.paragraph_format.space_after
                q.paragraph_format.space_before = p.paragraph_format.space_before
            doc.save(path)
            if export(path).get("cover_pages") == 1:
                source.save(task.cover_path)
                info["封面页数"] = 1
                info["调整"] = "收紧空行段距"
        if task.cover_template:
            info["模板"] = layout12.boundary(
                docx.Document(task.path / task.cover_template)
            )[0]
    return info


def evidence(task, checks):
    src = task.work_dir / "数据来源.json"
    if not src.is_file():
        return
    data = json.loads(src.read_text("utf8"))
    for row in data if isinstance(data, list) else []:
        if not isinstance(row, dict):
            continue
        item = str(row.get("ref") or row.get("source") or "数据项")
        if "缺失" in str(row.get("kind")):
            checks.append(
                dict(
                    status="unknown",
                    category="missing",
                    item="【材料缺失】" + item,
                    evidence=str(row.get("basis") or row.get("value") or "未提供有效记录"),
                )
            )
        elif "factor" in row:
            try:
                ok = math.isclose(
                    float(row["raw"]) * float(row["factor"]),
                    float(row["value"]),
                    rel_tol=1e-7,
                )
            except (TypeError, ValueError, KeyError):
                ok = False
            checks.append(
                dict(
                    status="pass" if ok else "issue",
                    item="倍率复算 " + item,
                    evidence=str(row.get("basis") or row.get("source")),
                )
            )
        elif not row.get("source"):
            checks.append(dict(status="unknown", item="来源待核对", evidence=item))


def summary(task):
    import importlib.util

    info = [str(len(task.materials)) + " 份材料"]
    if task.is_note:
        return " · ".join(info)
    import labtools
    if task.template and str(task.template.get('path','')).lower().endswith('.pdf'):
        info.append('PDF 首页题头' if labtools.inline_title(task) else 'PDF 参考＋独立封面')
    if labtools.discover("vsim"):info.append("已检测到 ModelSim")
    import bench14
    if bench14.spice():info.append("已检测到 ngspice")
    import multisim16
    if multisim16.helper():info.append("已检测到 Multisim COM")
    if task.cover_template and (task.path / task.cover_template).is_file():
        try:
            path = task.path / task.cover_template
            version = (str(path), path.stat().st_mtime_ns)
            if getattr(task, "_cover_key", None) != version:
                d = docx.Document(path)
                kind, n = layout12.boundary(d)
                task._cover_summary = (
                    kind
                    + "，"
                    + str(
                        sum(
                            bool(p.text.strip())
                            for p in d.paragraphs[n:]
                            if len(p.text) < 20
                        )
                    )
                    + " 个候选栏目"
                )
                task._cover_key = version
            info.append(task._cover_summary)
        except Exception:
            info.append("模板待核对")
    info.append(
        "Matplotlib 已检测到"
        if importlib.util.find_spec("matplotlib")
        else "绘图环境待修复"
    )
    info.append(
        str(sum(m.get("kind") == "图片" for m in task.materials)) + " 张独立图片"
    )
    return " · ".join(info)
