import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document

import app
import content_review as content
import drivers
import pdf_review
import resources
import workflow


class UpdateTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.task = app.Task('test', self.root, {})
        self.task.init_dirs()

    def test_driver_usage(self):
        run = self.task.run
        run.usage['budget'] = 150
        app.consume_codex_event(run, json.dumps(dict(type='turn.completed', usage=dict(
            input_tokens=100, cached_input_tokens=60, output_tokens=20, reasoning_output_tokens=10))))
        self.assertEqual(run.usage['totalTokens'], 120)
        self.assertTrue(run.usage['warned'])
        self.assertEqual(run.usage['phases']['写作']['reasoningTokens'], 10)
        run.phase = '内容复核'
        drivers.wb_event(run, json.dumps(dict(type='result', subtype='success', result='ok', usage=dict(
            input_tokens=5, output_tokens=2, cache_read_input_tokens=3))), '')
        self.assertEqual(run.usage['totalTokens'], 130)
        run.add_usage(dict(inputTokens=4, outputTokens=1, totalTokens=7, cacheReadTokens=2))
        self.assertEqual(run.usage['totalTokens'], 137)
        run.add_usage({})
        self.assertEqual(run.usage['missing'], 1)
        self.assertEqual(run.usage['phases']['内容复核']['totalTokens'], 17)
        with self.assertRaises(ValueError):
            app.normalize_reviews(dict(token_budget='-1'))

    def test_budget_preserves_word(self):
        task = self.task
        doc = Document()
        doc.add_section()
        doc.add_paragraph('欧姆定律')
        path = task.out_dir / '报告.docx'
        doc.save(path)
        before = path.read_bytes()
        task.run.add_usage(dict(totalTokens=12))
        with patch.object(app, 'dsh_launch_command') as launch:
            app.finish_report(task, path, dict(token_budget=10, content_review=True, export_pdf=False), {})
        launch.assert_not_called()
        self.assertIn('预算', task.review['content']['message'])
        self.assertEqual(path.read_bytes(), before)

    def test_locked_output_restores_related_files(self):
        task = self.task
        Document().save(task.cover_path)
        target = task.out_dir / 'report.docx'
        target.write_bytes(b'previous')
        notes = task.out_dir / '制作说明.md'
        notes.write_text('previous', 'utf8')
        replace = Path.replace

        def locked(path, dest):
            if path == target:
                raise PermissionError('locked')
            return replace(path, dest)

        raw = json.dumps(dict(blocks=[dict(type='paragraph', text='new')], notes='new'))
        with patch.object(Path, 'replace', locked), self.assertRaises(PermissionError):
            workflow.render_report(task, raw, target)
        self.assertEqual(target.read_bytes(), b'previous')
        self.assertEqual(notes.read_text('utf8'), 'previous')
        self.assertFalse((task.work_dir / '报告正文.json').exists())

    def test_pdf_cache(self):
        calls = []
        def extract(path, selected, sparse):
            calls.append(selected)
            sparse.append(2)
            return 'text', 2, [2], ''
        path = self.root / 'a.pdf'
        for data, pages in [(b'a', ''), (b'a', ''), (b'a', '2'), (b'b', '2')]:
            path.write_bytes(data)
            sparse = []
            resources.cached_pdf(path, pages, sparse, extract, self.root / 'cache')
            self.assertEqual(sparse, [2])
        self.assertEqual(calls, ['', '2', '2'])

    def test_page_reuse(self):
        versions = []
        for name in ('a', 'b'):
            folder = self.root / name
            folder.mkdir()
            pages = [folder / f'page-{i:04}.png' for i in range(1, 9)]
            for p in pages:
                p.write_bytes(p.name.encode())
            versions.append(pages)
        old, new = versions
        first = {page.name: 'PASS' for page in old}
        first[old[3].name] = '溢出'
        new[3].write_bytes(b'changed')
        reused = pdf_review.reusable_pages(old, new, first)
        seen = []
        def ask(folder, prompt, batch):
            seen.extend(batch)
            names = {p.name for p in batch}
            return json.dumps(dict.fromkeys(names, 'PASS')), names
        result = pdf_review.inspect_pages(new, ask, str, '复查', reused=reused)
        self.assertEqual(seen, new[2:5])
        self.assertEqual(len(result), 8)
        self.assertEqual(pdf_review.reusable_pages(old, new[1:], first), [])

    def test_evidence_and_batch_reuse(self):
        source = {'课件': '放大器' * 10000 + '滤波器截止频率'}
        scans = [Path(f'{i}.png') for i in range(1, 7)]
        source.update({p.name: f'试卷 第 {p.stem} 页' for p in scans})
        context, pages, partial = content.select_sources(source, {'P1': '滤波器截止频率 第 6 页'}, scans, 1500)
        self.assertTrue(partial)
        self.assertIn('截止频率', str(context))
        self.assertEqual(pages[0], scans[-1])
        source = {'首轮待核对项': [(2, '误差')], '已修订段落': ['P2']}
        findings = []
        with patch.object(content, 'assess', return_value=[]) as assess:
            content.assess_notes({'P1': '正确', 'P2': '修订'}, {}, source, None, self.root, [], findings,
                                 str, str, [['P1'], ['P2']], [dict(batch=1, status='pass')])
        self.assertEqual(assess.call_count, 1)
        self.assertTrue(findings[0]['reused'])

    def test_report_rechecks_only_affected_section(self):
        doc = Document()
        doc.add_section()
        doc.add_heading('一、原理', 1)
        doc.add_paragraph('电阻越大，电流越大。')
        doc.add_heading('二、仪器', 1)
        doc.add_paragraph('数字万用表')
        path = self.task.out_dir / 'test.docx'
        doc.save(path)
        calls = []

        def ask(folder, prompt, images):
            data = json.loads(prompt.splitlines()[-1])['正文']
            calls.append(data)
            key = next(k for k, v in data.items() if '电阻' in v)
            if len(calls) == 1:
                return json.dumps(dict(checks=[content.check('方向', 'issue', key)],
                                       edits=[dict(paragraph=key, text='电阻越大，电流越小。')])), set()
            return json.dumps(dict(checks=[content.check('方向', 'pass', key)])), set()

        result = {}
        content.review(self.task, path, dict(content_review=True, paste_text='电压恒定时，电阻越大，电流越小。'),
                       ask, str, str, result)
        self.assertEqual(result['status'], 'revised')
        self.assertIn('数字万用表', calls[0].values())
        self.assertNotIn('数字万用表', calls[1].values())

    def test_report_contract(self):
        task = self.task
        for driver in ('codex', 'dsh', 'workbuddy'):
            prompt = workflow.prompt(task, {}, dict(skill_root=self.root), driver, {}, task.out_dir / 'f.docx', None)
            self.assertIn(workflow.HOST_REPORT, prompt)
        doc = Document()
        doc.add_paragraph('Cover')
        doc.add_section()
        doc.save(task.cover_path)
        path = task.out_dir / 'report.docx'
        blocks = [dict(type='heading', text='一、分析'), dict(type='equation', text='R = U/I'),
                  dict(type='table', id='t', rows=[['U/V', 'I/mA'], [1, 2], [2, 4]]),
                  dict(type='chart', source='t', x=0, y=1, log_x=True, caption='图1 伏安特性')]
        workflow.render_report(task, json.dumps(dict(blocks=blocks, notes='ok')), path)
        doc, body, _, tables = content.read_body(path)
        self.assertEqual(doc.paragraphs[0].text, 'Cover')
        self.assertIn('R = U/I', body.values())
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertTrue(doc.tables[0]._tbl.xpath('./w:tr[1]/w:trPr/w:tblHeader'))
        self.assertEqual(tables['T1'][1], ['1', '2'])
        self.assertTrue((task.work_dir / '报告结构规划.json').is_file())
