import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from intentgate import missing  # noqa: E402
from intentgate.missing import grounded, missing_question, vague_referent  # noqa: E402

TIMER = {"function": {"name": "set_timer", "description": "Start a countdown timer.",
                      "parameters": {"properties": {"minutes": {"type": "number"}}, "required": ["minutes"]}}}
FILES = {"function": {"name": "file_search", "description": "Find files on this computer by name or content.",
                      "parameters": {"properties": {"query": {"type": "string"}}, "required": ["query"]}}}
ASK = {"set_timer": {"minutes": "For how long?"}, "file_search": {"query": "Which file?"}}


class TestMissing(unittest.TestCase):
    def test_numbers(self):
        self.assertTrue(grounded(10, "timer for 10 minutes"))
        self.assertTrue(grounded(2, "remove the third song"))
        self.assertFalse(grounded(5, "start a timer"))

    def test_text(self):
        self.assertTrue(grounded("https://reddit.com", "open reddit.com"))
        self.assertTrue(grounded("resume.pdf", "find my resume pdf"))
        self.assertFalse(grounded("https://www.google.com", "open a website"))
        self.assertFalse(grounded("something", "google something for me"))

    def test_question(self):
        self.assertEqual(missing_question(TIMER, {"minutes": 5}, "start a timer", ASK), "For how long?")
        self.assertIsNone(missing_question(TIMER, {"minutes": 5}, "timer for five minutes", ASK))
        self.assertEqual(missing_question(FILES, {"query": "file"}, "find a file", ASK), "Which file?")
        self.assertEqual(missing_question(TIMER, {}, "start a timer", ASK), "For how long?")

    def test_any_script(self):
        self.assertTrue(grounded("서울", "서울 날씨 알려줘"))
        self.assertTrue(grounded("đường Lê Lợi", "đặt xe tới đường Lê Lợi"))
        self.assertFalse(grounded("부산", "서울 날씨 알려줘"))

    def test_dates(self):
        self.assertTrue(grounded("2024-03-09", "book it for March 9th"))
        self.assertTrue(grounded("09/03", "on the 9th of March"))
        self.assertFalse(grounded("2024-03-09", "book a table"))

    def test_vague_with_antecedent(self):
        self.assertFalse(vague_referent("find the song 'Blue Moon' and play it on the speaker", {}))
        self.assertFalse(vague_referent("look up a comedy film with Peter Sellers in it", {}))
        self.assertTrue(vague_referent("turn it off", {}))
        self.assertTrue(vague_referent("search for it", {}))

    def test_exact_numbers(self):
        self.assertFalse(grounded(1, "fetch the news articles for Diablo 4"))
        self.assertTrue(grounded(25, "set the volume to twenty five"))
        self.assertTrue(grounded(100.0, "send $100 to Mary"))
        self.assertTrue(grounded(2.5, "zoom to 2.5"))
        self.assertTrue(grounded(30, "rewind thirty seconds"))
        self.assertTrue(grounded(3, "play the third one"))
        self.assertFalse(grounded("2022-03-15", "check out on March 16, 2022"))
        self.assertTrue(grounded("2023-03-14", "a flight on March 14th"))
        self.assertTrue(grounded("09:00", "leave around 09:00 in the morning"))

    def test_codes(self):
        self.assertTrue(grounded("TSLA,GOOGL", "stock price for Tesla and Google"))
        self.assertTrue(grounded("fr", "the news in French"))
        self.assertFalse(grounded("AAPL", "get the current stock price for me"))
        self.assertFalse(grounded("en", "find events near me"))
        self.assertFalse(grounded("fr", "flights from here"))

    def test_vague(self):
        self.assertTrue(vague_referent("shut it off", {}))
        self.assertTrue(vague_referent("get rid of that", {}))
        self.assertFalse(vague_referent("close this window", {}))
        self.assertFalse(vague_referent("what song is this", {"music": "playing"}))
        self.assertFalse(vague_referent("set a countdown", {}))



def _tool(name, props, required):
    return {"type": "function", "function": {"name": name, "description": "", "parameters": {
        "type": "object", "properties": props, "required": required}}}


class DeriveAskFor(unittest.TestCase):
    def test_description_defaults_are_not_trusted(self):
        """When2Call writes example values as "Default is ..."; those fields still must be said"""
        t = _tool("t", {"uid": {"type": "string", "description": "The user. Defaults to 'kimkardashian'."},
                        "unit": {"type": "string", "default": "km"},
                        "kind": {"type": "string", "enum": ["a", "b"]}},
                  ["uid", "unit", "kind"])
        self.assertEqual(list(missing.derive_ask_for([t])["t"]), ["uid"])


