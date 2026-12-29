"""Template boundaries and Word typography."""

import re
import unicodedata
from docx.oxml import OxmlElement as E
from docx.oxml.ns import qn
from docx.shared import Cm


def boundary(doc):
    paras = doc.paragraphs
    for i, p in enumerate(paras):
        title = re.sub(r"^[\s（一二三四五六七八九十）\d、.．]+", "", p.text)
        if not re.fullmatch(
            r"(?:实验|实训)?(?:目的(?:与要求)?|目标|原理|仪器|内容|背景|任务|概述)\s*[:：]?",
            title,
        ):
            continue
        before = "".join(x.text for x in paras[:i]).replace(" ", "")
        if not i or not (
            re.search(r"姓名|学号|班级|指导教师|报告|学院", before) or doc.tables
        ):
            return ("正文模板", i)
        for j in range(i - 1, -1, -1):
            if paras[j]._p.xpath("./w:pPr/w:sectPr"):
                return ("分节模板", j + 1)
        return ("混合模板", i)
    return ("封面或待核对模板", len(paras))


def trim(doc):
    kind, n = boundary(doc)
    if kind not in ("混合模板", "分节模板"):
        return False
    first = doc.paragraphs[n]._p
    body = doc.element.body
    for item in list(body)[body.index(first) :]:
        if item.tag != qn("w:sectPr"):
            body.remove(item)
    if kind == "混合模板":
        for br in doc.paragraphs[-1]._p.xpath('.//w:br[@w:type="page"]'):
            br.getparent().remove(br)
    else:
        footer = doc.sections[-1].footer
        if not footer.is_linked_to_previous:
            for field in footer._element.xpath(".//w:instrText"):
                field.text = re.sub(r"\bNUMPAGES\b", "SECTIONPAGES", field.text or "")
    return kind == "分节模板"


def fill(p, value):
    text = p.text
    if not p.runs or p._p.xpath(".//w:drawing|.//w:fldChar"):
        return False
    match = re.search(r"[:：]", text)
    start = match.end() if match else 0
    if not match:
        marker = re.search(r"[_＿]{2}|[xX×]{2}|\s{3}|\t", text)
        if not marker:
            return False
        if not re.search("年.*月.*日", text):
            start = marker.start()
    if re.search(r"[:：]", text[start:]):
        return False
    pos = 0
    chosen = None
    for r in p.runs:
        end = pos + len(r.text)
        if end > start:
            if chosen is None:
                chosen = r
                r.text = r.text[: max(0, start - pos)] + ("  " if start else "") + value
            else:
                r.text = ""
        pos = end
    return chosen is not None


def protect(s):
    s = re.sub(r"(?<![0-9])([＋−+\-])(?=\d)", lambda m: m[0] + "\u2060", s)
    return re.sub(
        r"(?<=\d) +(?=(?:[pnuμµmkMG]?(?:Hz|V|A|Ω|F|W|s|H|m)|℃|°C|dB|%)\b)", "\xa0", s
    )


def columns(table, rows, width, *, proportions=None):
    def measure(v):
        return sum(
            1 if unicodedata.east_asian_width(c) in "WF" else 0.56 for c in str(v)
        )

    table.autofit = False
    if proportions and len(proportions) == len(table.columns):
        weights = proportions
        floor = 0
    else:
        weights = [
            max(3, min(22, max(measure(r[i]) for r in rows if len(r) > i))) ** 0.8
            for i in range(len(table.columns))
        ]
        # Leave room for long expressions beside short labels.
        compact = len(weights) >= 5 and min(weights) < 3 and max(weights) > 7
        floor = min(2.25, width / len(weights) * (0.62 if compact else 0.86))
    for c, w in zip(table.columns, weights):
        c.width = Cm(floor + (width - floor * len(weights)) * w / sum(weights))
        for cell in c.cells:
            cell.width = c.width


def node(tag, *kids):
    x = E("m:" + tag)
    for k in kids:
        x.append(k)
    return x


def delimiter(begin, end, entries):
    props = node('dPr')
    for tag, value in [('begChr', begin), ('endChr', end)]:
        item = node(tag)
        item.set(qn('m:val'), value)
        props.append(item)
    return node('d', props, node('e', *entries))


