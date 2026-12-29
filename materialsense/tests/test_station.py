"""Unittest checks for the equipment and the shared CLI/GUI data path."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

import mujoco as mj
import numpy as np

from bench import FINGERS, Action, Workbench, report
from experiment import check, save


class StationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = Workbench()

    def test_mechanical_connection_and_zero(self):
        b = self.b
        b.reset()
        self.assertEqual((b.m.nq, b.m.nu, b.m.nsensor), (37, 27, 11))
        self.assertEqual(b.m.body("rh_wrist").parentid[0], b.m.body("attachment").id)
        self.assertEqual(b.m.body("attachment").parentid[0], b.m.body("link7").id)
        for name in FINGERS:
            self.assertEqual(
                b.m.sensor("touch_" + name).objid[0], b.m.site("tip_" + name).id
            )
        mj.mj_step(b.m, b.d, nstep=2000)
        self.assertEqual(b.d.ncon, 0)
        np.testing.assert_allclose(b.d.sensordata, 0, atol=1e-10)

    def test_export_and_reset(self):
        b = self.b
        a = Action("D", "thumb", "slide", 1.5)
        rows = list(b.run(a))
        w = report(a, rows)
        self.assertEqual(check(w, rows), [])
        with tempfile.TemporaryDirectory() as tmp:
            folder = save(rows, w, Path(tmp))
            with (folder / "sensors.csv").open() as stream:
                data = list(csv.DictReader(stream))
            self.assertEqual(len(rows), len(data))
            self.assertAlmostEqual(
                max(float(r["thumb_N"]) for r in data),
                max(r.thumb_N for r in rows),
                places=6,
            )
            self.assertAlmostEqual(
                json.loads((folder / "summary.json").read_text())["ratio"],
                0.7,
                places=3,
            )
        replay = report(a, list(b.run(a)))
        self.assertAlmostEqual(replay["slide_mm"], w["slide_mm"], places=7)

    def test_two_fingers_and_modes(self):
        for a in (Action("A", "index", "press", 2), Action("F", "ring", "slide", 1)):
            rows = list(self.b.run(a))
            result = report(a, rows)
            self.assertFalse(check(result, rows))
            self.assertEqual(result["ratio"] is None, a.mode == "press")
            self.assertGreater(np.ptp([r.tip_z_mm for r in rows]), 100)
            self.assertTrue(
                all(row.normal_N == getattr(row, a.finger + "_N") for row in rows)
            )

    def test_invalid_actions(self):
        for kw in [
            {"sample": "G"},
            {"finger": "hand"},
            {"mode": "grab"},
            {"force": 3},
            {"force": float("nan")},
        ]:
            with self.assertRaises(ValueError):
                Action(**kw)


if __name__ == "__main__":
    unittest.main()
