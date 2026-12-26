import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docx import Document
import app, acceptance, content_review, layout12, science, workflow, pdf_review


class Update12(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.task = app.Task("test", Path(tmp.name), {"course": "模拟电子技术"})
        self.task.init_dirs()
        self.target = self.task.out_dir / "report.docx"

    def test_template(self):
        d = Document()
        p = d.add_paragraph("姓 名：")
        p.add_run("    xx")
        p.add_run("x      ")
        p = d.add_paragraph("实验")
        p.add_run("x")
        p.add_run("x")
        p.add_run("：实验编号XX统一用阿拉伯数字")
        d.add_section()
        d.add_paragraph("实验目的")
        d.add_paragraph("填写提示")
        f = self.task.path / "tpl.docx"
        d.save(f)
        app.fill_template_cover(
            f,
            {"name": "测试", "title": "比较器", "number": "10"},
            {"name": dict(kind="para", index=0)},
            self.target,
        )
        doc = Document(self.target)
        self.assertEqual(len(doc.sections), 2)
        self.assertEqual(
            [p.text for p in doc.paragraphs][:2], ["姓 名：  测试", "实验10：  比较器"]
        )
        self.assertNotIn("填写提示", str([p.text for p in doc.paragraphs]))

    def test_comparators(self):
        cases = [
            ([(-2, 11.2), (0, 11.2), (0, -10), (2, -10)], [(0, -1)]),
            ([(0, -9.7), (1, -9.7), (1, 5), (3, 5), (3, -9.7)], [(1, 1), (3, -1)]),
            ([(-7, 5), (-5, 5), (-5, 0), (5, 0), (5, 5), (7, 5)], [(-5, -1), (5, 1)]),
        ]
        for hi, lo, sign in [
            (0.942, -0.907, -1),
            (0.503, -0.484, -1),
            (0.993, -1.032, 1),
        ]:
            cases.append(
                (
                    [
                        (-2, -sign),
                        (hi, -sign),
                        (hi, sign),
                        (2, sign),
                        (lo, sign),
                        (lo, -sign),
                        (-2, -sign),
                    ],
                    [(hi, sign), (lo, -sign)],
                )
            )
        for points, jumps in cases:
            spec = dict(
                points=points,
                constraints=dict(jumps=jumps),
                xlabel="Uᵢ/V",
                ylabel="Uₒ/V",
            )
            records = []
            buf = science.draw(None, spec, records)
            self.assertTrue(buf.read().startswith(b"\x89PNG"))
            self.assertEqual(records[0]["traces"][0]["points"], points)
            with self.assertRaises(ValueError):
                science.validate(points[::-1], spec)

    def test_formula(self):
        d = Document()
        p = d.add_paragraph()
        alerts = []
        layout12.equation(p, dict(text=r"\frac{x_{i}^{2}}{\sqrt{2}}"), alerts)
        layout12.equation(p, dict(matrix=[[1, 0], [0, 1]], cases=True), alerts)
        for name in ["f", "rad", "sSubSup", "m"]:
            self.assertTrue(p._p.xpath(".//m:" + name))
        self.assertFalse(alerts)
        self.assertEqual(layout12.protect("1 kΩ"), "1\xa0kΩ")

    def test_mixed_missing_and_edit(self):
        d = Document()
        d.add_section()
        d.add_paragraph("电阻越大电流越大。")
        d.save(self.target)
        results = iter(
            [
                dict(
                    checks=[
                        dict(
                            item="【材料缺失】波形", evidence="未给出", status="issue"
                        ),
                        dict(item="方向", evidence="P2", status="issue"),
                    ],
                    edits=[dict(paragraph="P2", text="电阻越大电流越小。")],
                ),
                dict(
                    checks=[
                        dict(item="方向", evidence="P2", status="pass"),
                        dict(
                            item="【材料缺失】波形", evidence="未给出", status="issue"
                        ),
                    ]
                ),
            ]
        )
        result = {}
        content_review.review(
            self.task,
            self.target,
            dict(content_review=True, paste_text="恒定电压"),
            lambda *_: (json.dumps(next(results)), set()),
            str,
            str,
            result,
        )
        self.assertTrue(result["partial"])
        self.assertEqual(result["changed"], ["P2"])
        self.assertEqual(result["checks"][-2]["category"], "missing")

    def test_restore(self):
        d = Document()
        d.add_paragraph("初稿")
        d.save(self.target)
        report = self.task.review = dict(file=self.target.name)
        folder = acceptance.start(self.task, self.target, report)
        d.add_paragraph("新版本")
        d.save(self.target)
        pdf = self.target.with_suffix(".pdf")
        pdf.write_bytes(b"a")
        acceptance.restore(self.task)
        self.assertFalse(pdf.exists())
        self.assertEqual(len(Document(self.target).paragraphs), 1)
        self.assertTrue(next(folder.glob("恢复前*/*.pdf")).is_file())

    def test_missing_plot_stack(self):
        with patch.object(science, "environment", side_effect=ImportError):
            with self.assertRaises(ValueError):
                workflow.draw_chart(None, {"mode": "path", "points": [[1, 2]]})

    def test_multiplot(self):
        data = [[1, 2], [2, 3], [4, 6]]
        science.draw(
            None,
            dict(
                panels=[
                    dict(
                        log_x=True,
                        log_y=True,
                        series=[dict(name="test", points=data, fit=1, yerr=[0.1] * 3)],
                    ),
                    dict(points=data, mode="logic"),
                ]
            ),
        )
        with self.assertRaises(ValueError):
            science.validate([(0, 1)], {"log_x": True})

    def test_factor(self):
        acceptance.save(
            self.task.work_dir / "数据来源.json",
            [
                dict(kind="修正", value=21.6, raw=216, factor=0.1),
                dict(kind="修正", value=2.16, raw=216, factor=0.1),
            ],
        )
        result = []
        acceptance.evidence(self.task, result)
        self.assertEqual([c["status"] for c in result], ["pass", "issue"])