def formula(s):
    s = s.strip()
    if s.startswith('$') and s.endswith('$') and not s.endswith(r'\$'):
        s = s.strip('$')
    if (s.startswith(r'\[') and s.endswith(r'\]')) or (s.startswith(r'\(') and s.endswith(r'\)')):
        s = s[2:-2].strip()
    s = s.replace("\\ ","\u2009").replace("\\!","")
    s = re.sub(r"\\(?:qquad|quad)\b","    ",s).replace(r"\,","\u2009").replace(r"\;"," ")
    s = re.sub(r"\\(?:dfrac|tfrac)\b",r"\\frac",s)
    # A letter immediately before the next subscript starts its own variable
    # (x_iy_j). Protect that boundary before grouping T_CP, f_clk and T_循环.
    s = re.sub(r"(?<!\\)_([A-Za-z][A-Za-z0-9]*)(?=[A-Za-z]_)", r"_{\1}", s)
    s = re.sub(r"(?<!\\)_([A-Za-z][A-Za-z0-9]+|循环|输入|输出|周期|平均|最大|最小)", r"_{\1}", s)
    s = re.sub(r"([A-Za-z])[\u0305\u0304]",r"\\overline{\1}",s)
    s = re.sub(
        "[₀₁₂₃₄₅₆₇₈₉ᵢₒ₊₋ₜᵣ]+",
        lambda m: "_{" + unicodedata.normalize("NFKC", m[0]) + "}",
        s,
    )
    s = re.sub(
        "[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+", lambda m: "^{" + unicodedata.normalize("NFKC", m[0]) + "}", s
    )
    # Keep escaped punctuation as one token so literal braces and underscores
    # never enter the grouping and script parser.
    tokens = iter(re.findall(r"\\(?:[a-zA-Z]+|.)|.", s, re.S))
    symbols = dict(
        zip(
            "alpha beta gamma delta epsilon theta lambda mu pi sigma phi omega Delta Omega sum int times cdot pm".split(),
            "αβγδεθλμπσφωΔΩ∑∫×·±",
        )
    )

    symbols.update(dict(neg='¬',lnot='¬',oplus='⊕',odot='⊙',land='∧',lor='∨',to='→',rightarrow='→',Rightarrow='⇒',approx='≈',le='≤',ge='≥',leq='≤',geq='≥',neq='≠',infty='∞',circ='∘',div='÷'))
    symbols.update(tau="τ",varphi="φ",gg="≫",ll="≪",rho="ρ",eta="η",xi="ξ",nu="ν",psi="ψ",varepsilon="ε",angle="∠",parallel="∥",mp="∓")
    symbols.update(lfloor="⌊",rfloor="⌋",lceil="⌈",rceil="⌉")
    symbols.update({c: c for c in '%#&{}_$'})
    symbols.update({'|': '‖', ':': '\u2005'})
    symbols.update(lvert='|', rvert='|', vert='|', lVert='‖', rVert='‖', Vert='‖',
                   langle='⟨', rangle='⟩', lbrace='{', rbrace='}', lbrack='[', rbrack=']',
                   leftarrow='←', leftrightarrow='↔', prime='′', partial='∂', nabla='∇',
                   propto='∝', equiv='≡', sim='∼', simeq='≃', ne='≠', cdots='⋯', ldots='…',
                   kappa='κ', chi='χ', zeta='ζ', Gamma='Γ', Phi='Φ', Psi='Ψ', Theta='Θ',
                   Lambda='Λ', Sigma='Σ', Pi='Π', prod='∏', degree='°')

    def argument():
        tok = next(tokens, None)
        while tok == ' ':
            tok = next(tokens, None)
        if tok in (None, '}', '_', '^', r'\right'):
            raise ValueError('公式缺少参数或括号不匹配')
        return tok

    def fence():
        tok = argument()
        if tok.startswith('\\'):
            tok = symbols.get(tok[1:], tok)
        if len(tok) != 1 or tok not in '()[]{}|‖⌊⌋⌈⌉⟨⟩.':
            raise ValueError('未知定界符 ' + tok)
        return '' if tok == '.' else tok

    def atom(t):
        if t == r'\left':
            begin = fence()
            inside = seq(r'\right')
            return [delimiter(begin, fence(), inside)]
        if t in (r"\bmod", r"\mod"):
            txt = node("t")
            txt.text = " mod "
            return [node("r", node("rPr", node("nor")), txt)]
        if t in (r"\dot",r"\ddot",r"\hat",r"\vec"):
            accent=node("chr")
            accent.set(qn("m:val"), {r"\dot":"\u0307",r"\ddot":"\u0308",r"\hat":"\u0302",r"\vec":"\u20d7"}[t])
            return [node("acc",node("accPr",accent),node("e",*atom(argument())))]
        if t.startswith("\\") and t[1:] in ("lg","ln","log","sin","cos","tan","arctan","arccos","arcsin","max","min","exp","lim"):
            txt=node("t")
            txt.text=t[1:]
            return [node("r",node("rPr",node("nor")),txt)]
        if t == "{":
            return seq('}')
        if t in (r"\mathrm",r"\text",r"\operatorname"):
            group=atom(argument())
            for run in group:
                if run.tag == qn("m:r") and run.find(qn('m:rPr')) is None:
                    run.insert(0,node("rPr",node("nor")))
            return group
        if t in (r"\bar", r"\overline"):
            pos = node("pos")
            pos.set(qn("m:val"), "top")
            return [node("bar", node("barPr", pos), node("e", *atom(argument())))]
        if t == r"\frac":
            return [
                node(
                    "f",
                    node("num", *atom(argument())),
                    node("den", *atom(argument())),
                )
            ]
        if t == r"\sqrt":
            hide = node("degHide")
            tok = argument()
            degree = []
            if tok == '[':
                degree = seq(']')
                tok = argument()
            hide.set(qn("m:val"), "0" if degree else "1")
            return [node("rad", node("radPr", hide), node("deg", *degree), node("e", *atom(tok)))]
        if t.startswith("\\"):
            if t[1:] not in symbols:
                raise ValueError(t)
            t = symbols[t[1:]]
        txt = node("t")
        txt.text = t
        txt.set(qn("xml:space"), "preserve")
        return [node("r", txt)]

    def seq(end=None):
        result = []
        for t in tokens:
            if end == r'\right' and not result and t == ' ':
                continue
            if t == end:
                return result
            if t in ('}', r'\right') or (t in ('_', '^') and not result):
                raise ValueError('公式括号或上下标不匹配')
            if t in ('_', '^'):
                base = result.pop()
                sub = t == "_"
                arg = atom(argument())
                if not sub and base.tag == qn("m:sSub"):
                    result.append(node("sSubSup", *list(base), node("sup", *arg)))
                elif sub and base.tag == qn("m:sSup"):
                    result.append(node("sSubSup", base[0], node("sub", *arg), base[1]))
                else:
                    result.append(
                        node(
                            "sSub" if sub else "sSup",
                            node("e", base),
                            node("sub" if sub else "sup", *arg),
                        )
                    )
            else:
                result.extend(atom(t))
        if end:
            raise ValueError("括号不匹配")
        return result

    return node("oMath", *seq())


