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
        page.write_bytes(b'rendered')
        self.task.materials = [dict(path='材料/guide.pdf', scan_pages=[1])] * 2
        with patch.object(app.pdf_review, 'render', return_value=[page]) as render:
            app.scan_manifest(self.task)
        render.assert_called_once()
        self.assertEqual(len(self.task.scan_images), 1)


class NoteContentTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.task = app.Task('notes', Path(folder.name), {'course': '电路'}, 'notes')
        self.task.init_dirs()
        self.task.note_dir.mkdir()
        self.task.opts = dict(driver='codex', chapters=['第一章'])
        self.task.materials = [dict(path='材料/课件.txt', role='courseware')]
        (self.task.mat_dir / '课件.txt').write_text('电压恒定时，电阻越大，电流越小。', 'utf8')
        self.chapter = self.task.note_dir / '01-第一章.md'
        self.chapter.write_text('# 第一章\n\n电压恒定时，电阻越大，电流越大。', 'utf8')
        (self.task.note_dir / '00-分析.md').write_text('# 估算\n\n无试卷。', 'utf8')
        (self.task.note_dir / '99-附录.md').write_text('# 附录\n\n欧姆定律', 'utf8')

    def reviewed(self, fail=False):
        calls = []

        def ask(folder, prompt, driver, command, env, run, stop, model, images):
            calls.append((model, command))
            data = json.loads(prompt.splitlines()[-1])
            key = next(k for k, value in data['正文'].items() if '电压恒定' in value)
            if len(calls) == 1:
                reply = dict(checks=[content.check('电流方向', 'issue', key + ' 方向有误')],
                             edits=[dict(paragraph=key, text='电压恒定时，电阻越大，电流越小。')])
            else:
                reply = dict(checks=[content.check('电流方向', 'unknown' if fail else 'pass', key)])
            return json.dumps(reply), set()

        models = [dict(id='reader', efforts=['high'])]
        with patch.object(app.drivers, 'catalog', return_value=(models, '')), \
                patch.object(app, 'find_codex', return_value='codex'), \
                patch.object(app.pdf_review, 'ask_attached', ask):
            result = app.export_notes(self.task, 'docx', dict(content_review=True,
                                      review_model='reader', review_effort='high'))
        self.assertEqual(len(calls), 2, result)
        for model, command in calls:
            self.assertEqual(model, 'reader')
            self.assertIn('model_reasoning_effort="high"', command)
        return result

    def test_accepted_content_only_and_history(self):
        before = self.chapter.read_bytes()
        result = self.reviewed()
        self.assertEqual(result['review']['content']['status'], 'revised')
        self.assertFalse(result['review']['pdf'])
        self.assertEqual(self.chapter.read_bytes(), before)
        self.assertTrue(any('电流越小' in p.text for p in Document(result['docx']).paragraphs))
        restored = app.Task.load(self.task.path)
        self.assertEqual(restored.opts['review_effort'], 'high')
        self.assertEqual(restored.review['content'], result['review']['content'])
        self.assertIn('已修订正文', (self.task.out_dir / '制作说明.md').read_text('utf8'))
        def export(src):
            src.with_suffix('.pdf').write_bytes(b'PDF')
            return {'ok': True}
        with patch.object(app, 'export_pdf', export):
            pdf = app.export_notes(restored, 'pdf', {})
        self.assertEqual(pdf['review']['content'], result['review']['content'])

    def test_updated_material_invalidates_review(self):
        self.reviewed()
        (self.task.mat_dir / '课件.txt').write_text('课件修订', 'utf8')
        result = app.export_notes(self.task, 'docx', {})
        self.assertEqual(result['review']['content']['status'], 'local')
        self.assertFalse(result['review']['pdf'])

    def test_recheck_rejected(self):
        result = self.reviewed(fail=True)
        self.assertEqual(result['review']['content']['status'], 'manual')
        self.assertTrue(any('电流越大' in p.text for p in Document(result['docx']).paragraphs))

    def test_local_missing_and_frequency(self):
        self.chapter.write_text('# 第一章\n\n★★★★★ 必考\n\n[图片缺失：波形]', 'utf8')
        result = app.export_notes(self.task, 'docx', {})
        checks = result['review']['content']['checks']
        self.assertEqual({c['item'] for c in checks if c['status'] == 'issue'}, {'笔记占位符或缺图', '考频依据'})

    def test_long_notes_cover_all_batches(self):
        body = {f'P{n}': '例题' * 5000 for n in range(7)}
        groups = list(content.note_batches(body))
        self.assertGreater(len(groups), 1)
        self.assertEqual([k for batch in groups for k in batch], list(body))

    def test_review_settings_resume_and_validation(self):
        opts = dict(driver='dsh')
        prev = dict(content_review=True, review_model='reader', review_effort='medium')
        with patch.object(app.drivers, 'catalog', return_value=([dict(id='reader', efforts=['medium'])], '')):
            self.assertEqual(app.normalize_reviews(opts, True, prev), prev)
            with self.assertRaises(ValueError):
                app.normalize_reviews(dict(opts, review_effort='high'), True)
