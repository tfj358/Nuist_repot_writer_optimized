"""Offline regression checks for report and notes delivery."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen, Request
from urllib.error import HTTPError

from docx import Document
from docx.shared import Pt
from PIL import Image

import app
import content_review
import workflow


class Update10(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.task = app.Task('demo', self.root / 'demo', {'course': 'EDA'})
        self.task.init_dirs()

    def test_distinct_text_and_lazy_migration(self):
        t = self.task
        a, b = self.root / '实验一.md', self.root / '实验一.docx'
        a.write_text('A = 2.17 V', 'utf8')
        doc = Document()
        doc.add_paragraph('B = 8.21 V')
        doc.save(b)
        t.materials = [app.ingest_file(t, p, []) for p in (a, b)]
        def check():
            self.assertEqual([(t.path / row['text']).read_text('utf8') for row in t.materials],
                             ['A = 2.17 V', 'B = 8.21 V'])
        check()
        t.materials[0]['text'] = t.materials[1]['text']
        app.fix_shared_extractions(t)
        check()
        original = t.material_version()
        app.fix_shared_extractions(t)
        self.assertEqual(original, t.material_version())

    def test_page_range_never_silently_expands(self):
        self.assertEqual(app.parse_page_range('1 - 5，8', 12)[0], [1, 2, 3, 4, 5, 8])
        self.assertEqual(app.parse_page_range('', 3)[0], [1, 2, 3])
        for spec in ['55-60', '2,99', '0', 'abc', '---', '1-20']:
            with self.assertRaises(app.MaterialRangeError):
                app.parse_page_range(spec, 12)

    def test_sparse_render_cache(self):
        t = self.task
        src = t.mat_dir / 'a.pdf'
        src.write_bytes(b'PDF')
        t.materials = [dict(path='材料/a.pdf', scan_pages=[4])]
        def render(path, folder, numbers):
            folder.mkdir()
            self.assertEqual(numbers, [4])
            page = folder / 'page-0004.png'
            Image.new('RGB', (40, 40)).save(page)
            return [page]
        with patch.object(app.pdf_review, 'render', side_effect=render) as fn:
            for _ in range(2):
                self.assertIn('第 4 页', app.scan_manifest(t))
            self.assertEqual(fn.call_count, 1)
            src.write_bytes(b'PDF changed')
            app.scan_manifest(t)
            self.assertEqual(fn.call_count, 2)

    def render(self, key='EDA设计与仿真'):
        t = self.task
        cover = Document()
        cover.styles['Normal'].font.size = Pt(18)
        cover.add_paragraph('PRIVATE 1')
        cover.add_section()
        cover.add_paragraph('PRIVATE 2')
        cover.add_section()
        cover.save(t.cover_path)
        t.opts = dict(course_key=key)
        target = t.out_dir / 'report.docx'
        blocks = [dict(type='heading', level=1, text='一、目的'), dict(type='paragraph', text='实验数据')]
        workflow.render_report(t, json.dumps(dict(blocks=blocks, notes='测试')), target)
        return target

    def test_profile_and_two_cover_sections(self):
        for key in ['模电实验', '数电实验', '工程制图', 'EDA设计与仿真', 'none']:
            target = self.render(key)
            doc, body, _, _ = content_review.read_body(target)
            self.assertNotIn('PRIVATE', str(body))
            self.assertIn('实验数据', body.values())
            self.assertEqual(doc.styles['Normal'].font.size.pt, 18)
            self.assertEqual(doc.styles['RW Normal'].font.size.pt, workflow.layout_profile(key)['body_pt'])
            self.assertEqual(str(doc.styles['RW Heading 1'].font.color.rgb), '000000')

    def test_explicit_teacher_style(self):
        t = self.task
        doc = Document()
        doc.styles['Normal'].font.size = Pt(13)
        doc.styles['Normal'].paragraph_format.line_spacing = 1.5
        doc.save(t.template_dir / 'style.docx')
        t.template = {'path': '模板/style.docx'}
        report = Document(self.render())
        self.assertEqual(report.styles['RW Normal'].font.size.pt, 13)
        self.assertEqual(report.styles['RW Normal'].paragraph_format.line_spacing, 1.5)

    def test_optional_photo_check(self):
        t = self.task
        target = self.render()
        src = t.mat_dir / 'wave.png'
        Image.new('RGB', (80, 80)).save(src)
        t.materials = [dict(path='材料/wave.png', image_hint='结果波形')]
        def answer(folder, prompt, *args):
            self.assertIn('结果波形', prompt)
            self.assertNotIn('PRIVATE', prompt)
            return '{"evidence-001.png":"PASS"}', {'evidence-001.png'}
        opts = dict(driver='codex', export_pdf=False)
        with patch.object(app, 'find_codex', return_value='codex'), patch.object(
                app.pdf_review, 'ask_attached', side_effect=answer) as ask:
            app.finish_report(t, target, opts, {})
            ask.assert_not_called()
            opts['image_review'] = True
            app.finish_report(t, target, opts, {})
            self.assertEqual(t.review['photos']['status'], 'passed', t.review)
            ask.side_effect = lambda *a: ('{"evidence-001.png":"PASS"}', set())
            app.finish_report(t, target, opts, {})
            self.assertEqual(t.review['photos']['status'], 'unverified')

    def test_template_is_not_evidence(self):
        t = self.task
        path = t.mat_dir / '模板.md'
        path.write_text('|f|V|\n|---|---|\n|1|2|\n|2|3|', 'utf8')
        t.materials = [dict(path='材料/模板.md', format_only=True)]
        self.assertNotIn('材料/模板.md', content_review.references(t, {}, []))
        self.assertFalse(list(content_review.markdown_checks(t, {'T1': [['f','V'],['1','4'],['2','5']]})))

    def notes(self):
        t = app.Task('N', self.root / 'N', {'course': 'Test'}, 'notes')
        t.init_dirs()
        t.note_dir.mkdir()
        for f in ('00-分析.md', '01-绪论.md', '99-附录.md'):
            (t.note_dir / f).write_text('# Original chapter', 'utf8')
        t.opts = {'driver':'codex'}
        target = t.out_dir / '复习笔记整合版.docx'
        target.write_bytes(b'old')
        target.with_suffix('.pdf').write_bytes(b'old-pdf')
        return t, target

    def test_launch_failure_preserves_pair(self):
        t, target = self.notes()
        with patch.object(app, 'find_codex', return_value=sys.executable), patch.object(
                app, 'build_note_prompt', return_value='dummy'), patch.object(
                app.drivers, 'command', return_value=['dummy']), patch.object(
                app.subprocess, 'Popen', side_effect=OSError('launch error')):
            result = app.start_run(t, dict(t.opts))
        self.assertFalse(result['ok'])
        self.assertEqual(target.read_bytes(), b'old')
        self.assertEqual(target.with_suffix('.pdf').read_bytes(), b'old-pdf')
        self.assertTrue((t.note_dir / '01-绪论.md').is_file())

    def test_partial_pdf_never_replaces_existing_pair(self):
        t, target = self.notes()
        with patch.object(app, 'export_pdf', return_value={'ok':False,'error':'Word offline'}):
            self.assertFalse(app.export_notes(t, 'pdf', {})['ok'])
        self.assertEqual(target.read_bytes(), b'old')
        self.assertEqual(target.with_suffix('.pdf').read_bytes(), b'old-pdf')
        self.assertLess(t.note_progress()['pct'], 100)
        self.assertTrue((t.path / t.review['partial_path']).is_file())

    def test_incomplete_report_on_reopen(self):
        t = self.task
        target = self.render()
        t.review = dict(file=target.name, pdf_requested=True, pdf=False)
        for state in ('idle', 'done'):
            t.run.state = state
            status = t.progress()
            self.assertFalse(status['complete'])
            self.assertEqual(status['pct'], 98)
            self.assertEqual(status['steps'][3]['state'], 'failed')

    def test_stale_reviews(self):
        t = self.task
        target = self.render()
        pdf = target.with_suffix('.pdf')
        pdf.write_bytes(b'original')
        t.review = dict(file=target.name, pdf=True, status='passed', content=dict(status='passed'))
        with patch.object(content_review, 'sync_notes'):
            app.save_review(t, target)
        pdf.write_bytes(b'edited')
        app.validate_delivery(t)
        self.assertEqual(t.review['status'], 'unverified')
        self.assertEqual(t.review['content']['status'], 'passed')
        target.write_bytes(b'changed')
        app.validate_delivery(t)
        self.assertEqual(t.review['content']['status'], 'unverified')

    def test_start_after_short_chapter_read(self):
        t = app.Task('draft', self.root / 'draft', {'course':'Test'}, 'notes')
        t.init_dirs()
        t.save()
        with patch.object(app, 'TASK_INDEX', {t.id:t}):
            server = app.LocalServer(('127.0.0.1', 0), app.Handler)
            self.addCleanup(server.server_close)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            url = f'http://127.0.0.1:{server.server_port}/api/note/task'
            request = Request(url, json.dumps(dict(taskId=t.id, info=dict(course='After'))).encode(),
                              {'X-Material-Version': t.material_version()})
            locked = threading.Event()
            def brief_read():
                with t.start_lock:
                    locked.set()
                    threading.Event().wait(0.2)
            worker = threading.Thread(target=brief_read)
            worker.start()
            self.assertTrue(locked.wait(2))
            with urlopen(request, timeout=5) as r:
                self.assertEqual(json.load(r)['task']['info']['course'], 'After')
            worker.join()

    def test_history_loads_renamed_directory_without_rewriting_original(self):
        self.task.review = {'task_id': self.task.id}
        self.task.save()
        folder = self.task.path.rename(self.root / 'restored')
        before = (folder / 'task.json').read_bytes()
        with patch.object(app, 'TASKS', self.root), patch.object(app, 'TASK_INDEX', {}):
            record = app.Task.load(folder)
            self.assertEqual(record.id, folder.name)
            reopened = app.get_task(record.id)
            self.assertEqual(reopened.path, folder)
            self.assertEqual(reopened.review['task_id'], folder.name)
            self.assertEqual(reopened.public()['id'], folder.name)
        self.assertEqual((folder / 'task.json').read_bytes(), before)

    def test_history_paging_and_stale_window(self):
        t = self.task
        t.save()
        with patch.object(app, 'TASKS', self.root), patch.object(app, 'TASK_INDEX', {t.id:t}):
            for i in range(35):
                app.new_task({'course': 'Subject-%02d' % i}, 'notes')
            server = app.LocalServer(('127.0.0.1', 0), app.Handler)
            self.addCleanup(server.server_close)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            url = f'http://127.0.0.1:{server.server_port}/api/'
            with urlopen(url+'tasks?kind=notes&limit=20&offset=20') as r:
                self.assertEqual(len(json.load(r)['tasks']), 15)
            with urlopen(url+'tasks?search=Subject-31') as r:
                self.assertEqual(json.load(r)['total'], 1)
            req = Request(url+'task/demo/materials/remove', b'{}', {'X-Material-Version':'outdated'})
            with self.assertRaises(HTTPError) as e:
                urlopen(req)
            self.assertEqual(e.exception.code, 409)
