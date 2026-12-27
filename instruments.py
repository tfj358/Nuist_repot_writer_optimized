"""Bounded experiment descriptions. No eval, shell, arbitrary HDL or external files."""

import itertools
import math
from io import BytesIO


def logic(spec):
    """Evaluate a topologically ordered network, all inputs or explicit timed vectors."""
    inputs = spec["inputs"]
    gates = spec["gates"]
    if not 1 <= len(inputs) <= 8 or not 1 <= len(gates) <= 16:
        raise ValueError("支持 1 至 8 个输入和 1 至 16 个逻辑门")
    names = inputs + [g[0] for g in gates]
    if len(set(names)) != len(names) or any(
        not isinstance(n, str) or not n or len(n) > 14 for n in names
    ):
        raise ValueError("信号名无效或重复")
    vectors = spec.get("vectors", list(itertools.product((0, 1), repeat=len(inputs))))
    if not 1 <= len(vectors) <= 256:
        raise ValueError("激励数量超限")
    results = []
    for vector in vectors:
        if len(vector) != len(inputs) or any(bit not in (0, 1) for bit in vector):
            raise ValueError("激励位宽或电平错误")
        nets = dict(zip(inputs, vector))
        for name, op, *args in gates:
            if op not in ("AND", "OR", "NOT", "XOR", "XNOR", "NAND", "NOR") or len(
                args
            ) != (1 if op == "NOT" else 2):
                raise ValueError("门类型或引脚数量错误")
            if not all(a in nets for a in args):
                raise ValueError("未连接的输入或组合环路")
            a, b = nets[args[0]], nets[args[-1]]
            nets[name] = {
                "AND": a & b,
                "OR": a | b,
                "NOT": 1 - a,
                "XOR": a ^ b,
                "XNOR": 1 - (a ^ b),
                "NAND": 1 - (a & b),
                "NOR": 1 - (a | b),
            }[op]
        results.append(list(nets.values()))
    if "expected" in spec and spec["expected"] != [r[-1] for r in results]:
        raise ValueError("末级逻辑与期望输出不符")
    return names, results


def network(spec, records):
    from PIL import Image, ImageDraw, ImageFont

    names, rows = logic(spec)

    def font(size):
        return ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", size)

    if spec.get("view") == "gates":
        gates = spec["gates"]
        image = Image.new("RGB", (1600, 140 + 170 * math.ceil(len(gates) / 2)), "white")
        d = ImageDraw.Draw(image)
        d.text(
            (40, 15),
            "同名信号相连  /  " + str(len(rows)) + " 组输入向量",
            font=font(36),
            fill="#21415b",
        )
        for j, (name, op, *args) in enumerate(gates):
            x, y = 310 + j % 2 * 800, 170 + j // 2 * 170
            d.rectangle(
                (x, y - 62, x + 143, y + 62), fill="#ecf4f8", outline="#28465c", width=4
            )
            d.text((x + 71, y), op, font=font(33), anchor="mm", fill="#173855")
            for i, a in enumerate(args):
                z = y if len(args) == 1 else y - 30 + i * 60
                d.text((x - 86, z), a, font=font(25), anchor="rm", fill="#125d71")
                d.line((x - 75, z, x, z), fill="#28465c", width=4)
            d.line((x + 143, y, x + 206, y), fill="#28465c", width=4)
            d.text((x + 217, y), name, font=font(25), anchor="lm", fill="#125d71")
    else:
        if len(rows) > 64:
            raise ValueError("超过 64 个向量，请按区间分组绘制")
        signals = spec.get("signals", names)
        if not 1 <= len(signals) <= 16:
            raise ValueError("每张波形图限 1 至 16 路")
        image = Image.new("RGB", (1920, 140 + 90 * len(signals)), "white")
        d = ImageDraw.Draw(image)
        scale = 1600 / len(rows)
        for i, row in enumerate(rows):
            x = 270 + i * scale
            d.line((x, 36, x, image.height - 88), fill="#d7e1eb", width=2)
            if i % max(1, math.ceil(len(rows) / 24)) == 0:
                d.text(
                    (x + scale / 2, image.height - 58),
                    str(i),
                    font=font(27),
                    anchor="mm",
                    fill="#28465c",
                )
        d.text(
            (238, image.height - 58),
            "向量编号",
            font=font(30),
            anchor="rm",
            fill="#28465c",
        )
        for j, key in enumerate(signals):
            y = 85 + 90 * j
            d.text((238, y), key, font=font(26), anchor="rm", fill="#28465c")
            pts = []
            for i, r in enumerate(rows):
                level = y + 26 - 52 * r[names.index(key)]
                pts.extend([(270 + scale * i, level), (270 + scale * (i + 1), level)])
            d.line(
                pts, fill=("#18609a" if key in spec["inputs"] else "#037269"), width=5
            )
    buf = BytesIO()
    image.save(buf, "PNG")
    buf.seek(0)
    if records is not None:
        records.append(
            dict(
                engine="组合逻辑枚举",
                caption=spec.get("caption"),
                nets=names,
                vectors=rows,
            )
        )
    return buf


def calculate(spec):
    """Compute nominal curves from explicit parameters, with no inference of physical observations."""
    import numpy as np

    mode = spec["mode"]
    out = {**spec, "mode": "line"}
    if mode == "fft":
        samples = np.asarray(spec["samples"], dtype=float)
        n = len(samples)
        rate = float(spec["sample_rate"])
        if (
            samples.ndim != 1
            or not 2 <= n <= 65536
            or not math.isfinite(rate)
            or rate <= 0
        ):
            raise ValueError("采样数据或采样率无效")
        x = np.fft.rfftfreq(n, 1 / rate)
        y = np.abs(np.fft.rfft(samples)) / n
        y[1 : (n + 1) // 2] *= 2
        out.setdefault("xlabel", "频率 / Hz")
        out.setdefault("ylabel", "单边幅值")
    elif mode == "response":
        lo, hi = map(float, spec["hz"])
        if not 0 < lo < hi:
            raise ValueError("频率范围无效")
        x = np.geomspace(lo, hi, 400)
        s = 2j * np.pi * x
        num, den = ([float(c) for c in spec[k]] for k in ("num", "den"))
        if not (1 <= len(num) <= 16 and 1 <= len(den) <= 16 and any(den)):
            raise ValueError("传递函数无效")
        with np.errstate(divide="raise", invalid="raise"):
            y = 20 * np.log10(np.abs(np.polyval(num, s) / np.polyval(den, s)))
        out.update(log_x=True, xlabel="频率 / Hz", ylabel="幅值 / dB")
    elif mode == "convolution":
        a, b = ([float(c) for c in spec[k]] for k in ("a", "b"))
        if not 1 <= len(a) * len(b) <= 1000000 or len(a) + len(b) > 8192:
            raise ValueError("序列过长或为空")
        y = np.convolve(a, b)
        x = np.arange(len(y))
        out.setdefault("xlabel", "n")
    else:
        raise ValueError("没有该计算工具")
    if not np.isfinite(y).all():
        raise ValueError("结果不是有限值")
    out["points"] = np.column_stack([x, y]).tolist()
    return out
