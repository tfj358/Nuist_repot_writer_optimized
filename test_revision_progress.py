"""Only revision outcomes and elapsed time survive an application restart."""
import json
import tempfile
import unittest
from pathlib import Path

import app


class RevisionProgress(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.task = app.Task('demo', self.path, {})
        self.task.init_dirs()
        self.task.review = dict(file='report.docx', pdf=True, pdf_requested=True)
        for name in ('report.docx', 'report.pdf'):
            (self.task.out_dir / name).write_bytes(b'report')

    def test_restart_after_final_save(self):
        run = self.task.run
        run.is_revision = True
        run.state = 'running'
        run.started = '2025-03-12T10:00:00'
        run.finished = '2025-03-12T10:00:57'
        run.add('error', 'private error')
        for state in ('done', 'failed', 'canceled'):
            with self.subTest(state=state):
                self.task.save(revision_state=state)
                record = json.loads((self.path / 'task.json').read_text('utf-8'))['revision_run']
                self.assertEqual(record, dict(state=state, started=run.started, finished=run.finished))
                progress = app.Task.load(self.path).progress()
                self.assertEqual(progress['state'], state)
                self.assertTrue(progress['revision'])
                self.assertEqual(progress['elapsed'], 57)
                self.assertEqual(progress['pct'], 100 if state == 'done' else 0)
                self.assertEqual(progress['complete'], state == 'done')
                self.assertEqual(progress['steps'], [])

    def test_legacy_error_is_restored_only_for_last_run(self):
        metadata = self.path / 'task.json'
        metadata.write_text(json.dumps(dict(review=self.task.review)), 'utf-8')
        log = self.path / '运行记录.log'
        log.write_text('[error] 已保留原稿。复查失败\n[phases] {}\n[usage] input=5', 'utf-8')
        before = metadata.read_bytes()
        restored = app.Task.load(self.path)
        self.assertEqual(metadata.read_bytes(), before)
        self.assertTrue(restored.run.is_revision)
        self.assertEqual(restored.run.state, 'failed')
        self.assertEqual(restored.progress()['elapsed'], 0)
        self.task.save()
        self.assertFalse(app.Task.load(self.path).run.is_revision)
        metadata.write_bytes(before)
        log.write_text('[error] 已保留原稿。上次失败\n[app] 已完成报告', 'utf-8')
        self.assertFalse(app.Task.load(self.path).run.is_revision)

    def test_paused_session_takes_precedence(self):
        self.task.run.is_revision = True
        self.task.paused = dict(pct=25)
        self.task.save(revision_state='failed')
        restored = app.Task.load(self.path)
        self.assertEqual(restored.run.state, 'paused')
        self.assertFalse(restored.run.is_revision)
