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


def columns(table, rows, width):
    def measure(v):
        return sum(
            1 if unicodedata.east_asian_width(c) in "WF" else 0.56 for c in str(v)
        )

    weights = [
        max(3, min(22, max(measure(r[i]) for r in rows if len(r) > i))) ** 0.8
        for i in range(len(table.columns))
    ]
    table.autofit = False
    # Reserve room for a long expression next to short digital control labels.
    compact = len(weights) >= 5 and min(weights) < 3 and max(weights) > 7
    floor = min(2.25, width / len(weights) * (0.62 if compact else 0.86))
    if "现态→次态" in rows[0] and len(weights)==8:
        # Reserve enough room for state transitions by narrowing the single-bit columns.
        widths = {"组内拍次":2.20, "现态→次态":2.65, "X":1.25, "Z":1.25}
        weights = [widths.get(str(name),2.0) for name in rows[0]]
        floor = 0
    for c, w in zip(table.columns, weights):
        c.width = Cm(floor + (width - floor * len(weights)) * w / sum(weights))
        for cell in c.cells:
            cell.width = c.width


def node(tag, *kids):
    x = E("m:" + tag)
    for k in kids:
        x.append(k)
    return x


def formula(s):
    s = s.strip().strip("$").replace("\\ ","\u2009").replace("\\!","")
    s = re.sub(r"\\(?:qquad|quad)\b","    ",s).replace(r"\,","\u2009").replace(r"\;"," ")
    s = s.replace(r"\left(", "(").replace(r"\right)",")")
    s = re.sub(r"\\(?:left|right)\s*(?=\\[lr](?:floor|ceil)\b)", "", s)
    s = re.sub(r"\\(?:dfrac|tfrac)\b",r"\\frac",s)
    # Our plain-text protocol permits T_CP, f_clk and T_循环 as single indices.
    s = re.sub(r"_([A-Za-z][A-Za-z0-9]+|循环|输入|输出|周期|平均|最大|最小)", r"_{\1}", s)
    s = re.sub(r"([A-Za-z])[\u0305\u0304]",r"\\overline{\1}",s)
    s = re.sub(
        "[₀₁₂₃₄₅₆₇₈₉ᵢₒ₊₋ₜᵣ]+",
        lambda m: "_{" + unicodedata.normalize("NFKC", m[0]) + "}",
        s,
    )
    s = re.sub(
        "[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+", lambda m: "^{" + unicodedata.normalize("NFKC", m[0]) + "}", s
    )
    tokens = iter(re.findall(r"\\[a-zA-Z]+|.", s, re.S))
    symbols = dict(
        zip(
            "alpha beta gamma delta epsilon theta lambda mu pi sigma phi omega Delta Omega sum int times cdot pm".split(),
            "αβγδεθλμπσφωΔΩ∑∫×·±",
        )
    )

    symbols.update(dict(neg='¬',lnot='¬',oplus='⊕',odot='⊙',land='∧',lor='∨',to='→',rightarrow='→',Rightarrow='⇒',approx='≈',le='≤',ge='≥',leq='≤',geq='≥',neq='≠',infty='∞',circ='∘',div='÷'))
    symbols.update(tau="τ",varphi="φ",gg="≫",ll="≪",rho="ρ",eta="η",xi="ξ",nu="ν",psi="ψ",varepsilon="ε",angle="∠",parallel="∥",mp="∓")
    symbols.update(lfloor="⌊",rfloor="⌋",lceil="⌈",rceil="⌉")
    def atom(t):
        if t in (r"\bmod", r"\mod"):
            txt = node("t")
            txt.text = " mod "
            return [node("r", node("rPr", node("nor")), txt)]
        if t in (r"\dot",r"\ddot",r"\hat",r"\vec"):
            accent=node("chr")
            accent.set(qn("m:val"), {r"\dot":"\u0307",r"\ddot":"\u0308",r"\hat":"\u0302",r"\vec":"\u20d7"}[t])
            return [node("acc",node("accPr",accent),node("e",*atom(next(tokens))))]
        if t.startswith("\\") and t[1:] in ("lg","ln","log","sin","cos","tan","arctan","arccos","arcsin","max","min","exp","lim"):
            txt=node("t")
            txt.text=t[1:]
            return [node("r",node("rPr",node("nor")),txt)]
        if t == "{":
            return seq(True)
        if t in (r"\mathrm",r"\text",r"\operatorname"):
            group=atom(next(tokens))
            for run in group:
                if run.tag==qn("m:r"):
                    run.insert(0,node("rPr",node("nor")))
            return group
        if t in (r"\bar", r"\overline"):
            pos = node("pos")
            pos.set(qn("m:val"), "top")
            return [node("bar", node("barPr", pos), node("e", *atom(next(tokens))))]
        if t == r"\frac":
            return [
                node(
                    "f",
                    node("num", *atom(next(tokens))),
                    node("den", *atom(next(tokens))),
                )
            ]
        if t == r"\sqrt":
            hide = node("degHide")
            hide.set(qn("m:val"), "1")
            return [
                node(
                    "rad",
                    node("radPr", hide),
                    node("deg"),
                    node("e", *atom(next(tokens))),
                )
            ]
        if t.startswith("\\"):
            if t[1:] not in symbols:
                raise ValueError(t)
            t = symbols[t[1:]]
        txt = node("t")
        txt.text = t
        txt.set(qn("xml:space"), "preserve")
        return [node("r", txt)]

    def seq(nested=False):
        result = []
        for t in tokens:
            if t == "}":
                if not nested:
                    raise ValueError("括号不匹配")
                return result
            if t in ("_", "^") and result:
                base = result.pop()
                sub = t == "_"
                arg = atom(next(tokens))
                if not sub and base.tag == qn("m:sSub"):
                    result.append(node("sSubSup", *list(base), node("sup", *arg)))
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
        if nested:
            raise ValueError("括号不匹配")
        return result

    return node("oMath", *seq())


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
            delim = node("dPr")
            for tag, val in [
                ("begChr", "{" if b.get("cases") else "("),
                ("endChr", "" if b.get("cases") else ")"),
            ]:
                item = node(tag)
                item.set(qn("m:val"), val)
                delim.append(item)
            p._p.append(node("oMath", node("d", delim, node("e", matrix))))
        else:
            formulas = [formula(line) for line in b["text"].splitlines()]
            for i, eq in enumerate(formulas):
                if i:
                    p.add_run().add_break()
                p._p.append(eq)
        if b.get("number"):
            p.add_run("   (" + str(b["number"]) + ")")
    except (ValueError, StopIteration, RuntimeError):
        raw = str(b.get("matrix") or b.get("text"))
        alerts.append("保留原式 " + raw)
        p.add_run(raw)


