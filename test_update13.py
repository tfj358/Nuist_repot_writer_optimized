import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docx import Document
from PIL import Image
import app
import content_review
import acceptance
import layout12
import labtools
import workflow
import instruments
import science


class Update13(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = t = app.Task(
            "sample",
            Path(tmp.name),
            {"course": "数电实验", "name": "本地署名", "title": "测试报告"},
        )
        t.init_dirs()
        self.dest = t.out_dir / "test.docx"

    def review(self, last):
        d = Document()
        d.add_section()
        d.add_paragraph("先读数再复位。")
        d.save(self.dest)
        checks = [dict(item="复位顺序", status="issue", evidence="P2")]
        responses = iter(
            [
                dict(
                    checks=checks, edits=[dict(paragraph="P2", text="先复位再读数。")]
                ),
                dict(
                    checks=[
                        dict(item="复位顺序", status="pass", evidence="P2"),
                        dict(item=last, status="issue", evidence="P2"),
                    ]
                ),
            ]
        )
        out = {}
        content_review.review(
            self.t,
            self.dest,
            dict(content_review=True, paste_text="先复位"),
            lambda *_: (json.dumps(next(responses)), set()),
            str,
            str,
            out,
        )
        return out

    def test_missing_same_paragraph(self):
        result = self.review("【材料缺失】缺上板记录")
        self.assertEqual(result["changed"], ["P2"])
        self.assertTrue(result["partial"])
        self.assertEqual(Document(self.dest).paragraphs[-1].text, "先复位再读数。")

    def test_actual_conflict_veto(self):
        result = self.review("复位极性错误")
        self.assertEqual(result["rolled_back"], ["P2"])
        self.assertEqual(Document(self.dest).paragraphs[-1].text, "先读数再复位。")

    def test_omml(self):
        p = Document().add_paragraph()
        layout12.equation(p, dict(text="T_循环=8T_clk=8/f_CP"), [])
        self.assertEqual(
            ["".join(s.itertext()) for s in p._p.xpath(".//m:sub")],
            ["循环", "clk", "CP"],
        )
        layout12.rich(p, "Q̅₀ ⊕ K̅", [], True)
        self.assertEqual(len(p._p.xpath(".//m:bar")), 2)

    def test_formula_spacing(self):
        p = Document().add_paragraph()
        alerts = []
        layout12.equation(
            p, dict(text=r"T_{CP}=20\,\mathrm{ns},\qquad f_Q=\frac{f_{CP}}{2}"), alerts
        )
        layout12.equation(
            p,
            dict(text=r"f_{CP}=50\ \mathrm{MHz}, f_{Q_{2}}=6.25\ \mathrm{MHz}"),
            alerts,
        )
        self.assertFalse(alerts)
        self.assertEqual(len(p._p.xpath(".//m:f")), 1)
        self.assertIn("ns", layout12.math_text(p._p))

    def test_pdf_header(self):
        t = self.t
        t.template = {"path": "模板/sample.pdf", "text": "模板/outline.txt"}
        t.template_dir.mkdir(exist_ok=True)
        (t.template_dir / "outline.txt").write_text(
            "## 第 1 页\n作者：示例学生\n一、实验目的\n", "utf8"
        )
        self.assertTrue(labtools.inline_title(t))
        raw = json.dumps(
            dict(
                blocks=[
                    dict(type="paragraph", text="正文 clk 与 rst_n"),
                    dict(type="table", rows=[["值"], ["f_CP/2"]]),
                ],
                notes="校验",
            )
        )
        workflow.render_report(t, raw, self.dest)
        d, body, _, tables = content_review.read_body(self.dest)
        self.assertEqual(len(d.sections), 1)
        self.assertNotIn("本地署名", str(body))
        self.assertNotIn("示例学生", str([p.text for p in d.paragraphs]))
        self.assertIn("rst_n", str(body))
        self.assertIn("f_{CP}/2", str(tables))
        t.opts["cover_mode"] = "独立封面"
        self.assertFalse(labtools.inline_title(t))

    def test_logic(self):
        spec = dict(
            inputs=["A", "B"], gates=[["Y", "XOR", "A", "B"]], expected=[0, 1, 1, 0]
        )
        self.assertEqual(len(instruments.logic(spec)[1]), 4)
        with self.assertRaises(ValueError):
            instruments.logic(dict(spec, expected=[1, 0, 0, 1]))
        with self.assertRaises(ValueError):
            instruments.logic(dict(spec, gates=[["C", "NOT", "C"]]))
        if os.name == "nt":
            for view in ["timing", "gates"]:
                with Image.open(
                    workflow.draw_chart(None, dict(spec, view=view, mode="network"))
                ) as im:
                    self.assertGreater(im.width, 1000)

    def test_science(self):
        science.environment()

        def series(**kw):
            return [y for x, y in instruments.calculate(kw)["points"]]

        self.assertEqual(series(mode="convolution", a=[1, 1], b=[2, 3]), [2, 5, 3])
        self.assertEqual(
            series(mode="fft", samples=[0, 1, 0, -1], sample_rate=4), [0, 1, 0]
        )
        self.assertAlmostEqual(
            series(
                mode="response",
                num=[1],
                den=[1, 1],
                hz=[1 / (2 * 3.141592653589793), 100],
            )[0],
            -3.0103,
            4,
        )

    def test_requested(self):
        self.assertEqual(
            labtools.required_figures("仿真图 74LS76 和 74LS74 二分频"),
            ["divide", "div"],
        )
        self.assertEqual(
            labtools.required_figures(
                "7474 74138 方向可控流水灯 循环右移 一暗七亮 仿真图"
            ),
            ["right", "control", "dir"],
        )
        self.assertFalse(labtools.required_figures("1亮7暗 7474 74138 流水灯右移 仿真"))

    def test_inactive(self):
        self.assertEqual(labtools.prepare(self.t, dict(paste_text="7474 计数器")), "")
        self.assertIsNone(self.t.lab)
        with self.assertRaises(ValueError):
            acceptance.options({"lab_mode": "execute"}, {})

    @unittest.skipUnless(os.name == "nt", "Windows fonts")
    def test_no_simulator(self):
        with patch("labtools.discover", return_value=None):
            result = labtools.run_logic(self.t.work_dir)
        self.assertFalse(result["validated"])
        self.assertEqual(set(result["files"]), {"control", "divide"})

    @unittest.skipUnless(
        os.name == "nt" and labtools.discover("vsim"), "requires ModelSim"
    )
    def test_hdl(self):
        info = labtools.run_logic(self.t.work_dir)
        self.assertTrue(info["validated"])
        self.assertEqual(len(info["vectors"]), 8)
        self.assertEqual(len(info["files"]), 6)
        trace = self.t.work_dir / "trace.csv"
        self.assertEqual(labtools.trace_check(trace)["samples"], 339)
        trace.write_text(trace.read_text("ascii").replace("170,1,", "170,0,"), "ascii")
        with self.assertRaises(ValueError):
            labtools.trace_check(trace)

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_template_experiment(self):
        t = self.t
        (t.mat_dir / "guide.txt").write_text(
            "7474 7476 JK触发器功能 二分频 74138 方向可控流水灯 1暗7亮右移 仿真图",
            "utf8",
        )
        t.materials = [dict(path="材料/guide.txt")]
        d = Document()
        d.add_section()
        d.save(t.cover_path)
        labtools.prepare(t, dict(lab_mode="仅设计图"))
        raw = json.dumps(
            dict(blocks=[dict(type="paragraph", text="测试")], notes="记录")
        )
        workflow.render_report(t, raw, self.dest)
        doc = Document(self.dest)
        self.assertEqual(len(doc.inline_shapes), 2)
        self.assertEqual(sum(c["status"] == "pass" for c in labtools.verify(t, doc)), 2)
        (t.lab[0] / "divide.png").write_bytes(b"bad")
        with self.assertRaises(ValueError):
            workflow.render_report(t, raw, self.dest)
        self.assertEqual(len(Document(self.dest).inline_shapes), 2)

    def test_photo_selection(self):
        t = self.t
        for name in ["used", "other", "direct"]:
            Image.new("RGB", (52, 52), "red").save(t.mat_dir / (name + ".png"))
        t.materials = [
            dict(path="材料/direct.png"),
            dict(
                path="材料/guide.pptx",
                images=[{"path": "材料/used.png"}, {"path": "材料/other.png"}],
            ),
        ]
        (t.work_dir / "报告正文.json").write_text(
            json.dumps(
                dict(blocks=[dict(type="image", path="材料/used.png", caption="图1")])
            ),
            "utf8",
        )
        d = Document()
        d.add_section()
        d.add_paragraph("见图1。")
        d.save(self.dest)

        def answer(folder, prompt, paths):
            seen = {p.name: "PASS" for p in paths}
            return json.dumps(seen), set(seen)

        a = {}
        content_review.review_photos(t, self.dest, answer, str, str, a)
        self.assertEqual(len(a["items"]), 2)
        self.assertEqual(a["skipped_embedded"], ["材料/other.png"])
        t.opts["strategy"] = "质量优先"
        a = {}
        content_review.review_photos(t, self.dest, answer, str, str, a)
        self.assertEqual(len(a["items"]), 3)
