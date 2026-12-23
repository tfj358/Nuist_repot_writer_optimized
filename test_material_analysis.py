import json
import tempfile
import unittest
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
        self.assertEqual(result["documents"][0]["phase"], "data_last")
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

    def test_layout_profiles_are_course_specific(self):
        self.assertEqual(app.workflow.layout_profile("工程制图")['body_pt'], 12)
        self.assertTrue(app.workflow.layout_profile("工程制图")['drawing_scale'])
        self.assertEqual(app.workflow.layout_profile("数电实验")['table_pt'], 9.5)

    def test_note_roles_are_not_rewritten(self):
        note = app.Task("notes", self.task.path.parent / "note-task", {"course": "电路分析"}, "notes")
        note.init_dirs()
        note.materials = [{"path": "材料/课件.pdf", "name": "课件.pdf", "kind": "PDF", "role": "courseware"},
                          {"path": "材料/试卷.pdf", "name": "试卷.pdf", "kind": "PDF", "role": "paper"}]
        self.assertEqual([m["role"] for m in note.public()["materials"]], ["courseware", "paper"])


if __name__ == "__main__":
    unittest.main()
