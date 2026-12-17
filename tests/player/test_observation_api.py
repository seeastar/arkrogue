import unittest

from arkrogue.core.errors import DomainError
from arkrogue.player.observe import ObserverClient


class ObservationClientTests(unittest.TestCase):
    def test_units_uses_versioned_read_only_request(self):
        requests = []
        response = {
            "schema": "arkrogue-observation-v1",
            "api": {"major": 1, "minor": 0},
            "pid": 1234,
            "stream_id": "1234-5678",
            "kind": "units",
            "session": 4,
            "frame": 100,
            "collection": "character",
            "offset": 0,
            "total": 1,
            "next_offset": None,
            "units": [
                {
                    "instance_uid": 1,
                    "id": "char_001",
                    "collection": "character",
                    "hp": 100,
                    "max_hp": 100,
                    "attributes": {"attack": 200},
                    "baseline_attributes": {"attack": 180},
                    "effects_available": False,
                    "effects": [],
                }
            ],
        }

        def transport(pipe, request):
            requests.append((pipe, request))
            if request.endswith(" detail\n"):
                return {
                    "schema": response["schema"],
                    "api": response["api"],
                    "pid": response["pid"],
                    "stream_id": response["stream_id"],
                    "kind": "error",
                    "code": "invalid_request",
                }
            return response

        client = ObserverClient(1234, transport=transport)
        result = client.units("character")
        self.assertEqual(result["units"][0]["attributes"]["attack"], 200)
        client.units("character")
        self.assertEqual(
            [request for _, request in requests],
            [
                "units character 0 detail\n",
                "units character 0\n",
                "units character 0\n",
            ],
        )
        requests.clear()
        response["units"][0]["attack_range_tiles"] = [{"row": 2, "col": 3}]

        def current_player(pipe, request):
            requests.append((pipe, request))
            return response

        current = ObserverClient(1234, transport=current_player)
        unit = current.units("character")["units"][0]
        self.assertEqual(unit["attack_range_tiles"], [{"row": 2, "col": 3}])
        self.assertEqual(requests[0][1], "units character 0 detail\n")

    def test_devices_and_cards_validate_distinct_pages(self):
        response = {
            "schema": "arkrogue-observation-v1",
            "api": {"major": 1, "minor": 0},
            "pid": 1234,
            "stream_id": "1234-5678",
            "kind": "devices",
            "session": 4,
            "frame": 100,
            "offset": 1,
            "total": 2,
            "next_offset": None,
            "devices": [
                {
                    "instance_uid": 47,
                    "kind": "tile",
                    "id": "tile_start",
                    "row": 1,
                    "col": 4,
                    "trigger_count": 1,
                }
            ],
        }
        requests = []
        client = ObserverClient(
            1234, transport=lambda _, message: requests.append(message) or response
        )
        self.assertEqual(client.devices(1)["devices"][0]["trigger_count"], 1)
        response["devices"] = [
            {
                "instance_uid": 42,
                "kind": "trap",
                "collection": "enemy",
                "id": "trap_037_airsup",
                "row": 5,
                "col": 8,
                "predefined": True,
                "interactable": False,
                "active": False,
                "sp": 0,
                "charge": 0,
                "cooldown": None,
            }
        ]
        self.assertEqual(client.devices()["devices"][0]["collection"], "enemy")
        response["kind"] = "cards"
        with self.assertRaises(DomainError):
            client.cards(1)
        response["cards"] = response.pop("devices")
        with self.assertRaises(DomainError):
            client.cards(1)
        self.assertEqual(
            requests, ["devices 1\n", "devices 0\n", "cards 1\n", "cards 1\n"]
        )

    def test_enemy_collection_trap_and_token_owner_validate(self):
        response = {
            "schema": "arkrogue-observation-v1",
            "api": {"major": 1, "minor": 0},
            "pid": 1234,
            "stream_id": "1234-5678",
            "kind": "units",
            "session": 4,
            "frame": 100,
            "collection": "enemy",
            "offset": 0,
            "total": 1,
            "next_offset": None,
            "units": [
                {
                    "instance_uid": 42,
                    "id": "trap_037_airsup",
                    "collection": "enemy",
                    "kind": "trap",
                    "hp": 100,
                    "max_hp": 100,
                    "row": 5,
                    "col": 8,
                    "owner_uid": None,
                    "owner_card_uid": None,
                    "attributes": {"max_hp": 100},
                    "baseline_attributes": {"max_hp": None},
                    "effects_available": False,
                    "effects": [],
                }
            ],
        }
        client = ObserverClient(1234, transport=lambda _pipe, _request: response)
        unit = client.units("enemy")["units"][0]
        self.assertEqual((unit["kind"], unit["row"], unit["col"]), ("trap", 5, 8))

    def test_waves_returns_group_schedule(self):
        response = {
            "schema": "arkrogue-observation-v1",
            "api": {"major": 1, "minor": 0},
            "pid": 1234,
            "stream_id": "1234-5678",
            "kind": "waves",
            "session": 4,
            "frame": 100,
            "elapsed_seconds": 12.5,
            "active_wave": 0,
            "wave_count": 2,
            "waves": [
                {
                    "index": 0,
                    "groups": [
                        {
                            "group": 0,
                            "offset_seconds": 3.0,
                            "enemy_id": "enemy_001",
                            "enemy_name": "测试敌人",
                            "count": 2,
                            "spawned": 1,
                            "random": False,
                        }
                    ],
                }
            ],
        }
        client = ObserverClient(1234, transport=lambda _pipe, _request: response)
        result = client.waves()
        self.assertEqual(result["waves"][0]["groups"][0]["spawned"], 1)

    def test_events_uses_cursor_request(self):
        requests = []
        response = {
            "schema": "arkrogue-observation-v1",
            "api": {"major": 1, "minor": 0},
            "pid": 1234,
            "stream_id": "1234-5678",
            "kind": "events",
            "oldest_sequence": 1,
            "latest_sequence": 2,
            "gap": False,
            "events": [
                {
                    "sequence": 2,
                    "session": 1,
                    "frame": 60,
                    "event": "wave_started",
                    "wave": 0,
                }
            ],
            "next_cursor": 2,
        }
        client = ObserverClient(
            1234, transport=lambda _pipe, request: requests.append(request) or response
        )
        self.assertEqual(client.events(1)["next_cursor"], 2)
        self.assertEqual(requests[0], "events 1\n")

    def test_rejects_pid_mismatch(self):
        response = {
            "schema": "arkrogue-observation-v1",
            "api": {"major": 1, "minor": 0},
            "pid": 9999,
            "stream_id": "9999-5678",
            "kind": "waves",
            "session": 4,
            "frame": 100,
            "elapsed_seconds": 12.5,
            "active_wave": None,
            "wave_count": 0,
            "waves": [],
        }
        client = ObserverClient(1234, transport=lambda _pipe, _request: response)
        with self.assertRaisesRegex(RuntimeError, "pid_mismatch"):
            client.waves()

    def test_units_accepts_extended_skill_semantics_fields(self):
        response = {
            "schema": "arkrogue-observation-v1",
            "api": {"major": 1, "minor": 0},
            "pid": 1234,
            "stream_id": "1234-5678",
            "kind": "units",
            "session": 1,
            "frame": 120,
            "collection": "character",
            "offset": 0,
            "total": 1,
            "units": [
                {
                    "instance_uid": 18,
                    "id": "char_1035_wisdel",
                    "collection": "character",
                    "hp": 1600,
                    "max_hp": 1600,
                    "attributes": {},
                    "baseline_attributes": {},
                    "effects_available": False,
                    "effects": [],
                    "skill_active": True,
                    "can_trigger_skill": False,
                    "can_retrigger_skill": True,
                    "can_manual_stop": True,
                    "skill_remaining_progress": 0.5,
                    "skill_trigger_count": 1,
                    "skill_is_used_up": False,
                    "skill_is_ammo": True,
                    "skill_ammo": 4,
                    "skill_max_ammo": 6,
                    "skill_is_overload": False,
                    "skill_is_overloaded": False,
                    "skill_overload_ratio": None,
                    "skill_overload_remaining_progress": None,
                    "skill_has_chant": False,
                    "skill_in_chant": False,
                    "skill_chant_progress": None,
                    "skill_toggled": None,
                }
            ],
            "next_offset": None,
        }
        client = ObserverClient(1234, transport=lambda _pipe, _request: response)
        unit = client.units("character")["units"][0]
        self.assertTrue(unit["skill_is_ammo"])
        self.assertEqual((unit["skill_ammo"], unit["skill_max_ammo"]), (4, 6))
        self.assertTrue(unit["can_manual_stop"])


if __name__ == "__main__":
    unittest.main()