UNRENDERED = '〔公式待核对〕'


def equation(p, b, alerts):
    try:
        if b.get("matrix"):
            matrix = node(
                "m",
                *(
                    node("mr", *(node("e", *list(formula(str(c)))) for c in row))
                    for row in b["matrix"]
                ),
            )
            begin, end = ('{', '') if b.get('cases') else ('(', ')')
            p._p.append(node('oMath', delimiter(begin, end, [matrix])))
        else:
            formulas = [formula(line) for line in b["text"].splitlines()]
            for i, eq in enumerate(formulas):
                if i:
                    p.add_run().add_break()
                p._p.append(eq)
        if b.get("number"):
            p.add_run("   (" + str(b["number"]) + ")")
    except (ValueError, StopIteration, RuntimeError) as exc:
        raw = str(b.get("matrix") or b.get("text"))
        alerts.append(f'公式待核对（{exc}），原式 {raw}')
        p.add_run(UNRENDERED)


def math_text(el):
    name = el.tag.split("}")[-1]
    if name == "t":
        return el.text or ""
    if name.endswith("Pr"):
        return ""
    children = [math_text(c) for c in el if not c.tag.endswith("Pr")]
    if name == "f" and len(children) == 2:
        return "(" + children[0] + ")/(" + children[1] + ")"
    if name == 'd':
        props = el.find(qn('m:dPr'))
        bounds = {i.tag: i.get(qn('m:val'), '') for i in props} if props is not None else {}
        return bounds.get(qn('m:begChr'), '(') + '|'.join(children) + bounds.get(qn('m:endChr'), ')')
    if name == "acc":
        return "".join(children)+el[0][0].get(qn("m:val"),"")
    if name == "bar":
        return "¬("+"".join(children)+")"
    if name == "rad":
        index = '[' + children[0] + ']' if len(children) > 1 and children[0] else ''
        return "√" + index + "(" + children[-1] + ")"
    if name in ("sub", "sup"):
        return ("_" if name == "sub" else "^") + "{" + "".join(children) + "}"
    return (";" if name == "m" else "," if name == "mr" else "").join(children)


