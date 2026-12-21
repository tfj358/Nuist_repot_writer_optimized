import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document

import app
import content_review as content


class ReviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.task = app.Task('test', Path(folder.name), {})
        self.task.init_dirs()
        self.path = self.task.out_dir / 'report.docx'
        doc = Document()
        doc.add_paragraph('Private cover')
        doc.add_section()
        doc.add_paragraph('放电时间增加，频率升高。')
        doc.save(self.path)
        self.old = self.path.read_bytes()
        self.opts = dict(driver='codex', paste_text='说明放电时间变化对频率的影响', model='writer', effort='low', review_model='reader',
                         review_effort='high', content_review=True, export_pdf=False)
        self.first = dict(checks=[content.check('因果方向', 'issue', 'P3 方向反了')],
                          edits=[dict(paragraph='P3', text='放电时间增加，频率降低。')])
        self.final = dict(checks=[content.check('因果方向', 'pass', 'P3 方向正确')])

    def run_checks(self, *answers):
        replies = iter(answers)
        commands = []

        def respond(folder, prompt, driver, command, env, run, stop, model, images):
            commands.append((model, command, prompt))
            return json.dumps(next(replies)), set()

        with patch.object(app.pdf_review, 'ask_attached', respond), patch.object(app, 'find_codex', return_value='codex'):
            app.finish_report(self.task, self.path, self.opts, {})
        self.assertTrue(commands)
        for model, command, prompt in commands:
            self.assertEqual(model, 'reader')
            self.assertIn('model_reasoning_effort="high"', command)
            self.assertNotIn('Private cover', prompt)
        return self.task.review['content']

    def test_accepted_and_persisted(self):
        result = self.run_checks(self.first, self.final)
        self.assertEqual(result['status'], 'revised', result)
        self.assertIn('降低', Document(self.path).paragraphs[-1].text)
        self.assertEqual(next(self.task.work_dir.rglob('original.docx')).read_bytes(), self.old)
        self.assertTrue((self.task.work_dir / '宿主图片检查.json').exists())
        content.sync_notes(self.task, self.task.review)
        notes = (self.task.out_dir / '制作说明.md').read_text('utf8')
        self.assertEqual(notes.count('宿主最终验收'), 1)
        self.assertIn('已修订正文', notes)
        self.assertIn('跳过逐页复核', notes)
        self.assertEqual(json.loads((self.task.path / '验收.json').read_text('utf8')), self.task.review)

    def test_manual_pdf_preserves_current_checks_only(self):
        self.run_checks(self.final)
        app.record_manual_pdf(self.task, self.path)
        self.assertEqual(self.task.review['content']['status'], 'passed')
        doc = Document(self.path)
        doc.add_paragraph('change')
        doc.save(self.path)
        app.record_manual_pdf(self.task, self.path)
        self.assertEqual(self.task.review['content']['status'], 'unverified')
        self.assertNotIn('checks', self.task.review['content'])
        self.assertIn('已失效', (self.task.out_dir / '制作说明.md').read_text('utf8'))

    def test_missing_recheck(self):
        final = dict(checks=[content.check('无关问题', 'pass', 'P3')])
        self.assertEqual(self.run_checks(self.first, final)['status'], 'manual')
        self.assertEqual(self.path.read_bytes(), self.old)

    def test_unverified_or_changed_numbers(self):
        self.first['edits'][0]['text'] = '新的数值为 123。'
        for reply in [self.first, {}, dict(checks=[]), {'checks': 'pass'}]:
            self.assertEqual(self.run_checks(reply)['status'], 'unverified')
            self.assertEqual(self.path.read_bytes(), self.old)

    def test_false_reference(self):
        reply = dict(checks=[content.check('结论', 'pass', 'P999')])
        self.assertEqual(self.run_checks(reply)['status'], 'manual')

    def test_cancel(self):
        self.task.run.cancel_requested = True
        app.finish_report(self.task, self.path, self.opts, {})
        self.assertEqual(self.task.review['status'], 'canceled')
        self.assertEqual(self.path.read_bytes(), self.old)

    def test_pdf_options(self):
        for notes in (True, False):
            opts = dict(export_pdf=False, review_pdf=True)
            app.normalize_reviews(opts, notes)
            self.assertTrue(opts['export_pdf'])
            opts = dict(export_pdf=False)
            app.normalize_reviews(opts, notes)
            self.assertFalse(opts['review_pdf'])
            opts = {}
            app.normalize_reviews(opts, notes, dict(export_pdf=False, review_pdf=True))
            self.assertFalse(opts['export_pdf'])

    def test_template(self):
        result = content.template_checks(dict(P1='实验目的', P2='一、实验目的', P3='请填写'))
        self.assertEqual(result['status'], 'issue')
        self.assertIn('P2', result['evidence'])
        self.assertIn('P3', result['evidence'])

    def test_rounding_and_markdown(self):
        tables = {'T1': [['V', 'Hz'], ['1', '83.33'], ['2', '166.66']]}
        spec = dict(table='T1', column=2, expression='c1/(12*0.001)', basis='积分常数')
        self.assertEqual(content.recompute(tables, spec)['status'], 'issue')
        source = self.task.mat_dir / 'record.md'
        source.write_text('|V|Hz|\n|---|---|\n|1|83.33|\n|2|166.67|', 'utf8')
        self.task.materials = [dict(path='材料/record.md')]
        self.assertEqual(next(content.markdown_checks(self.task, tables))['status'], 'unknown')
        tables['T1'][2][1] = '166.67'
        self.assertEqual(content.recompute(tables, spec)['status'], 'pass')
        self.assertEqual(next(content.markdown_checks(self.task, tables))['status'], 'pass')

    def test_numeric_conflict_cannot_be_repaired_by_rewording(self):
        reply = dict(self.first, calculations=[dict(table='T1', column=2, expression='c1/3', basis='除以三')])
        checks = []
        edits = content.assess({'P3': '示例'}, {'T1': [['A','B'], ['1', '0.31']]}, {},
                               lambda *_: (json.dumps(reply), set()), self.task.work_dir, [], checks, str)
        self.assertFalse(edits)
        self.assertEqual(checks[-1]['status'], 'issue')

    def test_missing_material_cannot_pass(self):
        self.opts.pop('paste_text')
        self.assertEqual(self.run_checks(self.final)['status'], 'manual')

    def test_invalid_expressions(self):
        for expr in ['c2', 'c1**100', 'foo()', 'c1.__class__', '10', 'c1/0']:
            with self.assertRaises((ValueError, ArithmeticError)):
                content.calculate(expr, ['2', '6'], 2)

    def test_frequency_and_fit(self):
        rows = [['Ui/V', 'T/ms', '示波器 f/Hz', '频率计 f/Hz', '相对偏差'],
                ['1', '10', '100', '100', '0%'], ['2', '5', '200', '200', '0%'],
                ['3', '3.33333', '300', '300', '0%']]
        results = list(content.measurement_checks({'T1': rows}, 'f=100Ui+0 Hz，R²=1.00'))
        self.assertEqual([r['status'] for r in results], ['pass'] * 3)

    def test_duplicate_scan(self):
        f = self.task.mat_dir / 'guide.pdf'
        f.write_bytes(b'sample')
        page = self.task.work_dir / 'page.png'
        self.task.materials = [dict(path='材料/guide.pdf', scan_pages=[1])] * 2
        with patch.object(app.pdf_review, 'render', return_value=[page]) as render:
            app.scan_manifest(self.task)
        render.assert_called_once()
        self.assertEqual(len(self.task.scan_images), 1)
