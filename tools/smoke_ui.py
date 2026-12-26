"""Offline UI integration test with temporary tasks and a simulated Codex process."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import threading
from docx import Document
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app


def main(base):
    app.TASKS = base / 'tasks'
    app.TASKS.mkdir()
    app.CONFIG_PATH = base / 'config.json'
    app.CONFIG_PATH.write_text(json.dumps(dict(work_root=str(app.TASKS), default_driver='codex',
        note_skill_root=str(app.ROOT / 'skill/exam-cram-notes'),
        skill_root=str(app.ROOT / 'skill/nuist-stem-lab-report'), skill_update_check=False)), 'utf8')
    app.COVER_HISTORY_PATH = base / 'history.json'
    app.LOG_PATH = base / 'log.txt'
    app.load_config()
    app.replay_engine.SCRIPT_DIR = base / 'scripts'
    app.find_codex = lambda: sys.executable
    app.available_drivers = lambda: [dict(id='codex', name='Codex', available=True, note='Test')]
    app.drivers.catalog = lambda *a: ([], '')
    app.dsh_auth_state = lambda: ('unknown', 'Offline test')
    app.replay_engine.env_report = lambda: {}
    stub = base / 'stub.py'
    stub.write_text("""import json, sys
prompt=sys.stdin.buffer.read().decode('utf8')
if 'HOST_NOTES:' in prompt:
    text='''HOST_NOTES:
@@ README.md
笔记
@@ 00-考试分析.md
考试分析
@@ 01-第一章.md
第一章
@@ 99-附录.md
附录
@@ 制作说明.md
说明'''
else:
    text=json.dumps({'blocks':[{'type':'paragraph','text':'测试正文'}],'notes':'说明'})
print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':text}}))
""", encoding='utf8')
    app.drivers.command = lambda *a: [sys.executable, '-X', 'utf8', str(stub)]
    doc = Document()
    doc.add_paragraph('实验课程：________')
    doc.add_paragraph('第一章 绪论')
    doc.add_paragraph('第二章 实验')
    doc.save(base/'course.docx')
    Image.new('RGB', (64, 48), 'blue').save(base/'photo.png')
    for name in ('A', 'B'):
        task = app.new_task(app.clean_info({'course':'Course-'+name}))
        app.build_cover(task)
        task.materials = [app.ingest_file(task, base/'course.docx', [])]
        task.opts = dict(driver='codex', extra='Only A' if name=='A' else '',
                         export_pdf=False, review_pdf=False, content_review=False)
        if name=='A':
            doc.save(task.out_dir/'A.docx')
            (task.path/'运行记录.log').write_text('Only A', 'utf8')
        task.save()
    server = app.LocalServer(('127.0.0.1', 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        subprocess.run(['node', str(Path(__file__).with_suffix('.cjs')), str(server.server_port),
                        str(base)], check=True)
        notes = [t for t in app.TASK_INDEX.values() if t.is_note]
        assert len(notes)==1 and {x['role'] for x in notes[0].materials}=={'courseware','paper'}
        assert (notes[0].out_dir/'复习笔记/01-第一章.md').is_file()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        main(Path(directory))
