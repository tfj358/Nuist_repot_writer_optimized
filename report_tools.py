"""A model may request only capabilities supported by the current evidence.

The registry contains host code, never user-provided commands or module names.
Tool selection and course/template selection are independent.
"""

import json
import re
from dataclasses import dataclass
from typing import Callable

import labtools


def _circuit(task, opts, requests):
    if len(requests) == 1 and requests[0]['id'] == 'digital':
        legacy = labtools.prepare(task, opts, sources=requests[0]['sources'])
        if legacy:
            return legacy
    import experiment

    return experiment.execute(task, dict(opts, _tool_requests=requests))


@dataclass(frozen=True)
class Extension:
    description: str
    modes: tuple
    evidence: str
    course: str
    execute: Callable


EXTENSIONS = {
    'digital': Extension(
        '按题目建立数字电路功能模型，生成可复算的图表和等效验证记录',
        ('ModelSim', '本地求解'),
        r'数字电路|数字逻辑|数电(?:实验|设计|课程)|逻辑门|(?:JK|D|T|RS)\s*触发器|时序电路|组合逻辑|FPGA|Verilog|VHDL|逻辑电路|'
        r'(?<![\d.])74(?:LS|HC|HCT)\d{2,4}(?!\d)',
        r'数电(?!发票)|数字电子|数字电路|digital electronics', _circuit,
    ),
    'analog': Extension(
        '模拟电路设计或按图复现，验证直流、频率响应或瞬态指标',
        ('ngspice', 'Multisim', '本地求解'),
        r'模拟电路|模拟电子|模拟集成电路|模电|运放|运算放大器|二极管|施密特|整流电路|电压比较器|'
        r'压控振荡器|有源滤波器|RLC|RC电路|交流电路|直流电路|放大电路|电阻.{0,18}(?:电容|分压|电压)',
        r'模电|模拟电子|模拟电路|模拟集成电路|电路分析|电路原理|高频电子|analog electronics', _circuit,
    ),
}
ACTION = re.compile('仿真|验证|搭建|复现|设计|扫压|起振|时序图|状态转[移换]图|波形|求解|计算|建模|检验|测试')
PART_NUMBER = re.compile(r'(?<![\d.])74\d{2,4}(?!\d|\.\d|\s*(?:rad|[kmg]?hz|[munpμ]?[avfs]|[km]?Ω)\b)', re.I)
PART_CONTEXT = re.compile(r'芯片|器件|引脚|门电路|触发器|计数器|译码器|分频|时钟|JK|流水灯|电路图|多路选择|序列检测|数据选择', re.I)
DISABLED = re.compile(r'不(?:需要|要|用|允许|必)?(?:做|运行|进行|补充)?仿真|(?:仅|只)(?:使用|用|根据|依据)(?:已有|现有|原始)?(?:材料|数据|原图)|禁止仿真|关闭仿真')


def sources(t, opts):
    # Keep identifiers independent of displayed and potentially ambiguous filenames.
    items = {}
    for index, row in enumerate(t.materials, 1):
        if row.get('format_only') or row.get('role') == 'template':
            continue
        rel = row.get('text') or row.get('path')
        if rel and (t.path / rel).resolve().is_relative_to(t.path.resolve()) and (t.path / rel).is_file():
            items[f'M{index}'] = (row['path'], labtools.read(t, rel), bool(row.get('scan_pages')) or
                                 str(row['path']).lower().endswith(('.jpg', '.png', '.jpeg', '.webp')))
    for key, name, value in [('paste', '粘贴材料', opts.get('paste_text')), ('user', '附加要求', opts.get('extra'))]:
        if value and value.strip():
            items[key] = (name, value, False)
    return items


def offers(t, opts, items):
    """Advertise possible tools; require task evidence again before execution."""
    mode = opts.get('lab_mode', '自动')
    if mode == '关闭' or DISABLED.search(re.sub(r'\s+', '', opts.get('extra', ''))):
        return {}
    course = t.info.get('course') or ''
    title = t.info.get('title') or ''
    evidence = '\n'.join(row[1] for row in items.values())
    images = any(row[2] for row in items.values())
    if mode == '自动' and not (ACTION.search(title + '\n' + evidence) or images):
        return {}
    supported = {}
    for name, tool in EXTENSIONS.items():
        if mode not in ('自动', '智能仿真', '仅设计图', *tool.modes):
            continue
        # A shared word such as “状态机” or “滤波器” cannot select electronics.
        physical = matches(name, evidence + '\n' + title)
        subject = re.search(tool.course, course, re.I)
        if physical or (subject and (evidence.strip() or images or title)):
            supported[name] = tool.description
    return supported