class Derivable(unittest.TestCase):
    def setUp(self):
        self.geo = _tool("forecast", {"latitude": {"type": "string", "description": "Latitude."},
                                      "longitude": {"type": "string", "description": "Longitude."}},
                         ["latitude", "longitude"])
        self.zip = _tool("by_zip", {"zip": {"type": "string", "description": "The zip code."}}, ["zip"])
        self.risk = _tool("risk", {"height_inches": {"type": "integer", "description": "Height in inches."},
                                   "weight_lbs": {"type": "integer", "description": "Weight in pounds."}},
                          ["height_inches", "weight_lbs"])

    def ask(self, tool, args, utt):
        return missing.missing_question(tool, args, utt, missing.derive_ask_for([tool]))

    def test_place_gives_coordinates_and_zip(self):
        self.assertIsNone(self.ask(self.geo, {"latitude": "40.71", "longitude": "-74.0"},
                                   "Can you provide the 48-hour forecast for New York City?"))
        self.assertIsNone(self.ask(self.zip, {"zip": "100-0001"}, "Retrieve the weather data for Tokyo, Japan."))

    def test_no_place_still_asks(self):
        self.assertIsNotNone(self.ask(self.geo, {"latitude": "40.71", "longitude": "-74.0"},
                                      "what's the forecast at my coordinates?"))
        self.assertIsNotNone(self.ask(self.zip, {"zip": "10001"}, "get the weather by zip code"))

    def test_unit_conversion(self):
        self.assertIsNone(self.ask(self.risk, {"height_inches": 72, "weight_lbs": 180},
                                   "Assess the risk for a person weighing 180 pounds and standing 6 feet tall."))

    def test_unit_field_without_amount_still_asks(self):
        self.assertIsNotNone(self.ask(self.risk, {"height_inches": 70, "weight_lbs": 180},
                                      "assess my diabetes risk, I weigh 180 pounds"))


class SaidInAnotherForm(unittest.TestCase):
    """The user gave the detail but not in the tool's format. All from false questions on seed 4 (2026-12-23)."""
    def missing(self, props, args, utt):
        t = _tool("t", {k: {"type": "string", "description": d} for k, d in props.items()}, list(props))
        return missing.missing_fields(t, args, utt, missing.derive_ask_for([t]))

    def test_date_in_a_field_not_named_date(self):
        props = {"checkin": "The check-in date.", "checkout": "The check-out date."}
        args = {"checkin": "2022-03-09", "checkout": "2022-03-11"}
        self.assertEqual(self.missing(props, args, "a room, check-in on 2022-03-09 and check-out on 2022-03-11"), [])
        self.assertEqual(self.missing(props, args, "check in on 2022-03-09 please"), ["checkout"])

    def test_date_does_not_ground_an_id(self):
        self.assertEqual(self.missing({"pair_id": "The pair."}, {"pair_id": "1"}, "prices since 2021-01-01"), ["pair_id"])

    def test_currency_and_ticker(self):
        self.assertTrue(grounded("JPY", "rates with Japanese Yen as the base"))
        self.assertFalse(grounded("USD", "rates with Japanese Yen as the base"))
        self.assertTrue(grounded("AAPL", "earnings data for Apple Inc."))
        self.assertFalse(grounded("AAPL", "earnings data for Amazon"))

    def test_converted_amounts(self):
        self.assertTrue(grounded("3000", "cafes within a radius of 3km"))
        self.assertTrue(grounded(120, "a timer for two hours"))
        self.assertTrue(grounded(60, "wake me in an hour"))
        self.assertFalse(grounded("5000", "cafes within a radius of 3km"))
        self.assertFalse(grounded(1000, "cafes near me"))

    def test_either_or_fields(self):
        props = {"place_id": "The place. Alternatively, use `lat` and `lon` parameters.", "lat": "Latitude.", "lon": "Longitude."}
        args = {"place_id": "None", "lat": "-33.86", "lon": "151.2"}
        self.assertEqual(self.missing(props, args, "the forecast for Sydney"), [])
        self.assertEqual(self.missing(props, args, "the forecast please"), ["place_id", "lat", "lon"])

    def test_default_on_request(self):
        props = {"model": "The model, options: 'Darwin', 'Lamarck', default is 'Darwin'."}
        self.assertEqual(self.missing(props, {"model": "Darwin"}, "over 15 years. Use the default model."), [])
        self.assertEqual(self.missing(props, {"model": "Darwin"}, "over 15 years"), ["model"])
        self.assertEqual(self.missing(props, {"model": "Newton"}, "use the default model"), ["model"])


if __name__ == "__main__":
    unittest.main()
