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
        self.assertEqual(result["order"], ["document_overview", "image_semantic_review", "data_last", "report_plan"])
        self.assertEqual(result["documents"][0]["phase"], "data_last")
        image = result["images"][0]
        self.assertEqual(image["role_hint"], "circuit")
        self.assertTrue(image["must_inspect_original"])
        self.assertIn("有源滤波器实验", result["documents"][0]["filename_title_hints"])
        saved = json.loads((self.task.mat_dir / "材料分析.json").read_text("utf8"))
        self.assertEqual(saved["markdown_or_text_sources"], ["材料/实验数据与建议.md"])


if __name__ == "__main__":
    unittest.main()
