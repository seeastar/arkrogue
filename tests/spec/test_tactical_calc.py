import unittest

from arkrogue.spec.calc import (
    attack_interval,
    hit_damage,
    dps_summary,
    survival_check,
    redeploy_cost,
    simulate_cost_timeline,
    skill_windows,
)


class TacticalCalcTests(unittest.TestCase):
    def test_attack_and_damage(self):
        self.assertEqual(attack_interval(1, 80, interval_add=0.2, aspd_add=20), 1.2)
        self.assertEqual(attack_interval(0.01), 0.067)
        self.assertEqual(hit_damage(100, damage_type="arts", target_res=100), 5)
        self.assertEqual(
            hit_damage(
                100,
                damage_type="arts",
                target_res=80,
                res_ignore=20,
                res_ignore_pct=0.5,
            ),
            70,
        )
        self.assertEqual(hit_damage(100, damage_type="true", target_def=500), 100)
        damage = dps_summary(100, 1.5, hits=3, window=5, target_hp=40, target_def=200)
        self.assertEqual(
            (
                damage["damage_per_hit"],
                damage["dps"],
                damage["attacks"],
                damage["total_damage"],
                damage["ttk"],
            ),
            (5, 10, 3, 45, 4.5),
        )

    def test_survival(self):
        enemy = {"damage_per_hit": 300, "interval": 2}
        heal = {"heal_per_hit": 200, "interval": 2}
        self.assertTrue(survival_check(300, [enemy])["one_shot"])
        single = survival_check(1000, [enemy], heals=[heal], duration=20)
        self.assertEqual(single["survive_seconds"], 20)
        self.assertFalse(single["survives"])
        double = survival_check(1000, [enemy], heals=[heal, heal], duration=20)
        self.assertTrue(double["stable"] and double["survives"])
        volley = survival_check(550, [enemy, enemy], heals=[heal] * 4, duration=1)
        self.assertTrue(volley["lethal_volley"])
        self.assertFalse(volley["survives"])

    def test_deployment(self):
        self.assertEqual([redeploy_cost(5, n) for n in (1, 2, 3, 4)], [5, 7, 10, 10])
        deploy = dict(type="deploy", id="a", cost=5)
        retreat = dict(type="retreat", id="a")
        plan = simulate_cost_timeline(
            3,
            1.25,
            [deploy, retreat, deploy, retreat, dict(type="gain", amount=200), deploy],
            character_limit=1,
        )
        self.assertTrue(plan["feasible"])
        a, b, c, _, gain, d = plan["events"]
        self.assertEqual(
            (a["at"], a["frame"], b["refund"], c["at"], gain["balance"], d["paid"]),
            (2.5, 75, 2, 8.75, 99, 10),
        )
        blocked = simulate_cost_timeline(
            3,
            1,
            [dict(deploy, at=0.5), deploy, dict(deploy, id="b")],
            character_limit=1,
        )
        self.assertFalse(blocked["feasible"])
        first, second, third = blocked["events"]
        self.assertEqual(
            (first["shortfall"], first["wait_frames"], second["at"], third["reason"]),
            (2, 45, 2, "character_limit"),
        )

    def test_skill_cycles(self):
        plan = skill_windows(
            2, 5, 10, 3, horizon=25, wave_windows=[(5, 8), (10, 12), (20, 21)]
        )
        self.assertEqual([w["ready_at"] for w in plan["windows"]], [7, 20])
        self.assertEqual(plan["windows"][0]["next_ready_frame"], 600)
        first, gap, last = plan["waves"]
        self.assertTrue(first["overlaps"])
        self.assertFalse(gap["overlaps"])
        self.assertEqual(gap["wait_seconds"], 10)
        self.assertTrue(last["active_at_start"])
        attack = skill_windows(0, 1, 3, 0, sp_type="attack", attack_interval_sec=1.25)
        self.assertTrue(attack["lower_bound"])
        self.assertEqual(attack["windows"][0]["ready_frame"], 75)
        self.assertFalse(skill_windows(0, 0, 3, 0, sp_type="taken_damage")["windows"])
        infinite = skill_windows(
            5, 0, 10, -1, horizon=40, wave_windows=[(10, 12), (14, 16), (30, 35)]
        )
        self.assertEqual(len(infinite["windows"]), 1)
        self.assertIsNone(infinite["windows"][0]["active_end"])
        self.assertEqual(
            [
                (w["active_at_start"], w["overlaps"], w["wait_seconds"])
                for w in infinite["waves"]
            ],
            [(False, False, 5), (False, True, 1), (True, True, 0)],
        )
