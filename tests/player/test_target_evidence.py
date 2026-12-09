"""Synthetic business evidence only; no claim about the private game runtime."""

import unittest

from arkrogue.core.errors import DomainError
from arkrogue.player.observe import ObservationError, ObserverClient


def header(kind):
    return {
        "schema": "arkrogue-observation-v1",
        "api": {"major": 1, "minor": 1},
        "pid": 42,
        "stream_id": "synthetic",
        "kind": kind,
    }


def trace(*history, direct=False, gap=False, evicted=False):
    return {
        **header("target_evidence"),
        "collection": "enemy",
        "instance_uid": 5,
        "session": 3,
        "start_frame": 0,
        "last_sampled_frame": 12,
        "coverage_gap": gap,
        "history_evicted": evicted,
        "evidence_coverage": {
            "settled_hits": direct,
            "death_causes": direct,
            "confirmed_leaks": False,
            "effect_lifetimes": False,
        },
        "history": list(history),
    }


def hit(seq, source, loss, remaining, *, absorbed=0, kind=None, frame=10):
    return {
        "event": "damage_settled",
        "sequence": seq,
        "evidence": "direct",
        "frame": frame,
        "source_uid": source,
        "target_uid": 5,
        "hp_loss": loss,
        "remaining_hp": remaining,
        "shield_absorbed": absorbed,
        "damage_type": kind,
    }


def died(seq, link, cause="damage"):
    return {
        "event": "unit_died",
        "sequence": seq,
        "evidence": "direct",
        "frame": 11,
        "target_uid": 5,
        "damage_sequence": link,
        "cause": cause,
    }


def read(payload):
    client = ObserverClient(42, transport=lambda _p, _q: payload)
    return client.evidence("enemy", 5)["attribution"]


def units(frame, *, session=3, offset=0, next_offset=None, total=2, group="enemy"):
    return {
        **header("units"),
        "session": session,
        "frame": frame,
        "collection": group,
        "offset": offset,
        "next_offset": next_offset,
        "total": total,
        "units": [],
    }


