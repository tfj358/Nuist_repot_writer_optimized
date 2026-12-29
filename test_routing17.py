"""Course resources, evidence-gated tools and editable report block boundaries."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from docx.oxml.ns import qn

import app
import course_resources
import experiment
import labtools
import layout12
import report_tools
import workflow


SKILL = Path(__file__).resolve().parent / 'skill/nuist-stem-lab-report'


class RoutingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = app.Task('demo', Path(tmp.name), {})
        self.t.init_dirs()
        labtools.initialize(self.t)

    def choose(self, course, title='', **opts):
        self.t.info = dict(course=course, title=title)
        return workflow.choose(app.COURSES, app.match_course, self.t, opts)

    def offer(self, course, title, **opts):
        self.t.info = dict(course=course, title=title)
        return set(report_tools.offers(self.t, opts, report_tools.sources(self.t, opts)))

    def test_registered_resources(self):
        self.assertEqual(len(app.COURSES), 11)
        for row in app.COURSES:
            key = row['key']
            for software in course_resources.BRANCHES.get(key, {'': {}}):
                with self.subTest(course=key, software=software):
                    c = self.choose(key, software)
                    self.assertEqual(c['key'], key)
                    self.assertTrue((SKILL / c['prompt']).is_file())
                    if not software or key == course_resources.EDA or software == 'ADS':
                        self.assertTrue((SKILL / c['template']).is_file())
                    if key == course_resources.AUTOMATION:
                        self.assertTrue((SKILL / c['supplement']).is_file())

    def test_eda_templates(self):
        for software in ('Altium', 'Multisim'):
            c = self.choose('EDA设计与仿真', software)
            self.assertTrue(c['template'].endswith(f'_{software}.docx'))
        for software in ('HFSS', 'Altium Designer'):
            c = self.choose('电子设计自动化实验', software)
            self.assertNotIn('template', c)
            self.assertIn(software, c['supplement'])
        for title in ('ADS 与 HFSS', '软件操作'):
            self.assertNotIn('template', self.choose('电子设计自动化实验', title))
        with self.assertRaisesRegex(ValueError, 'EDA'):
            self.choose('EDA 实验', 'PCB设计')
        self.assertIn('Altium', self.choose('EDA', 'Altium', course_key='EDA设计与仿真')['template'])
        self.assertEqual(self.choose('工程制图', course_key='none'), {})

    def test_unrelated_subjects(self):
        cases = [('软件工程', '订单状态机设计与测试'), ('计算机网络', '分组计数器性能测试'),
                 ('数据库原理', '创建触发器并验证数据完整性'), ('数字信号处理', 'FIR 滤波器设计'),
                 ('信息论基础', '设计信道编码与译码实验'), ('工程制图', '三视图设计'),
                 ('金融工程', '高频交易策略建模'), ('电子商务', '数电发票开具测试')]
        for course, title in cases:
            with self.subTest(course=course):
                self.assertFalse(self.offer(course, title, paste_text='按课件要求设计、验证并绘图'))
                checks = str(workflow.content_plan(course, title, []))
                self.assertNotRegex(checks, '时钟沿|进位|回绕|接线图|实验波形')
        self.assertEqual(self.choose('软件工程', '数字电路设计软件的状态机测试'), {})
        self.assertEqual(self.choose('', '高频交易策略建模'), {})

    def test_no_specialist_injection(self):
        t = self.t
        course = self.choose('软件工程', '订单状态机设计与测试')
        opts = dict(paste_text='建立购物订单状态转换图，验证正常和异常输入。')
        with patch('experiment.execute') as execute, patch('labtools.prepare') as prepare:
            prompt = workflow.prompt(t, opts, {'skill_root': SKILL}, 'codex', course,
                                     t.out_dir / 'report.docx', app._write_docx_template_outline)
            self.assertIn('plan', prompt)
            self.assertIn('blocks', prompt)
            self.assertNotRegex(prompt, 'tool_requests|回绕|器件时序|74161|功率因数|时钟沿|接线图|状态转移表')
            raw = json.dumps(dict(plan=['目的'], blocks=[dict(type='paragraph', text='测试')], notes=''))
            self.assertIsNone(workflow.resolve_tools(t, opts, raw, prompt))
            execute.assert_not_called()
            prepare.assert_not_called()

    def test_part_identification_and_modes(self):
        for value in ('7416.20 rad/s', '0.74163', '174161', '74161 Hz', '7416'):
            offers = self.offer('模电实验', '有源滤波器设计', paste_text=f'特征角频率约 {value}')
            self.assertEqual(offers, {'analog'})
        for chip in ('74LS161', '74161'):
            self.assertEqual(self.offer('通用', '验证计数器设计', paste_text=f'采用{chip}芯片'), {'digital'})
        self.assertFalse(self.offer('模电实验', '运放设计', lab_mode='ModelSim'))
        self.assertFalse(self.offer('数电实验', '时序电路设计', lab_mode='关闭'))
        self.assertFalse(self.offer('数电实验', '时序电路设计', extra='不要运行仿真'))

    def test_unauthorized_request(self):
        t = self.t
        (t.mat_dir / 'template.txt').write_text('用运放设计模拟电路', 'utf8')
        t.materials = [dict(path='材料/template.txt', format_only=True)]
        opts = dict(paste_text='设计数字电路，使用 74161 计数器。')
        with patch('experiment.execute') as execute:
            for key, src in [('analog', 'M1'), ('digital', 'M1'), ('digital', 'M2'), ('unknown', 'paste')]:
                raw = json.dumps(dict(tool_requests=[dict(id=key, sources=[src], goal='测试')]))
                self.assertIn('未执行', workflow.resolve_tools(t, opts, raw, ''))
            execute.assert_not_called()

    def test_request_scope_and_execution(self):
        t = self.t
        opts = dict(paste_text='验证数字电路：异或门', lab_mode='本地求解')
        request = dict(id='digital', sources=['paste'], goal='检查异或真值表')
        raw = json.dumps(dict(plan=['验证'], tool_requests=[request]))
        logic = dict(domain='digital', logic='comb', bits=2, width=1, period_ns=10,
                     vectors=[0, 1, 2, 3], expected=[0, 1, 1, 0], brief='XOR', source='粘贴材料')
        design = dict(initial=0, state_bits=0, next='0', output='(x^(x>>1))&1')
        with patch('experiment.ask', side_effect=[logic, design]) as ask:
            prompt = workflow.resolve_tools(t, opts, raw, '初稿任务')
            self.assertNotIn('domain=analog', ask.call_args_list[0].args[3])
            self.assertIn('禁止再次申请工具', prompt)
            self.assertTrue(t.lab[1]['validated'])
            self.assertTrue((t.lab[0] / 'attempt-1/trace.csv').is_file())
            self.assertIsNone(workflow.resolve_tools(t, opts, raw, ''))
            self.assertEqual(ask.call_count, 2)
        record = json.loads((t.work_dir / '工具选择.json').read_text('utf8'))
        self.assertEqual(record['核准申请'][0]['sources'], ['粘贴材料'])
        with self.assertRaisesRegex(ValueError, '已核准工具'):
            experiment.solve(t, {'_tool_requests': [request]}, t.work_dir, {'domain': 'analog'})

    def test_adjacent_formula_indices(self):
        doc = Document()
        table = doc.add_table(rows=1, cols=2)
        alerts = []
        layout12.rich(table.cell(0, 0).paragraphs[0], '$Q_CQ_BQ_A$（二进制）', alerts, cell=True)
        layout12.rich(table.cell(0, 1).paragraphs[0], '$x^2_iy_j^3$', alerts, cell=True)
        self.assertFalse(alerts)
        path = self.t.work_dir / 'formula.docx'
        doc.save(path)
        headers = Document(path).tables[0].rows[0].cells
        subs = headers[0]._tc.xpath('./w:p/m:oMath/m:sSub')
        self.assertEqual([layout12.math_text(n) for n in subs], ['Q_{C}', 'Q_{B}', 'Q_{A}'])
        paired = headers[1]._tc.xpath('./w:p/m:oMath/m:sSubSup')
        self.assertEqual([layout12.math_text(n) for n in paired], ['x_{i}^{2}', 'y_{j}^{3}'])
        for raw, expected in [('T_CPf_clk', 'T_{CP}f_{clk}'), ('T_CP^2', 'T_{CP}^{2}'),
                              ('a_{b_c}', 'a_{b_{c}}'), ('Q_1Q_0', 'Q_{1}Q_{0}')]:
            self.assertEqual(layout12.math_text(layout12.formula(raw)), expected)

    def test_escaped_math_symbols(self):
        doc = Document()
        alerts = []
        expressions = [r'\delta_X=\frac{X-X_{\mathrm{design}}}{X_{\mathrm{design}}}\times100\%',
                       r'|H(3\,\mathrm{kHz})|/[3|H(1\,\mathrm{kHz})|]\approx5.2\%']
        for expression in expressions:
            layout12.equation(doc.add_paragraph(), dict(text=expression), alerts)
        self.assertFalse(alerts)
        self.assertEqual(len(doc.element.body.xpath('.//m:oMath')), 2)
        self.assertEqual(len(doc.element.body.xpath('.//m:f')), 1)
        self.assertEqual(layout12.math_text(doc.paragraphs[0]._p), 'δ_{X}=(X-X_{design})/(X_{design})×100%')
        self.assertTrue(layout12.math_text(doc.paragraphs[1]._p).endswith('≈5.2%'))
        self.assertEqual(layout12.math_text(layout12.formula(r'\{A\_BC\&D\#\}\$')), '{A_BC&D#}$')
        with self.assertRaises(ValueError):
            layout12.formula(r'\unknown{X}')

    def test_block_indices(self):
        t = self.t
        doc = Document()
        doc.add_section()
        doc.save(t.cover_path)
        target = t.out_dir / 'test.docx'
        blocks = [dict(type='heading', text='目的'), dict(type='paragraph', text='分析'),
                  dict(type='table', rows=[['x', 'y'], [0, 1], [1, 3]], hidden=True, id='data'),
                  dict(type='chart', source='data', x=0, y=1, caption='图1 关系'),
                  dict(type='table', caption='表1 数据', rows=[['a'], ['1']]),
                  dict(type='equation', text='y=x+1')]
        workflow.render_report(t, json.dumps(dict(blocks=blocks, notes='')), target)
        draft = json.loads((t.work_dir / '报告正文.json').read_text('utf8'))['blocks']
        body = Document(target).element.body
        self.assertEqual([b['_rw_id'] for b in draft], [f'b{n}' for n in range(1, 7)])
        self.assertEqual([len(b['_rw_nodes']) for b in draft], [1, 1, 0, 2, 2, 1])
        self.assertEqual([n for b in draft for n in b['_rw_nodes']], list(range(2, len(body))))
        self.assertEqual(body[draft[4]['_rw_nodes'][1] - 1].tag, qn('w:tbl'))
