"""Regression tests use unrelated small specifications, no course identifiers."""

import math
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


class TestBench(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w = Path(tmp.name)
        self.s = dict(
            domain="digital",
            logic="comb",
            source="test",
            brief="even parity bit",
            bits=2,
            width=1,
            period_ns=10,
            vectors=[0, 1, 2, 3],
            expected=[0, 1, 1, 0],
        )
        self.d = dict(initial=0, state_bits=0, next="0", output="(x^(x>>1))&1")
        self.a = dict(
            domain="analog",
            source="test",
            brief="divider",
            kind="dc",
            cases=[dict(v=[x], target=x / 3, tol=1e-6) for x in [-1, 0, 1]],
        )
        self.parts = dict(parts=[["R1", "x1", "out", 2000], ["R2", "out", "0", 1000]])
        self.t = SimpleNamespace(
            run=app.RunState(),
            info={},
            path=self.w,
            work_dir=self.w,
            materials=[],
            preflight={},
        )
        self.opts = dict(lab_mode="本地求解")

    def sim(self, s, d, mode="本地求解"):
        _, rows = bench14.simulate(s, d, self.w, mode)
        self.assertTrue(rows and all(r["passed"] for r in rows))
        return rows

    def test_exhaustive(self):
        self.sim(self.s, self.d)
        with self.assertRaises(ValueError):
            self.sim(dict(self.s, vectors=[0, 1, 1, 3]), self.d)
        with self.assertRaises(ValueError):
            self.sim(self.s, dict(self.d, state_bits=1))
        with self.assertRaises(ValueError):
            self.sim(self.s, dict(self.d, output="4"))

    def test_reset(self):
        s = dict(
            self.s,
            logic="seq",
            bits=1,
            vectors=[1] * 8,
            expected=[1, 0, 1, 1, 0, 1, 0, 1],
            resets=[3],
        )
        rows = self.sim(s, dict(self.d, state_bits=1, next="q^x", output="q^x"))
        self.assertEqual(rows[3]["reset"], 1)

    def test_negative_vectors(self):
        with self.assertRaises(ValueError):
            self.sim(dict(self.s, vectors=[-1, 1, 2, 3]), self.d)
        for expr in [
            '__import__("os")',
            "0 if 1 else exec(x)",
            "x**2",
            "1 << 100",
            "q.real",
            "x[0]",
        ]:
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                bench14.expression(expr)(1, 2)

    def test_reject_netlist_commands(self):
        for idx, bad in [
            (0, "R1\n.shell foo"),
            (1, "n\n.control"),
            (3, "1\n.end"),
            (3, float("nan")),
            (3, -1),
        ]:
            with self.subTest(idx=idx), self.assertRaises(ValueError):
                part = list(self.parts["parts"][0])
                part[idx] = bad
                self.sim(self.a, dict(parts=[part, self.parts["parts"][1]]))

    def test_native_math(self):
        import layout12

        f = layout12.formula(r"\dot{U}_{o}=\frac{\tau}{\lg 10}+\arctan x")
        self.assertIn("τ", layout12.math_text(f))
        self.assertIn("arctan", layout12.math_text(f))

    def test_dc_limit(self):
        self.sim(self.a, self.parts)
        engine, rows = bench14.simulate(
            dict(self.a, limit=0.25), self.parts, self.w, "本地求解"
        )
        self.assertEqual([r["passed"] for r in rows], [False, True, False])

    def test_rl_ac(self):
        a = dict(
            self.a,
            kind="ac",
            cases=[
                dict(
                    v=[1],
                    hz=f,
                    target=1 / math.hypot(1, 2 * math.pi * f * 0.01 / 20),
                    tol=1e-6,
                )
                for f in (1, 500, 5000)
            ],
        )
        parts = dict(parts=[["L1", "x1", "out", 0.01], ["R1", "out", "0", 20]])
        self.sim(a, parts)
        if bench14.spice():
            self.sim(a, parts, "ngspice")

    def test_tran(self):
        a = dict(
            self.a,
            kind="tran",
            cases=[dict(v=[1], t=i, target=1 - 2 ** (-i), tol=1e-8) for i in range(4)],
        )
        for kind in ("C", "L"):
            parts = (
                [["R1", "x1", "out", 1], ["C1", "out", "0", 1]]
                if kind == "C"
                else [["L1", "x1", "out", 1], ["R1", "out", "0", 1]]
            )
            self.sim(a, dict(parts=parts))
        with self.assertRaises(RuntimeError):
            self.sim(a, dict(parts=parts), "ngspice")

    def test_explicit_backend_never_substituted(self):
        with patch("bench14.discover", return_value=None):
            with self.assertRaises(RuntimeError):
                self.sim(self.s, self.d, "ModelSim")
            self.sim(self.s, self.d, "自动")
        with patch("bench14.spice", return_value=None):
            with self.assertRaises(RuntimeError):
                self.sim(self.a, self.parts, "ngspice")

    def test_external_logic(self):
        if not labtools.discover("vsim"):
            self.skipTest("no ModelSim")
        self.sim(self.s, self.d, "ModelSim")
        self.assertTrue((self.w / "simulation.log").is_file())
        self.assertIn(
            "$enddefinitions",
            (self.w / "trace.vcd").read_text("ascii", errors="ignore"),
        )

    def test_bad_external_data(self):
        with (
            patch("bench14.spice", return_value="x"),
            patch("bench14.run", return_value="v(out) = 1\n" * 3),
        ):
            with self.assertRaises(ValueError):
                self.sim(self.a, self.parts, "ngspice")
        with (
            patch("bench14.discover", return_value=Path("vsim")),
            patch("bench14.run", return_value="RW 0 0 x"),
        ):
            with self.assertRaises(RuntimeError):
                self.sim(self.s, self.d, "ModelSim")

    def test_retry(self):
        with patch(
            "experiment.ask", side_effect=[self.s, dict(self.d, output="0"), self.d]
        ) as ask:
            experiment.execute(self.t, self.opts)
        wd, info = self.t.lab
        self.assertEqual(info["selected"], 2)
        self.assertNotIn("expected", ask.call_args_list[1].args[3])
        self.assertIn("首个反例", ask.call_args_list[2].args[3])
        self.assertEqual(info["attempts"][0]["failed"], 2)
        self.assertTrue(info["validated"])
        self.assertIn("wave", info["files"])
        with zipfile.ZipFile(self.w / "proof.zip", "w") as z:
            experiment.bundle(self.t, z)
            self.assertIn("attempt-1/trace.csv", z.namelist())
            self.assertNotIn("requirements", str(z.namelist()))
        (wd / "attempt-2/trace.csv").write_text("changed")
        with self.assertRaises(ValueError):
            labtools.integrate(self.t, {})

    def test_no_progress(self):
        with patch(
            "experiment.propose", return_value=dict(self.d, output="0")
        ) as propose:
            info = experiment.solve(self.t, self.opts, self.w, self.s)
        self.assertFalse(info["validated"])
        self.assertEqual(propose.call_count, 2)

    def test_design_only(self):
        with (
            patch("experiment.propose", return_value=self.d),
            patch("bench14.run") as run,
        ):
            info = experiment.solve(self.t, dict(lab_mode="仅设计图"), self.w, self.s)
            run.assert_not_called()
        self.assertFalse(info["validated"])
        self.assertEqual(set(info["files"]), {"circuit"})

    def test_quality_reject(self):
        with (
            patch("experiment.ask", return_value={"ok": False}),
            patch("experiment.propose") as propose,
        ):
            info = experiment.solve(self.t, dict(strategy="质量优先"), self.w, self.s)
            propose.assert_not_called()
        self.assertFalse(info["validated"])

    def test_budget_cancel(self):
        self.t.run.usage["totalTokens"] = 5
        with self.assertRaises(ValueError):
            experiment.ask(self.t, dict(sim_budget=5), "x", "", self.w)
        self.t.run.cancel_requested = True
        with self.assertRaises(InterruptedError):
            experiment.solve(self.t, {}, self.w, self.s)

    def test_route(self):
        self.assertTrue(
            experiment.eligible(self.t, dict(extra="模拟电子技术交流电路设计"))
        )
        for opts in [
            dict(extra="数字电路设计，不要仿真"),
            dict(lab_mode="关闭"),
            dict(extra="物理测量"),
        ]:
            self.assertFalse(experiment.eligible(self.t, opts))
        self.assertEqual(
            app.normalize_reviews(dict(sim_budget="123", lab_mode="ngspice"))[
                "sim_budget"
            ],
            123,
        )
        with self.assertRaises(ValueError):
            app.normalize_reviews(dict(lab_mode="invalid"))
