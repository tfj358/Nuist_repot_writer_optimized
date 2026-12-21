"""Read-only DOCX checks. Exit 1 requests review, 2 indicates invalid input."""
import argparse
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


def check_docx(path, evidence=None, require_curves=False):
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read('word/document.xml'))
    paragraphs = root.findall('.//{*}p')
    lines = [''.join(t.text or '' for t in p.iterfind('.//{*}t')) for p in paragraphs]
    images = {i for i, p in enumerate(paragraphs)
              if any(p.find('.//{*}' + tag) is not None for tag in ('blip', 'imagedata', 'chart'))}
    formulas = len(root.findall('.//{*}oMath'))
    headings = [line for line in lines if re.fullmatch(
        r'[一二三四五六七八九十0-9、. ]*(?:实验目的|实验仪器|实验原理|实验内容|实验数据|讨论|实验结果).{0,10}', line)]
    warnings = []
    if not headings:
        warnings.append('heading_coverage_missing')
    if evidence is not None:
        cleaned = re.sub(r'扫描全能王|创建|CamScanner|[ ]', '', evidence, flags=re.I)
        if len("".join(cleaned.split())) < 40:
            warnings.append('review_original_pages')
    if not formulas and re.search(r'frac|√|传递函数|频率响应|=.{1,30}/', (evidence or '') + chr(10).join(lines)):
        warnings.append('formula_objects_missing')
    if require_curves:
        captions = [i for i, line in enumerate(lines) if re.match(
            r'^[ ]*图[ ]*[0-9]+.*(?:幅频|相频|频率响应|理论响应|幅值响应)', line)]
        if not any(i - 1 in images or i + 1 in images for i in captions):
            warnings.append('curve_coverage_missing')
    return dict(images=len(root.findall('.//{*}blip')) + len(root.findall('.//{*}imagedata')),
                tables=len(root.findall('.//{*}tbl')), omml_formulas=formulas,
                heading_hits=headings, warnings=warnings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('docx', type=Path)
    parser.add_argument('--evidence-text', type=Path)
    parser.add_argument('--require-curves', action='store_true')
    args = parser.parse_args()
    try:
        evidence = args.evidence_text.read_text(encoding='utf-8-sig') if args.evidence_text else None
        result = check_docx(args.docx, evidence, args.require_curves)
    except (OSError, UnicodeError, BadZipFile, KeyError, ET.ParseError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result['warnings']))


if __name__ == '__main__':
    raise SystemExit(main())
