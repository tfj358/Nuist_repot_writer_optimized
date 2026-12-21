import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document

import app
import pdf_review as qa


class NoteReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.task = app.Task('notes', Path(tmp.name), {'course': '电路分析'}, 'notes')
        self.task.init_dirs()
        self.task.note_dir.mkdir(exist_ok=True)
        self.chapter = self.task.note_dir / '01-第一章.md'
        self.chapter.write_text('# 第一章\n\\[\nR=\\frac{1\\text{ V}}{10^{-3}}\n\\]\n紧随公式的正文', 'utf8')
        self.task.opts = {'driver': 'dsh'}

    def export(self, src):
        progress = self.task.note_progress()
        self.assertTrue(progress['reviewing'])
        self.assertEqual(progress['pct'], 98)
        src.with_suffix('.pdf').write_bytes(b'PDF')
        return {'ok': True}

    def test_note_revision_and_reuse(self):
        original = self.chapter.read_bytes()
        batches = []

        def render(pdf, folder, mask_cover):
            self.assertFalse(mask_cover)
            return [folder / f'page-{i:04}.png' for i in range(1, 6)]

        def ask(folder, prompt, *args, **kwargs):
            if folder.name == 'plan':
                return '[[0,"compact"]]', set()
            names = [f'page-{i:04}.png' for i in range(1, 6) if f'page-{i:04}.png' in prompt]
            batches.append(len(names))
            results = dict.fromkeys(names, 'PASS')
            if folder.name == 'initial' and 'page-0001.png' in results:
                results['page-0001.png'] = '目录溢出'
            return json.dumps(results), set(names)

        with patch.object(app, 'export_pdf', self.export), patch.object(qa, 'render', render), \
                patch.object(app, 'dsh_launch_command', return_value=(['fake', '--json', '-'], '')), \
                patch.object(qa, 'ask_dsh', ask):
            result = app.export_notes(self.task, 'pdf', {'review_pdf': True})
        self.assertEqual(result['review']['status'], 'revised', result['review'])
        self.assertEqual(batches, [4, 1, 4, 1])
        self.assertEqual(self.chapter.read_bytes(), original)
        restored = app.Task.load(self.task.path)
        self.assertEqual(restored.review, result['review'])
        with patch.object(app, 'build_note_docx') as build:
            self.assertTrue(app.export_notes(restored, 'docx', {})['ok'])
            build.assert_not_called()
        self.chapter.write_text('# 修改后的章节', 'utf8')
        updated = app.export_notes(restored, 'docx', {})
        self.assertFalse(updated['review']['pdf'])
        self.assertEqual(Document(updated['docx']).paragraphs[-1].text, '修改后的章节')

    def test_interrupted_batch_keeps_completed_pages(self):
        pages = [Path(f'page-{i:04}.png') for i in range(1, 6)]
        findings = {}

        def ask(folder, prompt, batch):
            if batch == pages[4:]:
                raise InterruptedError
            names = {page.name for page in batch}
            return json.dumps(dict.fromkeys(names, 'PASS')), names

        with self.assertRaises(InterruptedError):
            qa.inspect_pages(pages, ask, lambda msg: None, '复核', notes=True, findings=findings)
        self.assertEqual(list(findings.values()), ['PASS'] * 4 + ['UNVERIFIED'])

    def test_manual_export_without_review(self):
        with patch.object(app, 'export_pdf', self.export), patch.object(qa, 'review') as review:
            result = app.export_notes(self.task, 'pdf', {})
            review.assert_not_called()
        doc = Document(result['docx'])
        self.assertTrue(doc.paragraphs[-3].paragraph_format.page_break_before)
        self.assertEqual(doc.paragraphs[-2].text, 'R=(1 V)/(10⁻³)')
        self.assertEqual(doc.paragraphs[-1].text, '紧随公式的正文')

    def test_export_failure_preserves_notes(self):
        with patch.object(app, 'export_pdf', return_value={'ok': False, 'error': 'Word'}):
            result = app.export_notes(self.task, 'pdf', {'review_pdf': True})
        self.assertFalse(result['ok'])
        self.assertEqual(self.task.review['status'], 'unverified')
        self.assertTrue(self.chapter.exists())
        self.assertTrue((self.task.out_dir / self.task.review['file']).is_file())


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
