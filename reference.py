"""Independent, bounded digital reference machines. No candidate design is read here."""

from bench14 import integer, require


def expand(spec, limit):
    s = dict(spec)
    s.pop("reference_rows", None)
    integer(limit, 128, 4096)
    if s.get("logic") != "seq":
        return s
    if "runs" in s:
        require("vectors" not in s, "runs 和 vectors 只能选一项")
        inputs = []
        for value, count in s.pop("runs"):
            require(type(count) is int and count > 0, "重复拍数须为正整数")
            require(
                len(inputs) + count <= limit,
                f"测试超过 {limit} 拍，请提高时序上限或缩短重复输入",
            )
            inputs.extend([value] * count)
        s["vectors"] = inputs
    require(len(s["vectors"]) <= limit, f"测试超过 {limit} 拍，请提高时序上限")
    if "oracle" not in s:
        require(
            len(s["vectors"]) <= 128,
            "长序列请改用独立参考状态表或计数规则，避免手填长预期表",
        )
        return s
    b = integer(s["bits"], 1, 32)
    w = integer(s["width"], 1, 64)
    ref = s["oracle"]
    initial = integer(ref["initial"], 0, 2**64 - 1)
    if ref["type"] == "counter":
        modulus = integer(ref["modulus"], 2, 2**w)
        require(initial < modulus, "计数初态越界")
        enable = ref.get("enable_bit")
        if enable is not None:
            integer(enable, 0, b - 1)

        def step(q, x):
            after = (q + (1 if enable is None else (x >> enable) & 1)) % modulus
            return after, after
    elif ref["type"] == "fsm":
        edges = {}
        integer(len(ref["edges"]), 1, 4096)
        for before, x, after, y in ref["edges"]:
            integer(before, 0, 2**64 - 1)
            integer(x, 0, 2**b - 1)
            require((before, x) not in edges, "参考状态表含重复转移")
            edges[before, x] = integer(after, 0, 2**64 - 1), integer(y, 0, 2**w - 1)

        def step(q, x):
            require((q, x) in edges, f"参考状态表缺少现态 {q}、输入 {x} 的转移")
            return edges[q, x]
    else:
        raise ValueError("未知参考机类型")
    q = initial
    rows = []
    resets = set(s.get("resets", [])) | {0}
    for i, x in enumerate(s["vectors"]):
        integer(x, 0, 2**b - 1)
        if i in resets:
            q = initial
        before = q
        q, y = step(q, x)
        rows.append(
            dict(index=i, x=x, before=before, state=q, target=y, reset=int(i in resets))
        )
    expected = [r["target"] for r in rows]
    if "expected" in s and s["expected"] != expected:
        raise ValueError("手填预期与独立参考机不符，请检查参考规则或原始数据")
    s.update(expected=expected, reference_rows=rows)
    return s
