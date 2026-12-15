import copy
import unittest

import character_detail


def fixture():
    skill = {key: 0 for key in character_detail.SKILL_INTS | character_detail.SKILL_NUMBERS}
    skill.update({"em_cnatname": "skill", "em_cnatinst": "effect"})
    special = {key: 0 for key in character_detail.SPECIAL_INTS}
    special.update({"em_spatname": "special", "em_spatinst": "effect"})
    status = {
        "em_spat": special, "has_description": True,
        **{key: copy.deepcopy(skill) for key in ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")},
    }
    return {5: {"status": status, "description": {"name": "name", "description": "detail"}}}


class CharacterDetailTests(unittest.TestCase):
    def test_exact_responses_and_independent_copies(self):
        catalog = fixture()
        payload = {"em_id": 5, "session_id": "s", "user_id": "u", "device_id": "d"}
        status = character_detail.status(payload, catalog)
        self.assertEqual(status, catalog[5]["status"])
        self.assertEqual(character_detail.description(payload, catalog), catalog[5]["description"])
        status["em_cnat"]["em_cnatname"] = "changed"
        self.assertEqual(catalog[5]["status"]["em_cnat"]["em_cnatname"], "skill")

    def test_missing_and_invalid_ids_are_not_successes(self):
        for value in (None, True, 5.0, "5", 2 ** 31):
            with self.subTest(value=value), self.assertRaises(ValueError):
                character_detail.status({"em_id": value}, fixture())
        with self.assertRaises(LookupError):
            character_detail.status({"em_id": 9}, fixture())
        with self.assertRaises(LookupError):
            character_detail.description({"em_id": 5}, {5: {"status": fixture()[5]["status"]}})
        with self.assertRaises(ValueError):
            character_detail.status({"chara_id": 5}, fixture())

    def test_partial_or_blank_detail_never_returns_success(self):
        for change in ("missing_special", "missing_skill", "blank_name", "nonfinite", "bad_flag"):
            catalog = fixture()
            status = catalog[5]["status"]
            if change == "missing_special":
                del status["em_spat"]
            elif change == "missing_skill":
                status["em_cnat2"] = None
            elif change == "blank_name":
                status["em_cnat"]["em_cnatname"] = " "
            elif change == "nonfinite":
                status["em_cnat"]["em_cnat_red"] = float("nan")
            else:
                status["has_description"] = 1
            with self.subTest(change=change), self.assertRaises(ValueError):
                character_detail.status({"em_id": 5}, catalog)
        for value in ("", "  ", None):
            catalog = fixture()
            catalog[5]["description"]["description"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                character_detail.description({"em_id": 5}, catalog)


if __name__ == "__main__":
    unittest.main()
