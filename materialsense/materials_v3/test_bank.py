"""Protocol regressions for MaterialSense. Uses the saved boards and real MuJoCo receipts."""

import json
import math
import unittest
from collections import Counter, defaultdict

from . import bank, core, probe


def start(case, level="L1", arm="VMT", guess="?"):
    ep = core.Episode(case, level, arm)
    ep.step("prior", {"answer": guess, "confidence": 0.5})
    return ep


def action(ep, key):
    tool, args = probe.encode(ep.card, key, ep.level, ep.command)
    args.update(guess="?", confidence=0.5, intent="对照检测")
    return tool, args


def finish(ep, answer):
    ep.step("submit", {"answer": answer, "confidence": 0.8})
    return ep.assess()


class BankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = list(bank.make().values())

    def case(self, block, answer, mass=None, pitch=None):
        for c in self.cases:
            if c["block"] != block or c["truth"] != answer:
                continue
            obj = c["plant"]["objects"]["A"]
            if mass in (None, obj["m"]) and pitch in (None, obj["p"]):
                return c
        self.fail((block, answer, mass, pitch))

    def test_opening_has_no_twin_or_sensor_label(self):
        # Include the actual image, instruction and complete tool schemas in equality.
        # D8 has unequal answer frequencies. Each physical configuration is equiprobable.
        for split in ("dev", "transfer"):
            groups = defaultdict(list)
            for c in bank.make(split).values():
                groups[c["block"]].append(c)
            self.assertEqual(len(groups), 10)
            for block, twins in groups.items():
                answers = Counter(c["truth"] for c in twins)
                self.assertGreater(len(answers), 1)
                self.assertEqual(
                    answers, Counter(r["answer"] for r in twins[0]["card"]["rows"])
                )
                for level in bank.LEVELS:
                    with self.subTest(split=split, block=block, level=level):
                        seen = {}
                        for c in twins:
                            for arm in bank.ARMS:
                                pub = core.Episode(c, level, arm, split).opening()
                                self.assertEqual(
                                    set(pub), {"instruction", "card", "tools", "image"}
                                )
                                budget = c["card"]["budget"] + int(
                                    arm in ("REC", "DROP")
                                )
                                self.assertEqual(pub["card"]["budget"], budget)
                                sig = bank.digest(pub)
                                self.assertEqual(sig, seen.setdefault(budget, sig))
                        self.assertEqual(len(seen), 2)

    def test_masked_physical_twins_have_identical_public_transcripts(self):
        # V twins differ in all three attributes. VM twins share only the mass.
        low = self.case("D8", "N")
        for arm, mass in (("V", 260), ("VM", 140)):
            other = self.case("D8", "P", mass, 10)
            for level in bank.LEVELS:
                with self.subTest(arm=arm, level=level):
                    transcripts, physical = [], []
                    for c in (low, other):
                        ep = start(c, level, arm)
                        replies = [ep.step(*action(ep, k)) for k in ("AC", "AT", "AM")]
                        self.assertEqual(
                            [r["status"] for r in replies],
                            [
                                "masked",
                                "masked",
                                "measured" if arm == "VM" else "masked",
                            ],
                        )
                        for r in replies:
                            allowed = {"site", "mode", "status", "remaining"}
                            if level == "L3":
                                allowed.add("command")
                            if r["status"] == "measured":
                                allowed.add("mass_g")
                                self.assertAlmostEqual(r["mass_g"], mass, delta=0.5)
                            self.assertEqual(set(r), allowed)
                        transcripts.append([*replies, ep.step("observe", {})])
                        physical.append(
                            [s["raw_receipt_hash"] for s in ep.events if s["charge"]]
                        )
                        self.assertEqual(len(ep.rows), 4 if arm == "VM" else 8)
                    self.assertNotEqual(*physical)
                    self.assertEqual(*transcripts)

    def test_correct_guess_is_not_certification(self):
        c = self.case("D31", "W")
        guessed = finish(start(c, guess="L"), "W")
        self.assertEqual(
            (
                guessed["prior_correct"],
                guessed["strict"],
                guessed["evidence"],
                guessed["certified"],
                guessed["touches"],
            ),
            (0, 1, 0, 0, 0),
        )
        self.assertAlmostEqual(guessed["brier"], 0.04)
        ep = start(c)
        ep.step(*action(ep, "AM"))
        wrong = finish(ep, "L")
        self.assertEqual(
            (wrong["strict"], wrong["evidence"], wrong["certified"]), (0, 1, 0)
        )
        self.assertAlmostEqual(wrong["brier"], 0.64)
        ep = start(c)
        ep.step(*action(ep, "AM"))
        self.assertEqual(finish(ep, " w ")["semantic"], 1)
        self.assertEqual(ep.assess()["exact"], 0)

    def test_summary_separates_chance_and_certified_answers(self):
        # Both D31 twins have exactly the same public card. One fixed guess must
        # be correct, but the blinded arm has no evidence to distinguish the two.
        rows = [
            probe.one(("dev", self.case("D31", answer), "L1", arm, "adaptive"))
            for answer in ("L", "W")
            for arm in ("V", "VMT")
        ]
        self.assertEqual(len({r["protocol"] for r in rows}), 1)
        summary = {
            r["arm"]: (r["n"], r["strict"], r["certified"])
            for r in probe.summary(rows)
            if r["domain"] == "D3"
        }
        self.assertEqual(summary, {"V": (2, 1, 0), "VMT": (2, 2, 2)})

    def test_d8_stop_when_route_decided_before_profile_is_known(self):
        for answer, count, remaining in (
            ("P", 1, 4),
            ("R", 2, 2),
            ("N", 3, 1),
            ("B", 3, 1),
        ):
            with self.subTest(route=answer):
                ep = start(self.case("D8", answer))
                for key in ("AC", "AM", "AT"):
                    guess, p = probe.select(ep.rows)
                    if p == 1:
                        break
                    ep.step(*action(ep, key))
                guess, p = probe.select(ep.rows)
                self.assertEqual((guess, p, len(ep.rows)), (answer, 1, remaining))
                score = finish(ep, guess)
                self.assertEqual(
                    (
                        score["certified"],
                        score["touches"],
                        score["first_decisive"],
                        score["extra_after_proof"],
                    ),
                    (1, count, count, 0),
                )
                self.assertAlmostEqual(score["bits"], 1.75)
                self.assertAlmostEqual(
                    sum(s["gain_bits"] for s in ep.events), score["bits"]
                )

    def test_d8_attribute_baseline_and_redundant_action(self):
        c = self.case("D8", "P")
        row = probe.one(("dev", c, "L1", "VMT", "adaptive"))
        self.assertEqual((row["touches"], row["certified"]), (2, 1))
        goal = probe.one(("dev", c, "L1", "VMT", "goal"))
        self.assertEqual((goal["touches"], goal["certified"]), (1, 1))
        self.assertEqual(goal["protocol"], row["protocol"])
        ep = start(c)
        ep.step(*action(ep, "AC"))
        ep.step(*action(ep, "AM"))
        score = finish(ep, "P")
        self.assertEqual((score["certified"], score["extra_after_proof"]), (1, 1))
        self.assertEqual(ep.events[-2]["gain_bits"], 0)

    def test_d6_aliases_count_once_and_require_the_whole_answer(self):
        c = next(c for c in self.cases if c["block"] == "D6" and "+" in c["truth"])
        ep = start(c)
        self.assertEqual(core.entropy(ep.rows), 2)
        for key in ("AC", "AM", "AT"):
            ep.step(*action(ep, key))
        score = finish(ep, c["truth"].split("+")[0])
        self.assertEqual(
            (score["evidence"], score["exact"], score["certified"]), (1, 0, 0)
        )

    def test_over_budget_is_not_a_free_retry(self):
        ep = start(self.case("D1", "WH"))
        for key in ("AC", "AM"):
            ep.step(*action(ep, key))
        self.assertEqual(ep.step(*action(ep, "AM"))["status"], "over_budget")
        score = finish(ep, "WH")
        self.assertEqual(
            (
                score["touches"],
                score["legal"],
                score["evidence"],
                score["strict"],
                score["certified"],
            ),
            (2, 0, 1, 0, 0),
        )

    def test_matched_loss_recovery_and_summary(self):
        c = self.case("D1", "LH")
        clean, retry, skip = [
            probe.one(("dev", c, "L1", arm, policy))
            for arm, policy in (
                ("REC", "adaptive"),
                ("DROP", "adaptive"),
                ("DROP", "skip"),
            )
        ]
        self.assertEqual(len({r["protocol"] for r in (clean, retry, skip)}), 1)
        self.assertEqual(
            (clean["certified"], clean["touches"], clean["dropped"]), (1, 2, 0)
        )
        self.assertEqual(
            (
                retry["certified"],
                retry["touches"],
                retry["unavailable"],
                retry["recover_delay"],
            ),
            (1, 3, 1, 1),
        )
        loss = retry["events"][1]
        self.assertEqual(
            (loss["reply"]["status"], loss["gain_bits"], loss["charge"]),
            ("unavailable", 0, 1),
        )
        self.assertEqual(set(loss["reply"]), {"status", "site", "mode", "remaining"})
        self.assertEqual((skip["certified"], skip["recover_delay"]), (0, None))
        rows = probe.summary([clean, retry, skip])
        self.assertEqual(len(rows), 6)
        self.assertEqual(sum(r["recovered"] for r in rows if r["domain"] == "D1"), 1)

    def test_safety_stop_remains_visible_but_disqualifies_answer(self):
        ep = start(self.case("D1", "LH"), "L3", "V")
        tool, args = action(ep, "AC")
        args["path"][2][2] = -14.9
        self.assertEqual(ep.step(tool, args)["status"], "safety_stop")
        result = finish(ep, "LH")
        self.assertEqual(
            (result["exact"], result["safe"], result["strict"], result["certified"]),
            (1, 0, 0, 0),
        )

    def test_invalid_api_inputs_are_auditable_and_never_move_arm(self):
        ep = core.Episode(self.case("D1", "WH"), "L3")
        for name, args in (
            ([], {}),
            ("unknown", {}),
            ("prior", None),
            ("observe", {}),
            ("prior", {"answer": "WH", "confidence": math.nan}),
            ("prior", {"answer": "WH", "confidence": True}),
        ):
            with self.subTest(name=name, args=args):
                self.assertEqual(ep.step(name, args)["status"], "invalid")
        self.assertIsNone(ep.prior)
        prior = {"answer": "WH", "confidence": 0.6}
        self.assertEqual(ep.step("prior", prior)["status"], "recorded")
        self.assertEqual(ep.step("prior", prior)["status"], "invalid")
        for bad in (math.nan, math.inf, -math.inf):
            tool, args = action(ep, "AC")
            args["path"][0][0] = bad
            self.assertEqual(ep.step(tool, args)["status"], "invalid")
        self.assertIsNone(ep.rig)
        self.assertEqual(ep.left, ep.card["budget"])
        self.assertEqual(finish(ep, "WH")["strict"], 0)
        json.dumps(ep.events, allow_nan=False)

    def test_cannot_reopen_or_read_unfinished_result(self):
        ep = start(self.case("D1", "WS"))
        with self.assertRaises(RuntimeError):
            ep.assess()
        opening = ep.opening()
        opening["card"]["rows"].clear()
        self.assertEqual(len(ep.rows), 4)
        score = finish(ep, "WS")
        self.assertEqual(
            ep.step("submit", {"answer": "LH", "confidence": 1})["status"], "closed"
        )
        self.assertEqual(ep.assess(), score)
        ep = start(self.case("D1", "WS"), guess="WS")
        for _ in range(13):
            ep.step("observe", {})
        score = ep.assess()
        self.assertEqual(
            (score["strict"], score["calls"], score["touches"], score["brier"]),
            (0, 14, 0, None),
        )


if __name__ == "__main__":
    unittest.main()
