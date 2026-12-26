import json
import tempfile
import unittest
import threading
import re
import zipfile
from pathlib import Path

import app


class MaterialAnalysisTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.task = app.Task("report", Path(folder.name), {"course": "模电", "title": "有源滤波器"})
        self.task.init_dirs()
        md = self.task.mat_dir / "实验数据与建议.md"
        md.write_text("# 有源滤波器实验\n## 四、带通滤波器\n实测数据", "utf8")
        self.task.materials = [{
            "name": "实验数据与建议.md", "path": "材料/实验数据与建议.md",
            "kind": "文本", "text": "材料/文本/实验数据与建议.txt", "images": [],
        }, {
            "name": "电路仿真截图.png", "path": "材料/电路仿真截图.png",
            "kind": "图片", "size": "1600×900", "images": [],
        }]
        (self.task.path / self.task.materials[0]["text"]).parent.mkdir(parents=True, exist_ok=True)
        (self.task.path / self.task.materials[0]["text"]).write_text(md.read_text("utf8"), "utf8")

    def test_order_title_hints_and_image_route(self):
        result = app.analyze_materials(self.task)
        self.assertEqual(result["order"], ["user_material_order", "image_semantic_review", "report_plan"])
        self.assertEqual(result["documents"][0]["phase"], "data")
        image = result["images"][0]
        self.assertEqual(image["role_hint"], "circuit")
        self.assertTrue(image["must_inspect_original"])
        self.assertIn("有源滤波器实验", result["documents"][0]["filename_title_hints"])
        saved = json.loads((self.task.mat_dir / "材料分析.json").read_text("utf8"))
        self.assertEqual(saved["markdown_or_text_sources"], ["材料/实验数据与建议.md"])

    def test_material_order_and_preset(self):
        items = [
            {"path": "材料/电路仿真截图.png", "role": "image", "image_hint": "工程图样"},
            {"path": "材料/实验数据与建议.md", "role": "task"},
        ]
        app.apply_material_order(self.task, items)
        self.assertEqual(self.task.materials[0]["role"], "image")
        self.assertEqual(self.task.materials[0]["image_hint"], "工程图样")
        app.apply_material_preset(self.task, "data")
        self.assertEqual(self.task.materials[0]["role"], "task")
        app.apply_material_preset(self.task, "engineering")
        self.assertEqual([m["role"] for m in self.task.materials], ["task", "image"])

    def test_group_order_persists_and_guides_manifest(self):
        order = ["extra", "image", "task", "data"]
        app.apply_material_order(self.task, [
            {"path": self.task.materials[1]["path"], "image_hint": "实测波形"}
        ], order)
        self.task.save(strict=True)
        loaded = app.Task.load(self.task.path)
        self.assertEqual(loaded.public()["material_groups"], order)
        self.assertEqual(loaded.materials[0]["image_hint"], "实测波形")
        loaded.materials.append(dict(loaded.materials[0], path="材料/第二张.png"))
        app.write_manifest(loaded)
        rows = json.loads((loaded.mat_dir / "材料分析.json").read_text("utf8"))["documents"]
        self.assertEqual([r["file"] for r in rows], ["材料/电路仿真截图.png", "材料/第二张.png", "材料/实验数据与建议.md"])
        self.assertEqual([r["order"] for r in rows], [1, 2, 3])
        with self.assertRaises(ValueError):
            app.apply_material_order(loaded, [], ["image"] * 4)
        self.assertEqual(loaded.material_groups, order)

    def test_old_template_group_is_read_only_until_saved(self):
        self.assertEqual(app.MATERIAL_ROLE_ORDER, ("task", "image", "data", "extra"))
        for preset in app.MATERIAL_PRESETS.values():
            self.assertCountEqual(preset, app.MATERIAL_ROLE_ORDER)
        old = {"material_groups": ["data", "template", "image", "task", "extra"],
               "template": {"path": "模板/教师版.docx"},
               "materials": self.task.materials + [
                   {"path": "材料/参考.docx", "kind": "Word", "role": "template"}]}
        path = self.task.path / "task.json"
        path.write_text(json.dumps(old), "utf8")
        task = app.Task.load(self.task.path)
        result = task.public()
        self.assertEqual(result["material_groups"], ["data", "image", "task", "extra"])
        self.assertEqual(result["template"], old["template"])
        self.assertEqual(result["materials"][-1]["role"], "extra")
        self.assertTrue(result["materials"][-1]["format_only"])
        self.assertEqual(json.loads(path.read_text("utf8")), old)
        app.apply_material_order(task, result["materials"], result["material_groups"])
        task.save(strict=True)
        self.assertEqual(app.Task.load(task.path).public()["materials"], result["materials"])
        self.assertEqual(app.default_material_role({"path": "材料/模板.pdf"}), "extra")

    def test_default_date_is_local_today(self):
        from datetime import date
        self.assertEqual(app.clean_info({})["date"], date.today().isoformat())
        self.assertEqual(app.clean_info({"date": " "})["date"], date.today().isoformat())

    def test_import_archive_does_not_lose_nested_material(self):
        src = self.task.path / "input.zip"
        with zipfile.ZipFile(src, "w") as archive:
            archive.writestr("data/readme.md", "# Data")
        warnings = []
        files = app._flatten_entry(app.ingest_file(self.task, src, warnings))
        self.assertIn("readme.md", [row["name"] for row in files], warnings)

    def test_course_cover_date(self):
        import docx
        for date in ("2026.4.3", "2026/04/3", "2026年4月3日", "2026-04-03"):
            self.assertEqual(app.clean_info({"date": date})["date"], "2026-04-03")
        source = self.task.path / "template.docx"
        doc = docx.Document()
        doc.add_paragraph("实验日期：______")
        doc.save(source)
        app.fill_template_cover(source, {"date": "2026年4月3日"},
                                {"date": {"kind": "para", "index": 0}}, self.task.cover_path)
        self.assertIn("2026-04-03", docx.Document(self.task.cover_path).paragraphs[0].text)

    def test_relaunch_reuses_matching_server(self):
        first, port = app.bind_or_reuse(0)
        self.addCleanup(first.server_close)
        worker = threading.Thread(target=first.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(first.shutdown)
        second, actual = app.bind_or_reuse(port)
        if second:
            self.addCleanup(second.server_close)
        self.assertIsNone(second)
        self.assertEqual(port, actual)

    def test_startup_click_targets_are_element_ids(self):
        web = Path(__file__).resolve().parent / "web"
        script = (web / "app.js").read_text("utf8")
        html = (web / "index.html").read_text("utf8")
        ids = set(re.findall(r'id="([^"]+)"', html))
        clicks = set(re.findall(r"\x24\('([^']+)'\)\.onclick\s*=", script))
        self.assertTrue({"btnTplPick", "btnTemplate", "btnRun", "btnConfig", "btnHistory", "btnQuit"} <= clicks)
        self.assertEqual(clicks - ids, set())
        self.assertEqual(set(re.findall(r'data-material-preset="([^"]+)"', html)), set(app.MATERIAL_PRESETS))

    def test_layout_profiles_are_course_specific(self):
        self.assertEqual(app.workflow.layout_profile("工程制图")['body_pt'], 12)
        self.assertTrue(app.workflow.layout_profile("工程制图")['drawing_scale'])
        self.assertEqual(app.workflow.layout_profile("数电实验")['table_pt'], 9.5)

    def test_note_roles_are_not_rewritten(self):
        note = app.Task("notes", self.task.path / "note-task", {"course": "电路分析"}, "notes")
        note.init_dirs()
        note.materials = [{"path": "材料/课件.pdf", "name": "课件.pdf", "kind": "PDF", "role": "courseware"},
                          {"path": "材料/试卷.pdf", "name": "试卷.pdf", "kind": "PDF", "role": "paper"}]
        self.assertEqual([m["role"] for m in note.public()["materials"]], ["courseware", "paper"])


if __name__ == "__main__":
    unittest.main()
