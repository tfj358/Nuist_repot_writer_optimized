"""Local model catalogs and per-process driver overrides."""

from pathlib import Path
import json
import os
import re
import shutil

import base64
import hashlib

WB = Path.home() / ".workbuddy"
LEVELS = ("off", "none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")


def read_json(path):
    return json.loads(path.read_text("utf-8-sig"))


def discover_wb(config):
    def versions(root):
        return sorted(
            (p for p in root.glob("*") if re.match(r"^\d", p.name)),
            key=lambda p: tuple(map(int, re.findall(r"\d+", p.name))),
            reverse=True,
        )

    nodes = [p / "node.exe" for p in versions(WB / "binaries/node/versions")]
    node = next((str(p) for p in nodes if p.is_file()), shutil.which("node.exe"))
    if not node:
        return None
    roots = (
        [Path(os.path.expandvars(config["workbuddy"])).expanduser()]
        if config.get("workbuddy")
        else [
            Path("D:/Program Files/Workbuddy"),
            Path(os.getenv("ProgramFiles", "C:/Program Files")) / "Workbuddy",
            Path.home() / "AppData/Local/Programs/Workbuddy",
        ]
    )
    for root in roots:
        for ver in versions(root / "versions"):
            res = ver / "resources"
            cli = res / "app.asar.unpacked/cli"
            if (cli / "bin/codebuddy").is_file() and (
                cli / "dist/codebuddy-lite-wb.mjs"
            ).is_file():
                return [node, str(cli / "bin/codebuddy")], dict(
                    CODEBUDDY_FORCE_LITE_WB_BUNDLE="1",
                    WORKBUDDY_CONFIG_DIR=str(WB),
                    CODEBUDDY_CONFIG_DIR=str(WB),
                    WORKBUDDY_RESOURCES_PATH=str(res),
                )


def catalog(driver, home):
    rows = {}

    def add(key, name, levels, images):
        if not re.fullmatch(r"[\w][\w.:/@+-]{0,250}", key):
            return
        rows[key] = dict(
            id=key,
            name=str(name or key),
            efforts=[v for v in LEVELS if v in levels],
            images=images,
        )

    try:
        if driver == "codex":
            import tomllib
            base = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
            conf = base / "config.toml"
            cfg = tomllib.loads(conf.read_text("utf-8-sig")) if conf.exists() else {}
            file = base / cfg.get("model_catalog_json", "models_cache.json")
            for m in read_json(file)["models"]:
                if m.get("visibility", "list") != "list":
                    continue
                levels = [x["effort"] for x in m.get("supported_reasoning_levels", [])]
                add(
                    m["slug"],
                    m.get("display_name"),
                    levels,
                    "image" in m["input_modalities"]
                    if "input_modalities" in m
                    else None,
                )
        elif driver == "workbuddy":
            for m in read_json(WB / "models.json"):
                if m.get("supportsToolCall") is False:
                    continue
                levels = (
                    (m.get("reasoning") or {}).get("supportedEfforts", [])
                    if m.get("supportsReasoning", True)
                    else []
                )
                add(
                    "custom-local:" + m["id"],
                    m.get("name"),
                    [v for v in levels if v in LEVELS[2:-1]],
                    m.get("supportsImages"),
                )
        elif driver == "dsh":
            import yaml

            patches = yaml.safe_load(
                (home / "profiles/headless/cordis.patch.yml").read_text("utf-8-sig")
            )
            for patch in patches:
                for provider, info in (
                    (patch.get("config") or {}).get("providers", {}).items()
                ):
                    for m in info.get("models", []):
                        add(
                            provider + "/" + m["id"],
                            m.get("name"),
                            m.get("reasoningEfforts") or {},
                            "image" in m["input"] if "input" in m else None,
                        )
    except Exception as exc:
        # Profile parser errors may contain credentials. Never send their text to clients.
        return [], "模型目录读取失败（" + type(
            exc
        ).__name__ + "），可沿用执行器默认设置"
    return list(rows.values()), "" if rows else "暂无可选模型，沿用执行器默认设置"


def selection(driver, opts, home):
    model = opts.get("model", "")
    effort = opts.get("effort", "")
    if model == effort == "":
        return "", ""
    rows, error = catalog(driver, home)
    item = next((r for r in rows if r["id"] == model), None)
    if not item:
        raise ValueError(error or "该模型不在当前执行器目录中，请刷新后重选")
    if effort != "" and effort not in item["efforts"]:
        raise ValueError("此模型不支持所选思考强度")
    return model, effort


def command(driver, base, model, effort, task):
    if driver == "workbuddy":
        base = base + [
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--permission-mode",
            "dontAsk",
            "--tools",
            "Read",
            "--allowedTools",
            "Read",
            "--setting-sources",
            "user",
        ]
        return (
            base
            + (["--model", model] if model else [])
            + (["--effort", effort] if effort else [])
        )
    if not model:
        return base
    if driver == "codex":
        override = ["--model", model] + (
            ["-c", f'model_reasoning_effort="{effort}"'] if effort else []
        )
    else:
        import yaml

        provider, mid = model.split("/", 1)
        cfg = dict(provider=provider, model=mid)
        if effort:
            cfg["reasoningEffort"] = effort
        # DSH accepts one global patch. Preserve the bundled account plugins.
        patches = []
        if '--patch' in base:
            index = base.index('--patch')
            patches = yaml.safe_load(Path(base[index + 1]).read_text('utf-8-sig'))
            base = base[:index] + base[index + 2:]
        patches = [p for p in patches if p.get('id') != 'agent-default-model']
        patches.append({'id': 'agent-default-model', 'config': cfg})
        path = task / 'model.patch.yml'
        path.write_text(json.dumps(patches), 'utf-8')
        return base[:2] + ['--patch', str(path)] + base[2:]
    return base[:-1] + override + base[-1:]


