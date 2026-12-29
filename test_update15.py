"""Digital report regressions with synthetic specifications and temporary tasks."""

import csv
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app
import bench14
import experiment
import labtools
import reference
import serial_logic
import workflow


class TimingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.w = Path(temp.name)
        self.t = SimpleNamespace(
            path=self.w,
            work_dir=self.w,
            info={},
            preflight={},
            materials=[],
            run=app.RunState(),
        )
        self.serial = dict(
            domain="digital",
            logic="seq",
            profile="serial101_bcd",
            source="test",
            brief="overlap + BCD",
            words=["10101110", "10101010", "01010101"],
        )
        self.generic = dict(
            domain="digital",
            logic="seq",
            source="test",
            brief="counter",
            bits=32,
            width=64,
            period_ns=10,
            runs=[[2**31, 512]],
            oracle=dict(
                type="counter", modulus=2**64, initial=2**64 - 2, enable_bit=31
            ),
        )
        expr = "(q+(x>>31))&18446744073709551615"
        self.design = dict(initial=2**64 - 2, state_bits=64, next=expr, output=expr)

    def execute(self, spec, mode="本地求解", **kwargs):
        with patch("experiment.plan", return_value=spec):
            experiment.execute(self.t, dict(lab_mode=mode, **kwargs))
        return self.t.lab

    def test_large_counter(self):
        spec = reference.expand(self.generic, 512)
        for mode in ["本地求解"] + (["ModelSim"] if labtools.discover("vsim") else []):
            _, rows = bench14.simulate(spec, self.design, self.w, mode)
            self.assertTrue(all(r["passed"] for r in rows))
            self.assertEqual(rows[1]["actual"], 0)
            self.assertLess((self.w / "design.v").stat().st_size, 3000)
        with self.assertRaises(ValueError):
            bench14.simulate(spec, dict(self.design, state_bits=65), self.w)
        with self.assertRaises(ValueError):
            bench14.check(dict(spec, logic="comb"))

    def test_fsm_and_conflict(self):
        s = dict(
            self.generic,
            bits=1,
            width=1,
            runs=[[1, 8]],
            resets=[3],
            oracle=dict(type="fsm", initial=0, edges=[[0, 1, 1, 1], [1, 1, 0, 0]]),
        )
        self.assertEqual(reference.expand(s, 512)["expected"], [1, 0, 1, 1, 0, 1, 0, 1])
        with self.assertRaisesRegex(ValueError, "不符"):
            reference.expand(dict(s, expected=[0] * 8), 512)
        with self.assertRaisesRegex(ValueError, "重复"):
            reference.expand(
                dict(s, oracle=dict(s["oracle"], edges=[[0, 1, 1, 1]] * 2)), 512
            )
        with self.assertRaisesRegex(ValueError, "超过"):
            reference.expand(self.generic, 128)
        with self.assertRaises(ValueError):
            app.normalize_reviews(dict(sim_cycles=6000))
        self.assertEqual(
            app.normalize_reviews({}, previous=dict(sim_cycles=1024))["sim_cycles"],
            1024,
        )

    def test_generic_theory_on_failure(self):
        s = dict(
            self.generic,
            width=4,
            runs=[[1, 64]],
            oracle=dict(type="counter", modulus=9, initial=0),
        )
        with patch(
            "experiment.propose",
            return_value=dict(self.design, initial=0, next="0", output="0"),
        ):
            wd, info = self.execute(s)
        self.assertFalse(info["validated"])
        self.assertEqual(set(info["files"]), {"theory_state", "theory_wave"})
        self.assertIn("first_failure", info["attempts"][0])
        self.assertTrue((wd / "theory.csv").exists())

    def test_serial_full(self):
        mode = "ModelSim" if labtools.discover("vsim") else "本地求解"
        wd, info = self.execute(self.serial, mode)
        self.assertTrue(info["validated"], info["status"])
        self.assertEqual(set(info["files"]), {"wave", "circuit", "boundary"})
        self.assertEqual(len(info["modules"]), 4)
        self.assertTrue(all(m["validated"] for m in info["modules"].values()))
        with (wd / info["trace"]).open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 512)
        for i, hits in enumerate([[3, 5], [3, 5, 7], [4, 6, 8]]):
            self.assertEqual(
                [
                    j + 1
                    for j, r in enumerate(rows[i * 8 : i * 8 + 8])
                    if r["hit"] == "1"
                ],
                hits,
            )
        self.assertEqual(
            [int(rows[23 + j]["count"]) for j in [9, 20, 21, 200, 201]],
            [4, 9, 10, 99, 0],
        )
        self.assertEqual(
            len(set((r["fsm_before"], r["bit"]) for r in rows if int(r["x"]) >= 256)), 8
        )
        self.assertIn(224, info["samples"]["indices"])
        self.assertEqual(rows[-8]["state"], "0")
        with zipfile.ZipFile(self.w / "out.zip", "w") as bundle:
            experiment.bundle(self.t, bundle)
            for key in ["source", "counter", "detector", "attempt-1"]:
                for name in ["spec.json", "design.v", "testbench.v", "trace.csv"] + (
                    ["simulation.log", "trace.vcd"] if mode == "ModelSim" else []
                ):
                    self.assertIn(key + "/" + name, bundle.namelist())
        obj = dict(notes="", blocks=[dict(type="heading", text="五、思考与总结")])
        labtools.integrate(self.t, obj)
        self.assertEqual(obj["blocks"][-1]["type"], "heading")
        self.assertEqual(sum(b["type"] == "table" for b in obj["blocks"]), 1)

    def test_missing_modelsim(self):
        with patch("bench14.discover", return_value=None):
            wd, info = self.execute(self.serial, "ModelSim")
        self.assertFalse(info["validated"])
        self.assertNotIn("samples", info)
        self.assertTrue((wd / "theory.csv").is_file())
        obj = dict(
            notes="",
            blocks=[
                dict(
                    type="image",
                    path=(wd / "wave.png").relative_to(self.w).as_posix(),
                    caption="图1 上板实测",
                )
            ],
        )
        labtools.integrate(self.t, obj)
        self.assertTrue(
            all(
                "理论推演" in b["caption"] and "上板" not in b["caption"]
                for b in obj["blocks"]
                if b["type"] == "image"
            )
        )

    def test_linked_registers(self):
        xs = [1, 0, 1, 1, 0, 0, 1, 0]
        stage = dict(
            domain="digital",
            logic="seq",
            source="test",
            brief="delay",
            bits=1,
            width=1,
            vectors=xs,
            expected=xs,
            period_ns=10,
        )
        top = dict(
            stage, stages=[stage, stage], resets=[3], expected=[0, 1, 0, 0, 1, 0, 0, 1]
        )
        design = dict(state_bits=1, initial=0, next="x", output="x")
        mode = "ModelSim" if labtools.discover("vsim") else "本地求解"
        with patch("experiment.propose", return_value=design) as propose:
            wd, info = self.execute(top, mode)
            self.assertTrue(info["validated"], info["status"])
            self.assertEqual(propose.call_count, 2)
            self.assertIn("stage-1/attempt-1/trace.csv", self.t.lab_hashes)
            self.assertIn(
                "stage1 u1(clk,rst,y0,q1,y1)",
                (wd / "attempt-1/design.v").read_text("ascii"),
            )
            wd, info = self.execute(dict(top, expected=[0] * 8))
            self.assertFalse(info["validated"])
            self.assertEqual(info["attempts"][0]["first_failure"]["index"], 1)
            self.assertEqual(set(info["files"]), {"stage-1", "stage-2"})

    def test_partial(self):
        test = serial_logic.test_stage

        def fail_joint(stage, *args):
            if stage == "system":
                raise RuntimeError("missing joint samples")
            return test(stage, *args)

        with patch("serial_logic.test_stage", side_effect=fail_joint):
            wd, info = self.execute(self.serial, sim_cycles=128)
        self.assertFalse(info["validated"])
        self.assertEqual(info["figure_sources"]["counter"], "counter")
        self.assertEqual(info["figure_sources"]["wave"], "theory")
        self.assertTrue((wd / "counter.png").is_file())

    def test_design_only(self):
        with patch("bench14.run") as run:
            wd, info = self.execute(self.serial, "仅设计图")
        run.assert_not_called()
        self.assertFalse(info["validated"])
        self.assertEqual(set(info["files"]), {"circuit"})
        self.assertFalse((wd / "attempt-1/trace.csv").exists())

    def test_counter_equation(self):
        import layout12

        eq = layout12.formula(
            r"N_{n}=\left\lfloor\frac{n-1}{2}\right\rfloor\bmod 100，\quad n\geq1"
        )
        self.assertIn("⌊", layout12.math_text(eq))
        self.assertIn("⌋", layout12.math_text(eq))

    def test_course_routing(self):
        title = "序列信号检测器设计"
        # New routing relies on verified task requirements and explicit requests.
        self.t.info = dict(course="数电实验", title=title)
        self.assertTrue(experiment.eligible(self.t, {}))
        for course in ("模电实验", "工程制图", "EDA设计与仿真"):
            self.assertNotIn("命中", str(workflow.content_plan(course, title, [])))
