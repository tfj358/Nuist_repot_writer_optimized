"""Per-stage usage and a content-addressed cache for extracted PDF text."""
import hashlib
import json
import tempfile
from pathlib import Path


def budget(value):
    if isinstance(value, (float, bool)):
        raise ValueError('Token 预算应为非负整数')
    try:
        amount = int(value or 0)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('Token 预算应为非负整数') from None
    if not 0 <= amount <= 10**10:
        raise ValueError('Token 预算超出范围')
    return amount


def normalize(raw, driver):
    aliases = {
        'inputTokens': ('inputTokens', 'input_tokens'),
        'outputTokens': ('outputTokens', 'output_tokens'),
        'cacheReadTokens': ('cacheReadTokens', 'cache_read_input_tokens', 'cacheReadInputTokens', 'cached_input_tokens'),
        'cacheWriteTokens': ('cacheWriteTokens', 'cache_creation_input_tokens', 'cacheCreationInputTokens'),
        'reasoningTokens': ('reasoningTokens', 'reasoning_output_tokens', 'reasoning_tokens'),
        'totalTokens': ('totalTokens', 'total_tokens'),
    }
    values = {}
    for field, keys in aliases.items():
        for key in keys:
            if key in raw and raw[key] is not None:
                try:
                    values[field] = max(0, int(raw[key]))
                except (TypeError, ValueError, OverflowError):
                    pass
                break
    if 'totalTokens' not in values and {'inputTokens', 'outputTokens'} <= values.keys():
        total = values['inputTokens'] + values['outputTokens']
        # Codex includes cache reads in input. DSH and WorkBuddy report separate cache buckets.
        if driver != 'codex' and 'cached_input_tokens' not in raw:
            total += values.get('cacheReadTokens', 0) + values.get('cacheWriteTokens', 0)
        values['totalTokens'] = total
    if 'inputTokens' in values and 'cacheReadTokens' in values:
        values['uncached']=max(0,values['inputTokens']-(values['cacheReadTokens'] if driver=='codex' or 'cached_input_tokens' in raw else 0))
    return values


def snapshot(usage):
    return dict(usage, phases={name: dict(values) for name, values in usage.get('phases', {}).items()})


def record(usage, raw, driver, stage):
    values = normalize(raw if isinstance(raw, dict) else {}, driver)
    if not usage.get('phases') and usage.get('steps'):
        legacy = {k: usage[k] for k in ('inputTokens', 'outputTokens', 'totalTokens', 'steps') if k in usage}
        usage['phases'] = {'历史用量': legacy}
    phases = usage.setdefault('phases', {})
    phase = phases.setdefault(stage, {})
    for bucket in (usage, phase):
        bucket['steps'] = bucket.get('steps', 0) + 1
        for key, value in values.items():
            bucket[key] = bucket.get(key, 0) + value
        if 'totalTokens' not in values:
            bucket['missing'] = bucket.get('missing', 0) + 1


def cached_pdf(path, page_range, sparse, extract, root):
    digest = hashlib.sha256(('pdf-v3\0' + page_range).encode())
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    target = root / (digest.hexdigest() + '.json')
    try:
        data = json.loads(target.read_text('utf8'))
        result = data['result']
        if (not isinstance(result, list) or len(result) != 4 or not isinstance(result[0], str)
                or not isinstance(result[1], int) or not isinstance(result[2], list)
                or not isinstance(data['sparse'], list)):
            raise ValueError('invalid cache')
        if sparse is not None:
            sparse.extend(data['sparse'])
        return tuple(result)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    pages = []
    result = extract(path, page_range, pages)
    if sparse is not None:
        sparse.extend(pages)
    if result[1]:
        temporary = None
        try:
            root.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile('w', dir=root, delete=False, encoding='utf8') as stream:
                temporary = Path(stream.name)
                json.dump(dict(result=result, sparse=pages), stream, ensure_ascii=False)
            temporary.replace(target)
        except OSError:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return result
