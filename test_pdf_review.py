import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document

import app
import pdf_review as qa


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.task = app.Task('demo', Path(tmp.name), {})
        self.task.init_dirs()
        self.target = self.task.out_dir / 'report.docx'
        doc = Document()
        doc.add_paragraph('Cover')
        doc.add_page_break()
        doc.add_page_break()
        doc.add_paragraph('Gain = 1.586')
        doc.save(self.target)
        self.original = self.target.read_bytes()
        self.pdf = self.target.with_suffix('.pdf')
        self.pdf.write_bytes(b'original')
        self.report = {}

    def run_review(self, problem='空白页', result='PASS', canceled=False):
        def render(pdf, folder, mask_cover):
            self.assertTrue(mask_cover)
            return [folder / f'page-{i:04}.png' for i in range(1, 4 if pdf == self.pdf else 3)]

        def ask(folder, prompt, pages):
            values = {'page-0001.png': 'PASS', 'page-0002.png': result}
            if folder.name == 'initial':
                values.update({'page-0002.png': problem, 'page-0003.png': 'PASS'})
            return json.dumps(values), set(values)

        def export(src):
            src.with_suffix('.pdf').write_bytes(b'revised')
            return {'ok': True}

        with patch.object(qa, 'render', render):
            qa.review(self.target, self.task.work_dir, ask, lambda msg: None,
                      export, self.report, lambda: canceled)

    def test_revision(self):
        self.run_review()
        self.assertEqual(self.report['status'], 'revised')
        self.assertEqual(self.pdf.read_bytes(), b'revised')
        self.assertEqual(len(self.report['recheck']), 2)
        self.assertEqual(Document(self.target).paragraphs[-1].text, 'Gain = 1.586')

    def test_pass(self):
        self.run_review('PASS')
        self.assertEqual(self.report['status'], 'passed')
        self.assertNotIn('recheck', self.report)

    def test_rejected_recheck(self):
        self.run_review(result='裁切')
        self.assertEqual(self.report['status'], 'manual')
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(self.pdf.read_bytes(), b'original')

    def test_cancel(self):
        with self.assertRaises(InterruptedError):
            self.run_review(canceled=True)
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_locked_pdf(self):
        replace = Path.replace

        def locked(path, dest):
            if dest == self.pdf:
                raise PermissionError
            return replace(path, dest)

        with patch.object(Path, 'replace', locked), self.assertRaises(PermissionError):
            self.run_review()
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(self.pdf.read_bytes(), b'original')

    def test_missing_reads_or_results(self):
        pages = [Path('a.png'), Path('b.png')]
        with self.assertRaises(ValueError):
            qa.parse_review('{"a.png":"PASS","b.png":"PASS"}', pages, {'a.png'})
        with self.assertRaises(ValueError):
            qa.parse_review('{"a.png":"PASS"}', pages, {'a.png', 'b.png'})

    def test_no_export(self):
        with patch.object(app, 'export_pdf') as export:
            app.finish_report(self.task, self.target, {'export_pdf': False}, {})
            export.assert_not_called()
        self.task.save()
        restored = app.Task.load(self.task.path)
        self.assertEqual(restored.review['status'], 'skipped')
        self.assertEqual([x['name'] for x in restored.public()['files']], ['report.docx'])

    def test_progress(self):
        self.task.run.state = 'running'
        self.task.run.review_stage = '复核'
        progress = self.task.progress()
        self.assertFalse(progress['complete'])
        self.assertLess(progress['pct'], 100)
        self.assertEqual(progress['stage'], '复核')

    def test_plan_bounds(self):
        with self.assertRaises(ValueError):
            qa.repair_layout(self.target, {'page-0002.png': '标题孤立'},
                             lambda *_: ('[[0,"compact"]]', set()), self.task.work_dir)
        self.assertEqual(self.target.read_bytes(), self.original)