def math_text(el):
    name = el.tag.split("}")[-1]
    if name == "t":
        return el.text or ""
    if name.endswith("Pr"):
        return ""
    children = [math_text(c) for c in el if not c.tag.endswith("Pr")]
    if name == "f" and len(children) == 2:
        return "(" + children[0] + ")/(" + children[1] + ")"
    if name == "acc":
        return "".join(children)+el[0][0].get(qn("m:val"),"")
    if name == "bar":
        return "¬("+"".join(children)+")"
    if name == "rad":
        return "√(" + children[-1] + ")"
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


def rich(p, text, alerts, cell=False):
    """Preserve technical identifiers like rst_n and PIN_68 in ordinary text."""
    parts = re.split(r"(\$[^$\n]+\$)", str(text))
    for i, part in enumerate(parts):
        if not part:continue
        if i % 2:
            equation(p, {"text":part[1:-1]}, alerts)
            continue
        if cell and re.fullmatch(r"[\w₀-₉¬⊕⊙·̅() +*/=−-]+",part) and re.search(r"(^[TfQUDRVI]_|\u0305)",part):
            equation(p, {"text":part}, alerts)
            continue
        for chunk in re.split(r"(?<![A-Za-z0-9_])([TfQUDRVI]_(?:\{[^{}\n]+\}|[a-zA-Z0-9]+|循环)|[A-Za-z]\u0305[₀-₉ₙ]*)",part):
            if not chunk:continue
            if re.fullmatch(r"[TfQUDRVI]_(?:\{[^{}\n]+\}|[a-zA-Z0-9]+|循环)|[A-Za-z]\u0305[₀-₉ₙ]*",chunk):
                equation(p, {"text":chunk},alerts)
            else:p.add_run(protect(chunk))