def matches(name, text):
    if re.search(EXTENSIONS[name].evidence, text, re.I):
        return True
    if name == 'digital':
        # Plain numeric part numbers can also be a measurement or a row index.
        return any(PART_CONTEXT.search(text[max(0, m.start() - 60):m.end() + 60])
                   for m in PART_NUMBER.finditer(text))
    return False


def instructions(t, opts, items):
    tools = offers(t, opts, items)
    mode = opts.get('lab_mode', '自动')
    if not tools or not items:
        if mode not in ('自动', '关闭'):
            return '\n材料不足以使用指定工具。直接完成有依据的内容，在 notes 说明未验证范围。'
        return ''
    labels = {key: row[0] for key, row in items.items()}
    return (
        '\n宿主可用能力 ' + json.dumps(tools, ensure_ascii=False)
        + '，当前选择 ' + mode + '。材料编号 ' + json.dumps(labels, ensure_ascii=False)
        + '\n先读任务和图片，判断是否需要新增实验记录。已有完整数据、仅整理、理论计算或常规绘图时直接输出完整报告。'
          '需按题目设计、验证或复现且有足够依据时，先申请宿主工具，等待真实记录再写正文。'
          '已有原理图、题目要求验证电路但缺少运行记录时，应申请等效验证，区分等效与实际操作。'
          '申请时本轮仅返回 {"plan":[{"章节":"…","证据":["…"]}],'
          '"tool_requests":[{"id":"上方能力键","sources":["材料编号"],"goal":"要校验的条件、输出及具体页码"}]}。'
          '同类目标合并，保留全部必做任务，sources 选取实际任务依据。正文与申请二选一。'
    )


def resolve(t, opts, obj, prompt):
    """Resolve one round of requests only. The next response must be the report."""
    requests = obj.get('tool_requests')
    if not requests or getattr(t, 'lab', None):
        return None
    items = sources(t, opts)
    available = offers(t, opts, items)
    valid = []
    if isinstance(requests, list) and 1 <= len(requests) <= 8:
        for entry in requests:
            if not isinstance(entry, dict):
                continue
            key, refs, goal = (entry.get(k) for k in ('id', 'sources', 'goal'))
            if not (isinstance(key, str) and key in available and isinstance(goal, str) and goal.strip()
                    and isinstance(refs, list) and refs and all(isinstance(x, str) and x in items for x in refs)):
                continue
            subset = {k: items[k] for k in refs if items[k][1].strip() or items[k][2]}
            if subset and key in offers(t, opts, subset):
                valid.append(dict(id=key, sources=[subset[k][0] for k in subset], goal=goal[:800]))
    if valid:
        ids = sorted({row['id'] for row in valid})
        runner = EXTENSIONS[ids[0]].execute
        if any(EXTENSIONS[key].execute != runner for key in ids):
            raise ValueError('本次申请跨越不同执行器，请分别选择实验目标')
        t.run.add('app', '按计划执行 · ' + '、'.join(ids))
        evidence = runner(t, opts, valid)
    else:
        evidence = '工具申请缺少匹配的任务依据或超出可用能力，未执行。请按已有材料完成能核对的部分。'
        t.run.add('app', evidence)
        t.preflight['实验工具'] = evidence
    record = {'计划': obj.get('plan', []), '可用能力': list(available), '核准申请': valid,
              '结果': t.preflight.get('实验工具')}
    (t.work_dir / '工具选择.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), 'utf8')
    followup = (prompt + '\n宿主已完成本次工具处理。以下是先前的计划与证据，仅供核对。\n'
                + json.dumps(record, ensure_ascii=False) + '\n' + evidence
                + '\n本轮直接输出带 plan、blocks、notes 的完整报告 JSON，禁止再次申请工具。')
    if opts.get('driver') == 'codex':
        followup = labtools.attach(t, followup)
    return followup


def chart_help(t, opts, items):
    """Local calculations need no extra model call or specialist engine."""
    if opts.get('lab_mode') == '关闭':
        return ''
    text = (t.info.get('title') or '') + '\n' + '\n'.join(row[1] for row in items.values())
    guidance = []
    if matches('digital', text):
        guidance.append('组合逻辑图可用 chart 的 mode=network、inputs 信号名列表、gates 拓扑序 [输出名,AND/OR/XOR/NOT/NAND/NOR/XNOR,输入名,...]，view=gates 画接线图，view=timing 据 vectors 或穷举输入画时序。')
    if re.search('频谱|快速傅里叶|FFT|卷积|频率响应|传递函数', text, re.I):
        guidance.append('chart 本地计算可选 mode=fft 用 samples 和 sample_rate(Hz)，convolution 用序列 a、b，response 用连续系统分子 num、分母 den 降幂系数和 hz:[正下限,上限]。须写明输入来源。')
    return '\n'.join(guidance)
