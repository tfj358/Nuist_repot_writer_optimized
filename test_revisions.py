"""Regressions for report snapshots, evidence constraints and local revisions."""
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from docx import Document
from docx.shared import Cm
from PIL import Image

import app
import content_review as content
import layout12
import revisions as rv
import workflow


class Revisions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.t = app.Task('demo', Path(folder.name), {'name': '封面署名'})
        self.t.init_dirs()
        self.t.opts = dict(driver='codex', export_pdf=False, review_pdf=False, paste_text='电压为 2 V。')
        self.target = self.t.out_dir / '实验报告.docx'
        doc = Document()
        doc.add_paragraph('封面署名')
        doc.add_section()
        doc.save(self.t.cover_path)
        self.render([dict(type='paragraph', text='电压保持稳定。')])
        self.edit = dict(paragraph='P3', text='输入电压为 2 V。', basis='原始条件', source='粘贴材料')

    def render(self, blocks):
        workflow.render_report(self.t, json.dumps(dict(blocks=blocks, notes='原稿说明')), self.target)
        self.t.review = dict(file=self.target.name, docx_hash=rv.digest(self.target), pdf=False)
        self.t.save()

    def test_failed_revision_progress_is_explicit_and_keeps_original(self):
        before = rv.digest(self.target)
        during = []
        self.assertEqual(self.run_edit(check='T1', hook=lambda: during.append(self.t.progress())), 'failed')
        self.assertEqual(self.t.run.phase, '局部复查')
        self.assertEqual(during[0]['state'], 'running')
        self.assertTrue(during[0]['revision'])
        self.assertEqual(during[0]['steps'], [])
        progress = self.t.progress()
        self.assertTrue(progress['revision'])
        self.assertEqual(progress['pct'], 0)
        self.assertEqual(progress['stage'], '局部修改失败，已保留原稿')
        self.assertFalse(progress['complete'])
        self.assertEqual(progress['steps'], [])
        self.assertEqual(rv.digest(self.target), before)

    def run_edit(self, edits=None, check='P3', hook=None, **options):
        def answer(t, opts, env, workspace, prompt, pages=(), *, reviewing):
            if '封面署名' in prompt:
                raise RuntimeError('封面泄露')
            if reviewing:
                if hook:
                    hook()
                reply = dict(checks=[content.check('复核', 'pass', check)])
            else:
                reply = dict(edits=edits or [self.edit])
            return json.dumps(reply), {p.name for p in pages}

        with patch.object(app, 'ask_model', answer):
            response = app.start_revision(self.t, dict(instruction='根据材料补充电压', **options))
            self.assertTrue(response['ok'])
            limit = time.monotonic() + 12
            while self.t.run.state == 'running' and time.monotonic() < limit:
                time.sleep(0.03)
        return self.t.run.state

    def test_legacy_bare_latex_paragraph_is_repaired_as_omml(self):
        doc = Document()
        original = r"G=20\lg\left|A_u\right|,\qquad f_{BW}=f_H-f_L"
        paragraph = doc.add_paragraph(original)
        rv.replace_text(paragraph, 'paragraph', original,
                        {'text': original, 'basis': '公式对象修复', 'source': '粘贴材料'},
                        str, {'粘贴材料': original}, {})
        self.assertTrue(paragraph._p.xpath('./m:oMath'))
        self.assertFalse(paragraph._p.xpath('.//w:t'))
        self.assertEqual(len(paragraph._p.xpath('.//m:sSub')), 4)

    def test_edit_copy_history_and_manual_text(self):
        base = rv.capture_current(self.t)
        preview = rv.open_copy(self.t, base, 'docx')
        preview.write_bytes(b'modified preview')
        self.assertNotEqual(preview, rv.open_copy(self.t, base, 'docx'))
        doc = Document(self.target)
        doc.add_paragraph('我保留的文字。')
        doc.save(self.target)
        original = rv.digest(self.target)
        self.assertTrue(rv.list_versions(self.t)['external'])
        self.assertEqual(self.run_edit(api_key='dummy-secret'), 'done', self.t.run.lines)
        self.assertEqual(original, rv.digest(self.target))
        dst = rv.current_file(self.t)
        self.assertNotEqual(dst, self.target)
        self.assertEqual(Document(dst).paragraphs[-1].text, '我保留的文字。')
        history = rv.list_versions(self.t)
        self.assertEqual([row['label'] for row in history['versions']], ['局部修订稿', '手动编辑稿', '历史稿'])
        self.assertIn('2', rv.body_for(self.t, history['current_id'])['word_index']['P3']['value'])
        self.assertEqual(app.Task.load(self.t.path).review, self.t.review)
        self.assertNotIn('dummy-secret', (self.t.path / 'task.json').read_text('utf8'))
        self.assertEqual(self.run_edit(base_id=base), 'done', self.t.run.lines)
        self.assertNotIn('我保留的文字。', Document(rv.current_file(self.t)).paragraphs[-1].text)
        self.assertTrue(dst.is_file())

    def test_manual_changes_cancel_and_failed_checks(self):
        initial = self.t.review.copy()
        self.assertEqual(self.run_edit(check='T1'), 'failed')
        self.assertEqual(self.run_edit(hook=lambda: setattr(self.t.run, 'cancel_requested', True)), 'canceled')
        self.assertEqual(self.run_edit(hook=lambda: self.t.info.update(title='材料已改变')), 'failed')

        def modify():
            doc = Document(self.target)
            doc.add_paragraph('手工追加')
            doc.save(self.target)

        self.assertEqual(self.run_edit(hook=modify), 'failed')
        self.assertEqual(self.t.review, initial)
        self.assertEqual(Document(self.target).paragraphs[-1].text, '手工追加')
        self.assertEqual(len(rv.list_versions(self.t)['versions']), 1)

    def test_publish_rolls_back_on_write_failure(self):
        initial = self.t.review.copy()
        before = (self.t.work_dir / rv.BODY).read_bytes()
        with patch.object(app.acceptance, 'finish', side_effect=OSError('locked')):
            self.assertEqual(self.run_edit(), 'failed')
        self.assertEqual(self.t.review, initial)
        self.assertEqual((self.t.work_dir / rv.BODY).read_bytes(), before)
        self.assertEqual(list(self.t.out_dir.glob('*.docx')), [self.target])
        self.assertEqual(len(rv.list_versions(self.t)['versions']), 1)

    def test_snapshot_path_and_integrity(self):
        key = rv.capture_current(self.t)
        rv.source_file(self.t, key).write_bytes(b'damaged')
        for invalid in (key, '../', '', 3):
            with self.assertRaises(ValueError):
                rv.source_file(self.t, invalid)
        self.t.run.state = 'running'
        with self.assertRaises(ValueError):
            app.start_revision(self.t, dict(instruction='改写'))

    def test_signed_and_measured_values(self):
        original = layout12.protect('实测为 -5.00 V。')
        rv.check_numbers(original, '实测值为 −5.00 V。', self.edit, {}, {})
        for altered in ('实测值为 5.00 V。', '实测值为 0 V。', '实测值为 +5.00 V。'):
            with self.assertRaises(ValueError):
                rv.check_numbers(original, altered, self.edit, {'粘贴材料': altered}, {})
        self.assertEqual(content.number(layout12.protect('-5.00')), -5)
        self.assertEqual(self.run_edit([dict(self.edit, text='输入电压为 42 V。')]), 'failed')
        self.assertEqual(self.run_edit([dict(self.edit, paragraph='P1')]), 'failed')

    def test_table_recompute_redraw_and_protect(self):
        rows = [['输入', '实测', '计算值'], [1, 5, 0], [2, 6, 0], [3, 7, 0]]
        self.render([dict(type='table', id='t', rows=rows),
                     dict(type='chart', source='t', x=0, y=2, caption='图1 计算曲线')])
        edit = dict(paragraph='T1', column=3, expression='c2-c1', digits=1, basis='取差')
        self.assertEqual(self.run_edit([dict(edit, column=2)], 'T1'), 'failed')
        self.assertEqual(self.run_edit([edit], 'T1'), 'done', self.t.run.lines)
        doc = Document(rv.current_file(self.t))
        self.assertEqual([c.text for c in doc.tables[0].rows[-1].cells], ['3', '7', '4.0'])
        self.assertNotEqual(app.pdf_review.content_signature(rv.current_file(self.t))[1],
                            app.pdf_review.content_signature(self.target)[1])

    def test_image_and_formula_changes(self):
        pic = self.t.mat_dir / 'a.png'
        Image.new('RGB', (160, 80), 'yellow').save(pic)
        self.t.materials = [dict(path='材料/a.png', kind='图片')]
        self.render([dict(type='image', path='材料/a.png', caption='图1 原始照片'),
                     dict(type='equation', text='y=a*x')])
        edits = [dict(paragraph='P3', width_cm=10, basis='增大宽度'),
                 dict(paragraph='P5', text='y=ax', basis='公式排版')]
        self.assertEqual(self.run_edit(edits, 'P3、P5'), 'done', self.t.run.lines)
        doc = Document(rv.current_file(self.t))
        self.assertEqual(doc.inline_shapes[0].width, Cm(10))
        self.assertEqual(doc.inline_shapes[0].height, Cm(5))
        self.assertTrue(doc.paragraphs[-1]._p.xpath('.//m:oMath'))

    def test_automatic_recheck_with_a_source(self):
        replies = iter([dict(checks=[content.check('条件', 'issue', 'P3 未写清')], edits=[self.edit]),
                        dict(checks=[content.check('条件', 'pass', 'P3 已交代')])])
        with patch.object(app, 'ask_model', side_effect=lambda *a, **k: (json.dumps(next(replies)), set())):
            app.finish_report(self.t, self.target, dict(self.t.opts, content_review=True), {})
        self.assertEqual(self.t.review['content']['status'], 'revised', self.t.review)
        self.assertEqual(self.t.review['content']['diff'][0]['source'], '粘贴材料')
        self.assertEqual(rv.list_versions(self.t)['versions'][0]['label'], '自动修订稿')
        self.assertIn('2', rv.body_for(self.t, self.t.review['current_id'])['blocks'][0]['text'])

    def test_changed_during_review_does_not_mispair_pdf(self):
        def edit(*args):
            d = Document(self.target)
            d.paragraphs[-1].text = '用户编辑'
            d.save(self.target)
            raise ValueError('外部改动')

        def export(path):
            path.with_suffix('.pdf').write_text(Document(path).paragraphs[-1].text, 'utf8')
            return {'ok': True}

        with patch.object(content, 'review', edit), patch.object(app, 'export_pdf', export):
            app.finish_report(self.t, self.target, dict(self.t.opts, export_pdf=True), {})
        self.assertEqual(self.t.review['status'], 'unverified')
        self.assertEqual(rv.source_file(self.t, self.t.review['draft_id'], 'pdf').read_text('utf8'), '电压保持稳定。')
        self.assertEqual(rv.list_versions(self.t)['versions'][0]['label'], '手动编辑稿')

    def test_outdated_outline_cannot_supply_evidence(self):
        (self.t.work_dir / '课程模板大纲.md').write_text('旧模板', 'utf8')
        self.assertNotIn('课程模板大纲（仅结构）', content.references(self.t, {}, []))
        rv.write_json(self.t.path / '任务清单.json', {'排版参考': '_work/课程模板大纲.md'})
        checks = []
        self.assertIn('课程模板大纲（仅结构）', content.references(self.t, {}, checks))
        self.assertEqual(checks[0]['status'], 'unknown')
        self.t.template = {'text': '模板/outline.txt'}
        (self.t.template_dir / 'outline.txt').write_text('一、目的\n旧实验结果为 32 V', 'utf8')
        sources = content.references(self.t, {}, [])
        self.assertNotIn('课程模板大纲（仅结构）', sources)
        self.assertNotIn('32 V', sources['教师模板（仅结构）'])

    def test_only_selected_validated_traces(self):
        path = self.t.out_dir / '实验工具附件.zip'
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('result.json', json.dumps(dict(validated=True, selected=2)))
            for attempt in [1, 2]:
                z.writestr(f'attempt-{attempt}/trace.csv', 'a,b\n2,5\n')
        obj = {'_attachment_hash': rv.digest(path)}
        self.assertEqual(list(rv.sampling_sources(self.t, obj)), ['运行采样/attempt-2/trace.csv'])
        path.write_bytes(b'stale')
        self.assertFalse(rv.sampling_sources(self.t, obj))

    def test_photo_review_after_word_edit_without_source_path(self):
        image = self.t.mat_dir / 'observation.png'
        Image.new('RGB', (32, 32)).save(image)
        rel = image.relative_to(self.t.path).as_posix()
        self.t.materials = [dict(path=rel)]
        plan = dict(blocks=[dict(type='image', caption='手工插图')])
        (self.t.work_dir / '报告正文.json').write_text(json.dumps(plan), encoding='utf8')

        def ask(folder, prompt, paths):
            names = {path.name for path in paths}
            return json.dumps(dict.fromkeys(names, 'PASS')), names

        result = {}
        content.review_photos(self.t, self.target, ask, lambda _: None, str, result)
        self.assertEqual('passed', result['status'])
        self.assertEqual([rel], [row['path'] for row in result['items']])
        self.assertEqual('', result['items'][0]['caption'])

    def test_missing_value_and_table_tail(self):
        rows = [['记录', '数值'], *[[i, 3] for i in range(8)], [9, None]]
        self.render([dict(type='table', rows=rows)])
        table = Document(self.target).tables[0]
        self.assertEqual(table.rows[-1].cells[1].text, '—')
        self.assertTrue(table.rows[-2].cells[0].paragraphs[0].paragraph_format.keep_with_next)

    def test_nested_delimiters_and_native_scripts(self):
        raw = r"\left[1-\left(\frac{3.25}{\sqrt[3]{x_i^2}}\right)^2\right]\times100\%"
        self.render([dict(type='paragraph', text='（1）计算相对变化。'), dict(type='equation', text=raw),
                     dict(type='paragraph', text=r'其中 \(G=20\lg\left|A_u\right|\) 表示增益。'),
                     dict(type='table', rows=[['参数', '表达式'], ['范数', r'$\left\lVert v_i\right\rVert$']])])
        doc = Document(self.target)
        self.assertTrue(doc.paragraphs[2].paragraph_format.keep_with_next)
        eq = doc.paragraphs[3]
        self.assertTrue(eq.paragraph_format.keep_together)
        self.assertEqual(len(eq._p.xpath('.//m:d')), 2)
        self.assertTrue(eq._p.xpath('.//m:sSup/m:e/m:d/m:e/m:f/m:den/m:rad/m:e/m:sSubSup'))
        self.assertIn('√[3](x_{i}^{2})', layout12.math_text(eq._p))
        self.assertEqual(doc.paragraphs[4].text, '其中  表示增益。')
        self.assertIn('|A_{u}|', layout12.math_text(doc.paragraphs[4]._p))
        self.assertEqual(layout12.math_text(doc.tables[0].cell(1, 1)._tc), '‖v_{i}‖')
        self.assertFalse(any('\\' in text for text in doc.element.body.xpath('.//w:t/text()')))

    def test_local_repair_round_trip_without_model(self):
        expressions = [r'G=20\lg\left|A_u\right|,\qquad f_{BW}=f_H-f_L',
                       r"\frac{P_{o}-P_{o}'}{P_{o}}\times100\%=\left[1-\left(\frac{3}{4}\right)^2\right]\times100\%"]
        self.render([dict(type='equation', text=value) for value in expressions])
        # Reproduce the original renderer's failure mode, including the old block map.
        doc = Document(self.target)
        for p, raw in zip(doc.paragraphs[2:], expressions):
            p.text = raw
        doc.save(self.target)
        self.t.review['docx_hash'] = rv.digest(self.target)
        key = rv.capture_current(self.t)
        target = self.t.work_dir / 'fixed.docx'
        with patch.object(content, 'references', side_effect=AssertionError('unneeded evidence lookup')):
            obj, review = rv.propose(self.t, key, '公式渲染有问题，改一下', target, self.fail, str, str)
        self.assertEqual(review['changed'], ['P3', 'P4'])
        self.assertTrue(all(r['word_math'] == dict(objects=1, plain_text='') for r in review['diff']))
        self.assertEqual(review['method'], 'word_math')
        self.assertEqual([b['text'] for b in obj['blocks']], expressions)
        self.assertEqual(rv.digest(self.target), self.t.review['docx_hash'])
        self.assertEqual(len(Document(target).element.body.xpath('.//m:oMath')), 2)
        self.assertFalse(rv.formula_request('只调整第 3 页公式排版'))
        self.assertFalse(rv.formula_request('修复公式显示，顺便修改数据'))
        self.assertFalse(layout12.bare_formula(r'D:\frac\output.txt'))
        self.assertFalse(layout12.bare_formula('rst_n = 0'))

    def test_unsupported_math_is_flagged_and_source_preserved_outside_word(self):
        raw = r'\left[\frac{1}{2}'
        self.render([dict(type='equation', text=raw), dict(type='paragraph', text=r'代入 $\unknown{x}$ 后。')])
        doc = Document(self.target)
        self.assertEqual(doc.paragraphs[2].text, layout12.UNRENDERED)
        self.assertEqual(doc.paragraphs[3].text, '代入 ' + layout12.UNRENDERED + ' 后。')
        self.assertIn(raw, (self.t.out_dir / '制作说明.md').read_text('utf8'))
        result = {}
        content.review(self.t, self.target, {}, self.fail, str, str, result)
        self.assertEqual(len([r for r in result['checks'] if r['item'] == '公式排版' and r['status'] == 'issue']), 2)
        for invalid in [r'\frac{1}', r'x^', r'\left|x', r'x\right]', r'\sqrt[3{x}']:
            with self.assertRaises(ValueError):
                layout12.formula(invalid)

    def test_local_repair_with_pdf_review(self):
        raw = r'G=20\lg\left|A_u\right|'
        self.render([dict(type='equation', text=raw)])
        doc = Document(self.target)
        doc.paragraphs[-1].text = raw
        doc.save(self.target)
        self.t.review['docx_hash'] = rv.digest(self.target)

        def export(path):
            self.assertTrue(Document(path).paragraphs[-1]._p.xpath('./m:oMath/m:d'))
            path.with_suffix('.pdf').write_bytes(b'pdf')
            return dict(ok=True, cover_pages=1)

        def review(path, folder, ask, stage, export, report, canceled):
            report.update(status='passed', message='逐页复查通过')

        with patch.object(app, 'ask_model') as model, patch.object(app, 'export_pdf', export), \
                patch.object(app.pdf_review, 'review', side_effect=review) as inspect:
            app.start_revision(self.t, dict(instruction='修复公式乱码', export_pdf=True, review_pdf=True))
            limit = time.monotonic() + 10
            while self.t.run.state == 'running' and time.monotonic() < limit:
                time.sleep(.03)
            self.assertEqual(self.t.run.state, 'done', self.t.run.lines)
            model.assert_not_called()
            inspect.assert_called_once()
        self.assertTrue(rv.current_file(self.t).with_suffix('.pdf').exists())
        self.assertEqual(app.Task.load(self.t.path).progress()['stage'], '已另存修订版')

    def test_bad_legacy_formula_preserves_original_after_restart(self):
        self.render([dict(type='equation', text=r'G=\left|A_u\right|')])
        doc = Document(self.target)
        doc.paragraphs[-1].text = r'G=\left|A_u'
        doc.save(self.target)
        original = rv.digest(self.target)
        self.t.review['docx_hash'] = original
        with patch.object(app, 'ask_model') as model:
            app.start_revision(self.t, dict(instruction='公式渲染有问题，改一下'))
            limit = time.monotonic() + 10
            while self.t.run.state == 'running' and time.monotonic() < limit:
                time.sleep(.03)
            self.assertEqual(self.t.run.state, 'failed')
            model.assert_not_called()
        restored = app.Task.load(self.t.path)
        self.assertEqual(rv.digest(rv.current_file(restored)), original)
        self.assertEqual(restored.progress()['stage'], '局部修改失败，已保留原稿')
        self.assertEqual(restored.progress()['steps'], [])
        self.assertEqual(restored.progress()['pct'], 0)
