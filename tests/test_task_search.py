from unittest import TestCase

from arkrogue.tasks.plan import make_plan
from arkrogue.tasks.search import evaluate, instrument, rank


def plan(**options):
    raw = {"schema": "arkrogue-search-v1", **options.pop("raw", {})}
    return make_plan(
        raw,
        base={"delay": 34},
        allow=["delay", "return_t", "silver_delay"],
        seed=12345,
        goal="zero-loss",
        **options,
    )


def battle(frame, deaths=0):
    return dict(
        matched=True,
        normal=True,
        complete=True,
        win=False,
        end_frame=5200,
        permanent_loss=1,
        temporary_loss=1,
        operator_deaths=deaths,
        losses=[
            dict(frame=4510, delta_life=0, delta_temp=-1),
            dict(frame=frame, delta_life=-1, delta_temp=0),
            dict(frame=frame + 1, delta_life=1, delta_temp=0),
        ],
    )


def stage(frame, **kwargs):
    return plan(
        raw={
            "require": [dict(metric="permanent_loss", through_frame=frame, max=0)],
            **kwargs,
        }
    )


class SearchTests(TestCase):
    def test_discrete_grid_and_decimal_steps(self):
        pairs = [(136, 3.8), (136, 4.2), (132, 3.5)]
        p = plan(
            raw={"cases": [dict(return_t=x, silver_delay=y) for x, y in pairs]},
            vary=["delay=33..36"],
        )
        batch = next(p.batches())
        self.assertEqual(len(batch), 12)
        self.assertEqual(
            {(c["return_t"], c["silver_delay"]) for c in batch}, set(pairs)
        )
        self.assertEqual(
            [c["delay"] for c in next(plan(vary=["delay=0.1..0.3:0.1"]).batches())],
            [0.1, 0.2, 0.3],
        )
        self.assertEqual(plan(vary=["delay=1,1,2"]).size, 2)
        self.assertEqual(plan(sets=["delay=3"]).size, 1)

    def test_invalid_input_never_generates_candidates(self):
        for opts in [
            dict(raw={"score": "custom"}),
            dict(budget=0),
            dict(seeds="3,3"),
            dict(raw={"seeds": [3]}, seeds="4"),
            dict(vary=["x=1"]),
            dict(vary=["delay=1.2..1.3"]),
            dict(vary=["delay=1..0"]),
            dict(vary=["delay=NaN"]),
            dict(vary=["delay=1..3:0"]),
            dict(raw={"cases": [{"delay": 42}]}, sets=["delay=1"]),
            dict(raw={"vary": {"delay": [3, 4]}}, vary=["delay=1"]),
            dict(
                raw={
                    "order": [
                        {"metric": "win", "direction": "min", "through_frame": 10}
                    ]
                }
            ),
            dict(cutoff=42),
        ]:
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                plan(**opts)

    def test_budget_scales_with_distinct_seeds(self):
        for count in (1, 3, 5):
            self.assertEqual(
                plan(search=True, seeds=list(range(count))).budget, 12 * count
            )
        self.assertEqual(plan(search=True, budget=7).budget, 7)

    def test_inclusive_window_and_order(self):
        rows = [battle(4882, 3), battle(4984, 2), battle(4905, 5)]
        p = stage(4900, order=[dict(metric="operator_deaths", direction="min")])
        self.assertEqual([evaluate(p, f) for f in rows], [False, True, True])
        self.assertLess(rank(p, [rows[1]]), rank(p, [rows[2]]))
        p = stage(5000)
        self.assertEqual([evaluate(p, f) for f in rows], [False] * 3)
        self.assertEqual(min(rows, key=lambda f: rank(p, [f])), rows[1])
        self.assertFalse(evaluate(stage(4984), rows[1]))
        self.assertTrue(evaluate(stage(4983), rows[1]))

    def test_unknown_seed_or_metric_does_not_qualify(self):
        p = stage(4900, seeds=[1, 2])
        f = battle(4984)
        for field in (
            "complete",
            "matched",
            "normal",
            "losses",
            "permanent_loss",
            "end_frame",
        ):
            self.assertIsNone(evaluate(p, dict(f, **{field: None})))
        self.assertIsNone(rank(p, [f]))
        self.assertIsNone(rank(p, [dict(f, seed=1)] * 2))
        self.assertNotEqual(rank(p, [f, battle(4882)])[0], 0)
        self.assertIsNone(rank(p, [f, dict(f, matched=False)]))

    def test_aborted_evidence_never_proves_full_victory(self):
        p = stage(4900)
        f = dict(
            battle(4882),
            normal=False,
            win=None,
            end_frame=4882,
            aborted={"reason": "arkr:permanent_loss:4900"},
        )
        self.assertFalse(evaluate(p, f))
        self.assertIsNone(evaluate(plan(), f))
        self.assertIsNone(evaluate(p, dict(f, aborted={"reason": "strategy"})))
        script = "function main() end"
        self.assertIn("arkr:permanent_loss:4900", instrument(p, script))
        full = stage(4900, order=[dict(metric="operator_deaths", direction="min")])
        self.assertEqual(instrument(full, script), script)

    def test_bounded_exploration_and_no_improvement(self):
        p = plan(search=True, vary=["delay=0..1000000000"])
        batches = p.batches()
        rough = next(batches)
        self.assertEqual(len(rough), 6)
        self.assertEqual(rough[0]["delay"], 34)
        groups = [[battle(4882)] for _ in rough]
        local = batches.send(groups)
        self.assertIn({"delay": 35}, local)
        self.assertFalse(any(x in rough for x in local))
        with self.assertRaises(StopIteration) as exc:
            batches.send([[battle(4882)] for _ in local])
        self.assertEqual(exc.exception.value, "no_improvement")
