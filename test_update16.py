"""Nonlinear acceptance, capability boundaries and invalid evidence."""

import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app
import bench14
import experiment
import multisim16
import nonlinear as nl


class TestTransient(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.w = Path(temp.name)
        self.task = SimpleNamespace(
            path=self.w, work_dir=self.w, run=app.RunState(), materials=[], preflight={}
        )
        self.opts = dict(lab_mode="ngspice")
        self.j = dict(
            drive=["sin", 0, 1, 500],
            step=1e-5,
            stop=0.04,
            checks=[["frequency", 499, 501], ["pp", 0.95, 1.05]],
        )
        self.d = dict(parts=[["R1", "x", "out", 1000], ["R2", "out", "0", 1000]])
        self.s = dict(
            brief="divider check",
            source="unit test",
            domain="nonlinear",
            mode="replay",
            locked=self.d["parts"],
            jobs=[self.j],
        )

    def test_scope(self):
        opts = app.normalize_reviews(
            dict(lab_mode="Multisim", circuit_mode="自主设计", sim_cross=True)
        )
        self.assertTrue(opts["sim_cross"])
        for mode in ["关闭", "ModelSim", "本地求解"]:
            self.assertFalse(
                nl.solve(self.task, dict(lab_mode=mode), self.w, self.s)["validated"]
            )
        with patch("multisim16.helper", return_value=None):
            self.assertFalse(nl.solve(self.task, opts, self.w, self.s)["validated"])

    def test_missing_model_and_floating_pins(self):
        for p in [
            ["R3", "open", "0", 3],
            ["A1", "x", "0", "out", "model"],
            ["A1", "x", "0", "0", "op"],
            ["D2", "x", "out", "signal\n.control"],
            ["R1", "x", "0", 10],
            ["S1", "x", "out", "y", "0", 0, -1],
        ]:
            with self.subTest(part=p), self.assertRaises(ValueError):
                nl.netlist(
                    dict(self.s, mode="design"),
                    dict(parts=self.d["parts"] + [p]),
                    self.j,
                )

    def test_locked(self):
        with self.assertRaises(ValueError):
            nl.netlist(self.s, dict(parts=[["R1", "x", "out", 2]]), self.j)
        with self.assertRaises(ValueError):
            nl.netlist(dict(self.s, fixed={"R2": 300}), self.d, self.j)
        with self.assertRaises(ValueError):
            nl.netlist(self.s, self.d, dict(self.j, set={"R3": 1}))

        with self.assertRaisesRegex(ValueError, "不能扫描锁定参数"):
            nl.netlist(
                dict(self.s, fixed={"R1": 1000}), self.d, dict(self.j, set={"R1": 2000})
            )

    def test_conflict(self):
        with self.assertRaisesRegex(ValueError, "积分扫幅"):
            nl.jobs(dict(self.s, integration=dict(v=2, pp=6, hz=3000, r=1e4, c=1e-7)))

    def test_oscillator_and_bounds(self):
        for changed in [
            dict(osc=True),
            dict(step=1e-13),
            dict(stop=float("inf")),
            dict(checks=[]),
            dict(drive=["dc", "1\n.control"]),
            dict(drive=["ramp", 1, -1]),
        ]:
            with self.assertRaises(ValueError):
                nl.jobs(dict(self.s, jobs=[dict(self.j, **changed)]))
        bad, unstable = nl.validate(
            dict(self.j, osc=True), {"frequency": 500}, {"frequency": 900}
        )
        self.assertTrue(bad and unstable)

    def test_interpolation(self):
        np = nl.array()
        t = np.linspace(0, 0.04, 4001)
        x = np.sin(t * 2 * np.pi * 500)
        m = nl.measure(dict(time=t, x=x, out=-x), self.j)
        self.assertAlmostEqual(m["frequency"], 500, places=4)
        self.assertAlmostEqual(m["corr"], -1, places=5)
        self.assertAlmostEqual(m["duty"], 0.5, places=3)
        self.assertAlmostEqual(m["rms"], 2**-0.5, places=4)

    def test_ramp(self):
        np = nl.array()
        t = np.linspace(0, 1, 4001)
        x = 1 - 4 * abs(t - 0.5)
        m = nl.measure(
            dict(time=t, x=x, out=np.where((t > 0.3) & (t < 0.9), -5.0, 5.0)),
            dict(drive=["ramp", -1, 1]),
        )
        self.assertAlmostEqual(m["up"], 0.2, delta=0.001)
        self.assertAlmostEqual(m["down"], -0.6, delta=0.001)
        self.assertEqual(m["polarity"], -1)
        self.assertNotIn("frequency", m)

    def test_unknown_tampered_measurement(self):
        with self.assertRaises(ValueError):
            nl.netlist(self.s, self.d, dict(self.j, watch=["spoof"]))
        bad, _ = nl.validate(self.j, dict(pp=1), dict(pp=1))
        self.assertTrue(bad)
        p = self.w / "fake.raw"
        p.write_text("Title: Constant values\n", "ascii")
        with self.assertRaises(ValueError):
            multisim16.read_raw(p, ["time", "out"])

    def test_parse_multisim(self):
        p = self.w / "data.raw"
        p.write_text(
            "Plotname: Transient Analysis\nFlags: real\nNo. Points: 2\nVariables:\n0 n1 time time\n1 n2 voltage V(out)\nValues:\n0 0 2\n1 1 3\n",
            "ascii",
        )
        self.assertEqual(
            multisim16.read_raw(p, ["time", "out"]).tolist(), [[0, 2], [1, 3]]
        )
        with self.assertRaises(ValueError):
            multisim16.read_raw(p, ["time", "other"])

    def test_target_groups(self):
        with patch(
            "nonlinear.solve", return_value=dict(files={}, validated=True, status="ok")
        ):
            j = experiment.solve_targets(
                self.task, {}, self.w, dict(targets=[self.s] * 5)
            )
            self.assertEqual(len(j["targets"]), 5)
        with self.assertRaises(ValueError):
            experiment.solve_targets(self.task, {}, self.w, dict(targets=[self.s] * 9))

    def test_candidates(self):
        d = dict(self.d, tune={"R1": [900, 1100]})
        self.assertEqual(len(list(nl.candidates(d, self.s, []))), 1)
        self.assertEqual(
            len(list(nl.candidates(d, dict(self.s, mode="design"), []))), 3
        )
        with self.assertRaises(ValueError):
            list(nl.candidates(d, dict(self.s, mode="design", fixed={"R1": 1000}), []))

    def test_design_only(self):
        with patch("nonlinear.run") as run:
            r = nl.solve(self.task, dict(lab_mode="仅设计图"), self.w, self.s)
            self.assertFalse(r["validated"])
            self.assertIn("circuit", r["files"])
            run.assert_not_called()

    def test_live_execution_and_cache(self):
        if not bench14.spice():
            self.skipTest("no ngspice")
        with patch("experiment.plan", return_value=self.s):
            experiment.execute(self.task, self.opts)
            wd, result = self.task.lab
            self.assertTrue(result["validated"], result)
            with zipfile.ZipFile(self.w / "samples.zip", "w") as z:
                experiment.bundle(self.task, z)
                self.assertIn(
                    "attempt-1/variant-0/case-1/grid-1/trace.csv.gz", z.namelist()
                )
            with patch(
                "nonlinear.subprocess.Popen", side_effect=AssertionError("cache miss")
            ):
                r, data = nl.evaluate(
                    self.task, self.w / "next", self.s, self.d, self.j, bench14.spice()
                )
                self.assertTrue(all(h["cache"] for h in r["history"]))
            (wd / result["trace"]).write_text("spoof")
            with (
                self.assertRaises(ValueError),
                zipfile.ZipFile(self.w / "bad.zip", "w") as z,
            ):
                experiment.bundle(self.task, z)

    def test_negative_replay(self):
        if not bench14.spice():
            self.skipTest("no ngspice")
        self.j["checks"] = [["frequency", 90, 110]]
        with patch("nonlinear.propose") as design:
            r = nl.solve(self.task, self.opts, self.w, self.s)
            self.assertFalse(r["validated"])
            design.assert_not_called()

    def test_cancel(self):
        self.task.run.cancel_requested = True
        with self.assertRaises(InterruptedError):
            nl.evaluate(self.task, self.w, self.s, self.d, self.j, None)

    def test_ms_retry_preserves_evidence(self):
        def first(t, folder, net, cols, stop, tool):
            if "1e-5" in net:
                (folder / "network.cir").write_text(net)
                (folder / "simulation.log").write_text("Internal simulation error.")
                raise ValueError("failed")
            return net

        with (
            patch("nonlinear._trial", side_effect=first),
            patch("nonlinear.time.sleep"),
        ):
            result = nl.run(
                self.task, self.w, "reltol=1e-5", [], 1, Path("powershell.exe")
            )
        self.assertEqual(result, "reltol=1e-4")
        self.assertEqual((self.w / "failed-network.cir").read_text(), "reltol=1e-5")
        self.assertTrue((self.w / "failed-simulation.log").is_file())
        self.assertTrue((self.w / "failed-2-simulation.log").is_file())

    def test_forced_oscillation_rejected(self):
        with self.assertRaises(ValueError):
            nl.jobs(dict(self.s, brief="自激振荡器"))
        spec = dict(self.s, jobs=[dict(self.j, drive=["dc", 2])])
        self.assertTrue(nl.jobs(spec)[0]["osc"])