def wb_input(task, prompt, model, run):
    from PIL import Image
    from io import BytesIO

    content = [{"type": "text", "text": prompt}]
    rows, _ = catalog("workbuddy", None)
    vision = next((m["images"] for m in rows if m["id"] == model), None)
    seen = set()
    hashes = set()
    total = 0
    scans = [{'path': path} for path in getattr(task, 'scan_images', [])]
    if getattr(task,'lab',None):
        folder,info=task.lab
        scans.extend({'path':(folder/(key+'.png')).relative_to(task.path).as_posix()} for key in info['files'])
    direct=[m for m in task.materials if not m.get("images")]
    embedded=[m for m in task.materials if m.get("images")]
    for material in [*direct,*scans,*embedded]:
        for item in [material, *material.get("images", [])]:
            path = (task.path / item["path"]).resolve()
            if (
                path in seen
                or not (path.is_relative_to(task.mat_dir.resolve()) or item in scans)
                or path.suffix.lower()
                not in (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")
            ):
                continue
            try:
                digest = hashlib.sha256(path.read_bytes()).digest()
            except OSError:
                digest = None
            if digest and digest in hashes:
                continue
            hashes.add(digest)
            seen.add(path)
            if vision is False or total >= 12 * 1024 * 1024 or len(seen) > 20:
                continue
            try:
                with Image.open(path) as image:
                    image.thumbnail((2048, 2048))
                    buffer = BytesIO()
                    image.convert("RGB").save(buffer, format="PNG")
                encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
            except OSError:
                continue
            if total + len(encoded) > 16 * 1024 * 1024:
                continue
            total += len(encoded)
            content.append({"type": "text", "text": "对应原图 " + item["path"]})
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": encoded,
                    },
                }
            )
    attached = (len(content) - 1) // 2
    run.add("app", f"WorkBuddy 随任务附带图片 {attached}/{len(seen)} 张")
    if attached < len(seen):
        run.add("error", "部分图片未随任务传入，需核对图片证据笔记")
    message = {"type": "user", "message": {"role": "user", "content": content}}
    return (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")


def wb_completed(run, code):
    # Some Windows builds terminate with 0xC0000409 after the final success event.
    return code in (0, 0xC0000409) and run.wb_success and not run.event_failed and bool(run.wb_text)


def wb_event(run, line, model, meter=None):
    try:
        event = json.loads(line)
    except ValueError:
        return
    if not isinstance(event, dict):
        return
    kind = event.get("type")
    if kind == "system" and event.get("subtype") == "init":
        actual = event.get("model")
        run.add("app", "WorkBuddy 启动模型 " + str(actual))
        if model and actual and actual != model:
            run.event_failed = True
            run.add("error", "WorkBuddy 返回的模型与选择不一致")
    if kind == "assistant":
        for block in (event.get("message") or {}).get("content", []):
            if isinstance(block, dict) and block.get("type") == "text":
                run.wb_text = block.get("text", "")
        run.add("stdout", "WorkBuddy 正在处理材料…")
    if kind == "result":
        usage = event.get('usage')
        target = meter or run
        if isinstance(usage, dict) and usage:
            target.add_usage(usage, 'workbuddy')
        elif isinstance(event.get('modelUsage'), dict) and event['modelUsage']:
            for value in event['modelUsage'].values():
                target.add_usage(value, 'workbuddy')
        else:
            target.add_usage({}, 'workbuddy')
        if event.get("is_error") or event.get("subtype") != "success":
            run.event_failed = True
            run.add(
                "error",
                "WorkBuddy 调用失败 "
                + str(event.get("errors") or event.get("result") or "")[:500],
            )
        else:
            value = (
                event.get("structured_output")
                or event.get("result")
                or getattr(run, "wb_text", "")
            )
            run.wb_text = (
                json.dumps(value, ensure_ascii=False)
                if isinstance(value, dict)
                else str(value)
            )
            if (
                "insufficient_balance" in run.wb_text.lower()
                or "insufficient account balance" in run.wb_text.lower()
            ):
                run.event_failed = True
                run.add("error", "当前模型渠道余额不足（403），请更换渠道后再运行")
            elif run.wb_text.startswith("429 "):
                run.event_failed = True
                run.add("error", "当前渠道请求受限（429），请稍后重试或更换渠道")
            run.wb_success = True
            run.add("app", f"WorkBuddy 已返回 {len(run.wb_text)} 字")
        if event.get("permission_denials"):
            run.add("error", "WorkBuddy 拒绝了部分工具请求，请核对材料读取情况")
