"""Resolve local Skill resources. A match supplies guidance, never a tool request."""

import re


EDA = 'EDA设计与仿真'
AUTOMATION = '电子设计自动化实验'
BRANCHES = {
    EDA: {
        'Altium Designer': {'template': 'eda设计与仿真/EDA设计与仿真实验报告模板_Altium.docx'},
        'Multisim': {'template': 'eda设计与仿真/EDA设计与仿真实验报告模板_Multisim.docx'},
    },
    AUTOMATION: {
        'ADS': {'template': '电子设计自动化/example/ADS/ADS实验报告.docx',
                'supplement': '电子设计自动化/ADS实验报告提示词.md'},
        'HFSS': {'supplement': '电子设计自动化/HFSS实验报告提示词.md'},
        'Altium Designer': {'supplement': '电子设计自动化/Altium Designer实验报告提示词.md'},
    },
}
SOFTWARE = {
    'Altium Designer': r'Altium|(?:PcbDoc|SchDoc|PrjPcb)\b|PCB\s*(?:布局|布线|设计)|原理图库|封装库',
    'HFSS': r'HFSS|\.aedt\b',
    'ADS': r'(?<![a-z])ADS(?![a-z0-9])|Advanced Design System',
    'Multisim': r'Multisim|\.ms1[0-9]\b',
}


def _task_text(t):
    """Read task statements, ignoring examples and format-only files."""
    from labtools import read

    for row in t.materials:
        if row.get('format_only') or row.get('role', 'task') != 'task':
            continue
        rel = row.get('text') or row.get('path')
        if rel and hasattr(t, 'path'):
            yield read(t, rel)[:4000]


def _match(match, text):
    # Very short course aliases also occur in unrelated terms such as 高频交易.
    course = match(text)
    if not course:
        return None
    if course['key'] == '高频电子线路' and not re.search(
            r'高频(?:电子|实验|电路)|^高频$|high-frequency electronic', text, re.I):
        return None
    if course['key'] == '数电实验' and '数电发票' in text:
        return None
    return course


def resolve(courses, match, t, opts):
    key = opts.get('course_key') or 'auto'
    if key == 'none':
        return {}
    name = str(t.info.get('course') or '').strip()
    title = str(t.info.get('title') or '').strip()
    if key == 'auto':
        # An explicit unfamiliar course must not inherit a template from its title.
        course = _match(match, name) if name else None
        vague = re.fullmatch(r'eda(?:\s*(?:实验|lab))?', name, re.I)
        if not name or vague or name in ('通用理工科', '实验报告', '实验'):
            statements = [title, opts.get('paste_text', ''), *_task_text(t)]
            found = {row['key']: row for row in courses for text in statements
                     if row['key'].lower() in text.lower()}
            if not found:
                for text in statements:
                    row = _match(match, text)
                    if row and row['key'] not in BRANCHES:
                        found[row['key']] = row
            if len(found) > 1:
                raise ValueError('材料涉及多门课程，请在课程资源中选择：' + '、'.join(found))
            course = next(iter(found.values()), None)
            if (vague or re.search(r'(?<![a-z])eda(?![a-z])', title, re.I)) and not course:
                raise ValueError('EDA 简称有歧义，请在课程资源中选择电子设计自动化实验或 EDA设计与仿真')
        elif course and course['key'] == AUTOMATION and '电子设计自动化' not in name:
            if re.search('altium', name, re.I):
                raise ValueError('Altium 对应两门课程，请在课程资源中选择电子设计自动化实验或 EDA设计与仿真')
    else:
        course = next((row for row in courses if row['key'] == key), None)
        if not course:
            raise ValueError('课程目录已更改，请重新选择课程')
    if not course:
        return {}
    c = dict(course)
    if c['key'] == '电路分析实验' and any(re.search(r'仿真|Multisim|功率因数', text, re.I)
                                    for text in [title, opts.get('extra', ''), opts.get('paste_text', ''), *_task_text(t)]):
        c['supplement'] = '电路分析实验/仿真实验卡.md'
    branches = BRANCHES.get(c['key'], c.pop('branches', {}))
    if not branches:
        return c

    # Resolve software within its own course. ADS is the only documented template
    # for AUTOMATION; HFSS and Altium have prompts and examples, not blank forms.
    for field in ('template', 'template_note', 'prompt_note', 'examples'):
        c.pop(field, None)
    hints = [str(m.get('path', '')) for m in t.materials if not m.get('format_only')]
    groups = [opts.get('extra', ''), title + ' ' + name,
              '\n'.join([opts.get('paste_text', ''), *_task_text(t)]), '\n'.join(hints)]
    for text in groups:
        matches = [software for software in branches
                   if re.search(SOFTWARE.get(software, re.escape(software)), text, re.I)]
        if matches:
            if len(matches) == 1:
                c.update(branches[matches[0]], software=matches[0])
            else:
                c['software'] = '、'.join(matches)
                c['supplements'] = [branches[m]['supplement'] for m in matches if 'supplement' in branches[m]]
            break
    return c