class TargetEvidenceTests(unittest.TestCase):
    def test_fully_absorbed_is_not_hp_loss_or_death(self):
        page = trace(hit(1, 8, 0, 20, absorbed=50), direct=True)
        self.assertEqual(read(page)["settled_hits"][0]["hp_loss"], 0)
        self.assertIsNone(read(page)["last_confirmed_death"])
        with self.assertRaisesRegex(ObservationError, "invalid_target_history"):
            read(trace(hit(1, 8, 0, 20, absorbed=50), died(2, 1), direct=True))

    def test_same_frame_sources_are_not_joined_and_dot_uses_explicit_death_link(self):
        page = trace(
            hit(1, 42, 4, 3), hit(2, 7, 3, 0, kind="ongoing"), died(3, 2), direct=True
        )
        out = read(page)
        self.assertEqual([x["source_uid"] for x in out["settled_hits"]], [42, 7])
        self.assertEqual(out["last_confirmed_death"]["damage_sequence"], 2)
        self.assertEqual(out["last_confirmed_death"]["source_uid"], 7)
        page["history"][2]["damage_sequence"] = None
        self.assertIsNone(read(page)["last_confirmed_death"]["source_uid"])

    def test_eviction_or_missing_link_never_promotes_nearest_hit(self):
        page = trace(hit(5, 7, 2, 1), died(6, 3), direct=True, evicted=True)
        loss = read(page)["last_confirmed_death"]
        self.assertTrue(loss["evidence_missing"])
        self.assertIsNone(loss["source_uid"])
        with self.assertRaisesRegex(ObservationError, "invalid_target_history"):
            read(trace(hit(1, 7, 2, 1), died(2, 4), direct=True))

    def test_hp_delta_and_disappearance_are_not_settlements(self):
        page = trace(
            {
                "event": "hp_changed",
                "sequence": 1,
                "from_frame": 0,
                "frame": 4,
                "evidence": "interval",
                "before_hp": 20,
                "after_hp": 0,
            },
            {
                "event": "unit_left_collection",
                "sequence": 2,
                "from_frame": 4,
                "frame": 7,
                "evidence": "interval",
                "cause": "unknown",
            },
            gap=True,
        )
        out = read(page)
        self.assertIsNone(out["settled_hits"])
        self.assertIsNone(out["last_confirmed_death"])
        self.assertTrue(out["window_incomplete"])
        with self.assertRaisesRegex(ObservationError, "invalid_target_history"):
            read(trace(hit(1, 3, 20, 0)))  # source is explicitly unavailable
        page["history"][0]["evidence"] = "direct"
        with self.assertRaises(DomainError):
            read(page)

    def test_scoped_uid_target_range_and_sequence_are_checked(self):
        page = trace(hit(1, 7, 1, 0), direct=True)
        page["history"][0]["target_uid"] = 123
        with self.assertRaisesRegex(ObservationError, "invalid_target_history"):
            read(page)
        with self.assertRaisesRegex(ObservationError, "invalid_target_history"):
            read(trace(hit(2, 7, 1, 0), direct=True))
        with self.assertRaisesRegex(ObservationError, "invalid_target_history"):
            read(trace(hit(1, 7, 1, 0, frame=50), direct=True))

    def test_unavailable_target_does_not_arm_or_make_up_unit(self):
        calls = []

        def transport(_pipe, request):
            calls.append(request)
            return {**header("error"), "code": "target_not_present"}

        client = ObserverClient(42, transport=transport)
        with self.assertRaisesRegex(ObservationError, "target_not_present"):
            client.track("enemy", 5)
        self.assertEqual(calls, ["track enemy 5\n"])
        client = ObserverClient(
            42, transport=lambda _p, _q: {**units(8, total=0), "lookup_uid": 5}
        )
        self.assertEqual(client.unit("enemy", 5)["units"], [])
        for bad in (True, -1, 2**32):
            with self.assertRaises(ValueError):
                client.track("enemy", bad)

    def test_pages_from_different_frames_sessions_or_captures_cannot_mix(self):
        for number, session, capture in ((10, 4, 2), (11, 3, 2), (10, 3, 3)):
            pages = iter(
                [
                    {**units(10, next_offset=1), "snapshot_id": 2},
                    {
                        **units(number, session=session, offset=1),
                        "snapshot_id": capture,
                    },
                ]
            )
            with self.assertRaisesRegex(ObservationError, "snapshot_changed"):
                ObserverClient(42, transport=lambda _p, _q: next(pages)).coherent_units(
                    "enemy"
                )

    def test_immutable_cursor_and_recent_capture_required_for_pagination(self):
        requests = []
        pages = iter(
            [
                {**units(10, next_offset=1), "snapshot_id": 5},
                {**units(10, offset=1), "snapshot_id": 5},
            ]
        )

        def send(_p, q):
            requests.append(q)
            return next(pages)

        self.assertEqual(ObserverClient(42, transport=send).coherent_units("enemy"), [])
        self.assertEqual(
            requests, ["capture-units enemy\n", "unit-snapshot enemy 5 1\n"]
        )
        replies = iter(
            [{**header("error"), "code": "invalid_request"}, units(10, next_offset=1)]
        )
        with self.assertRaisesRegex(ObservationError, "coherent_snapshot_unavailable"):
            ObserverClient(42, transport=lambda _p, _q: next(replies)).coherent_units(
                "enemy"
            )

    def test_full_sp_is_not_trigger_permission_or_effect_lifetime(self):
        base = {
            "id": "fixture",
            "instance_uid": 5,
            "collection": "character",
            "hp": 10,
            "max_hp": 10,
            "attributes": {},
            "baseline_attributes": {},
            "effects": [],
            "effects_available": False,
            "grid_pos": {"row": 0, "col": 1},
            "skill": {
                "id": "fixture_skill",
                "sp": 10,
                "max_sp": 10,
                "can_manual_trigger": False,
                "in_skill_state": True,
                "effect_active": None,
                "remaining_seconds": None,
                "target_uid": None,
            },
        }
        page = {
            **units(10, group="character", total=1),
            "lookup_uid": 5,
            "units": [base],
        }
        result = ObserverClient(42, transport=lambda _p, _q: page).unit("character", 5)[
            "units"
        ][0]
        self.assertFalse(result["skill"]["can_manual_trigger"])
        self.assertTrue(result["skill"]["in_skill_state"])
        self.assertIsNone(result["skill"]["effect_active"])

    def test_legacy_pagination_fallback_only_on_unknown_wire_verb(self):
        requests = []

        def transport(_pipe, request):
            requests.append(request)
            return (
                {**header("error"), "code": "invalid_request"}
                if request.startswith("unit-page")
                else units(1, total=0)
            )

        client = ObserverClient(42, transport=transport)
        self.assertEqual(client.units("enemy")["units"], [])
        self.assertEqual(requests, ["unit-page enemy 0\n", "units enemy 0\n"])
        client = ObserverClient(
            42,
            transport=lambda _p, _q: {**header("error"), "code": "battle_unavailable"},
        )
        with self.assertRaisesRegex(ObservationError, "battle_unavailable"):
            client.units("enemy")


if __name__ == "__main__":
    unittest.main()
