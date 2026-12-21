import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import drivers
import workflow
from docx import Document


class DriverTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.task = app.Task('sample', self.root, {})
        self.task.init_dirs()
        self.vendor = str(app.ROOT / 'vendor')
        sys.path.insert(0, self.vendor)
        self.addCleanup(sys.path.remove, self.vendor)

    def test_legacy_and_invalid(self):
        self.assertEqual(app.driver_for({}), 'dsh')
        with self.assertRaises(ValueError):
            app.driver_for({'driver': 'unknown'})
        with patch.object(drivers, 'catalog', return_value=([dict(id='a', efforts=['low'])], '')):
            for opts in [dict(model='b'), dict(model='a', effort='high')]:
                with self.assertRaises(ValueError):
                    drivers.selection('codex', opts, self.root)

    def test_dsh_resume_merges_auth_and_model(self):
        base = ['dsh', 'headless', '--patch', str(app.DSH_ACCOUNT_PATCH), '--session-id', 'demo', '--json', '-']
        cmd = drivers.command('dsh', base, 'local/auto/a', 'high', self.root)
        self.assertEqual(cmd.count('--patch'), 1)
        self.assertEqual(cmd[-4:], base[-4:])
        data = json.loads(Path(cmd[3]).read_text('utf8'))
        self.assertIn('credentials', [p['id'] for p in data])
        self.assertEqual([p['config'] for p in data if p['id'] == 'agent-default-model'],
                         [dict(provider='local', model='auto/a', reasoningEffort='high')])

    def test_codex_and_workbuddy(self):
        cmd = drivers.command('codex', ['codex', 'exec', '-'], 'auto/a', 'high', self.root)
        self.assertEqual(cmd[-5:], ['--model', 'auto/a', '-c', 'model_reasoning_effort="high"', '-'])
        wb = drivers.command('workbuddy', ['wb'], 'custom-local:a', 'low', self.root)
        self.assertEqual(wb[-4:], ['--model', 'custom-local:a', '--effort', 'low'])
        self.assertNotIn('DEEPSEEK_API_KEY', {k: v for k, v in app.runner_environment(
            'codex', 'workspace-write', 'test-only').items() if v == 'test-only'})

    def test_workbuddy_requires_success(self):
        run = self.task.run
        self.assertFalse(drivers.wb_completed(run, 0xC0000409))
        drivers.wb_event(run, json.dumps(dict(type='result', subtype='success', result='{}')), '')
        self.assertTrue(drivers.wb_completed(run, 0xC0000409))
        self.assertFalse(drivers.wb_completed(run, 1))
        drivers.wb_event(run, json.dumps(dict(type='system', subtype='init', model='b')), 'a')
        self.assertFalse(drivers.wb_completed(run, 0))

    def test_structured_output(self):
        Document().save(self.task.cover_path)
        output = self.task.out_dir / 'sample.docx'
        data = dict(blocks=[dict(type='paragraph', text='R = 1 kΩ')], notes='sample')
        workflow.wb_document(self.task, json.dumps(data), output)
        self.assertEqual(Document(output).paragraphs[-1].text, 'R = 1 kΩ')

    def test_history(self):
        self.task.opts = dict(driver='codex', model='a', effort='high')
        self.task.save()
        self.assertEqual(app.Task.load(self.root).public()['opts'], self.task.opts)