def footer(section):
    footer = section.footer
    if not footer.is_linked_to_previous:
        return
    footer.is_linked_to_previous = False
    page = E("w:pgNumType")
    page.set(qn("w:start"), "1")
    if section._sectPr.find(qn("w:pgNumType")) is None:
        section._sectPr.append(page)
    p = footer.paragraphs[0]
    p.alignment = 1
    for name in ("PAGE", "SECTIONPAGES"):
        if name != "PAGE":
            p.add_run(" / ")
        field = E("w:fldSimple")
        field.set(qn("w:instr"), name)
        p._p.append(field)


class Space:
    """Use remaining height to avoid pushing a nearly fitting figure onto another page."""

    def __init__(self, section, width):
        self.width = width
        self.height = (
            (section.page_height or Cm(29.7))
            - (section.top_margin or Cm(2.5))
            - (section.bottom_margin or Cm(2.5))
        ) / Cm(1)
        self.left = self.height

    def consume(self, h):
        if self.left < h:
            self.left = self.height
        self.left -= h

    def block(self, b):
        typ = b["type"]
        if typ == "table" and not b.get("hidden"):
            self.consume(0.75 * len(b["rows"]) + 0.7)
        if typ == "equation":
            self.consume(1.05)
        if typ == "heading":
            self.consume(1.15)
        if typ == "paragraph":
            self.consume(0.62 * (1 + len(b["text"]) // max(1, int(self.width * 2.6))))

    def image(self, width, aspect):
        h = width * aspect
        if h * 0.85 <= self.left - 1.1 < h:
            width = (self.left - 1.1) / aspect
        self.consume(width * aspect + 1.1)
        return width


MATH_COMMAND = re.compile(r'\\(?:[dt]?frac|sqrt|mathrm|operatorname|quad|qquad|left|right|lg|times|approx)\b')


def bare_formula(text):
    """Recognize an unmarked math line without reinterpreting prose or a file name."""
    if not isinstance(text, str) or '$' in text or re.search(r'[。；！？]|[A-Za-z]:\\', text):
        return False
    return bool(MATH_COMMAND.search(text)
                and re.search(r'[=<>≈]|\\(?:frac|[dt]frac|approx|leq|geq)\b', text)
                and not re.search(r'[\u3400-\u9fff]|[A-Za-z]{3,} +[A-Za-z]{3,}', text))


def display_spacing(p):
    # Only the host's default body style needs its 1.22 line multiplier reset.
    # Word already reserves the full height of built-up fractions and radicals.
    fmt = p.paragraph_format
    if (p.style.name == 'RW Normal' and fmt.line_spacing is None
            and p.style.paragraph_format.line_spacing == round(1.22 * 240) / 240):
        fmt.line_spacing = 1.0
    if fmt.keep_together is None:
        fmt.keep_together = True


def equation_lead(text):
    return re.fullmatch(r'[（(]\d{1,2}[）)]\s*[^。；！？]{2,24}[。：:]?', text.strip()) is not None


def rich(p, text, alerts, cell=False):
    """Preserve technical identifiers like rst_n and PIN_68 in ordinary text."""
    text = str(text)
    if bare_formula(text) and not any(mark in text for mark in (r'\(', r'\[')):
        equation(p, {'text': text}, alerts)
        return
    parts = re.split(r'(\$\$[^$\n]+\$\$|\$[^$\n]+\$|\\\(.*?\\\)|\\\[.*?\\\])', text)
    for i, part in enumerate(parts):
        if not part:
            continue
        if i % 2:
            equation(p, {"text":part}, alerts)
            continue
        if cell and re.fullmatch(r"[\w₀-₉¬⊕⊙·̅() +*/=−-]+",part) and re.search(r"(^[TfQUDRVI]_|\u0305)",part):
            equation(p, {"text":part}, alerts)
            continue
        if MATH_COMMAND.search(part) and not re.search(r'[A-Za-z]:\\', part):
            # Recover unmarked math between prose boundaries without dropping the prose.
            for fragment in re.split(r'([\u3400-\u9fff，。；：！？、]+)', part):
                if MATH_COMMAND.search(fragment):
                    equation(p, {'text': fragment}, alerts)
                elif fragment:
                    p.add_run(protect(fragment))
            continue
        for chunk in re.split(r"(?<![A-Za-z0-9_])([TfQUDRVI]_(?:\{[^{}\n]+\}|[a-zA-Z0-9]+|循环)|[A-Za-z]\u0305[₀-₉ₙ]*)",part):
            if not chunk:
                continue
            if re.fullmatch(r"[TfQUDRVI]_(?:\{[^{}\n]+\}|[a-zA-Z0-9]+|循环)|[A-Za-z]\u0305[₀-₉ₙ]*",chunk):
                equation(p, {"text":chunk},alerts)
            else:
                p.add_run(protect(chunk))
