import base64
import hashlib
import hmac
import importlib
import json
import os
import socket
import sys
import types
import unittest
from unittest.mock import patch

import sentry_sdk

from tests.support import (ENVIRONMENT, LINE_CONTENT_URL, LINE_REPLY_URL, PLACES_URL, TRANSLATION_URL,
                           VISION_URL, FakeFirestore, FakeHttp, raising, read_timeout, start_monitoring)

# (connect, read) seconds for the Places, Vision and translation APIs.
EXTERNAL_API_TIMEOUT = (3.05, 10)
# Fields that LINE includes in every webhook event.
EVENT_FIELDS = {"mode": "active", "timestamp": 1, "webhookEventId": "01FZ74A0TDDPYRVKNK77XKC3ZR",
                "deliveryContext": {"isRedelivery": False}}
# Body of a successful reply request, as returned by LINE.
REPLY_ACCEPTED = {"sentMessages": [{"id": "1", "quoteToken": "synthetic-quote-token"}]}
# Quick reply menu attached to replies: (LINE action type, label).
MENU = [("location", "トイレ付きコンビニ検索"), ("camera", "撮って翻訳"),
        ("cameraRoll", "選択して翻訳"), ("postback", "Setting")]
LANGUAGE_CODES = {"日本語": "ja", "English": "en", "Español": "es", "العربية": "ar", "Français": "fr",
                  "中文": "zh", "한국어": "ko", "Melayu": "ms", "Kiswahili": "sw", "اردو": "ur", "Tagalog": "tl"}
# Search range options and the values saved in Firestore.
RANGE_VALUES = {"0.3km": 1, "0.5km": 2, "1km": 3, "2km": 4, "3km": 5}
USER_ID = "SYNTHETIC_PRIVATE_USER"
# Synthetic, but in the LINE user ID format: U followed by 32 lowercase hex digits.
LINE_FORMAT_USER_ID = "U" + "0123456789abcdef" * 2
IMAGE = b"synthetic image"


def translate_unchanged(request):
    # Answers like the translation endpoint for text that is already in the target language.
    return 200, {"status": 200, "result": {"text": request.params["text"], "target": request.params["target"]}}


def translate_with_target_prefix(request):
    # Prefixes the target language, so a test can tell which texts in a reply were translated.
    target = request.params["target"]
    return 200, {"status": 200, "result": {"text": f"[{target}] {request.params['text']}", "target": target}}


def place(name="Synthetic Store", **fields):
    return {"name": name, "geometry": {"location": {"lat": 35.6815, "lng": 139.7665}}, **fields}


def detected_text(text):
    return {"responses": [{"fullTextAnnotation": {"text": text}}]}


class ApplicationFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Avoid real config and Firebase initialization, even on a developer's machine.
        cls.const_database = types.ModuleType("const.database")
        cls.const_database.FIRESTORE_DB = None
        with patch.dict(os.environ, ENVIRONMENT, clear=True):
            with patch.dict(sys.modules, {"const.database": cls.const_database}):
                cls.main = importlib.import_module("main")
                cls.main.app.logger.disabled = True
                cls.env = importlib.import_module("const.env")
                cls.message = importlib.import_module("const.message")

    def setUp(self):
        self.events = start_monitoring()
        self.addCleanup(sentry_sdk.get_client().close)
        self.start_patch(patch.object(socket.socket, "connect", side_effect=AssertionError("Network forbidden")))
        self.firestore = FakeFirestore()
        self.start_patch(patch.object(self.const_database, "FIRESTORE_DB", self.firestore))
        self.http = FakeHttp()
        self.start_patch(self.http.patch())
        self.http.respond("POST", LINE_REPLY_URL, 200, REPLY_ACCEPTED)
        self.http.respond("GET", LINE_CONTENT_URL.format("1"), 200, IMAGE, {"Content-Type": "image/jpeg"})
        self.http.handle("GET", TRANSLATION_URL, translate_unchanged)
        self.client = self.main.app.test_client()

    def start_patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, events):
        return self.post_body(json.dumps({"events": events}))

    def post_body(self, body):
        signature = base64.b64encode(hmac.new(
            ENVIRONMENT["LINE_CHANNEL_SECRET"].encode(), body.encode(), hashlib.sha256
        ).digest()).decode()
        return self.client.post("/callback", data=body,
            headers={"Content-Type": "application/json", "X-Line-Signature": signature})

    def text_event(self, user_id=USER_ID, reply_token="synthetic-reply-token"):
        return {**EVENT_FIELDS, "type": "message", "replyToken": reply_token,
                "source": {"type": "user", "userId": user_id},
                "message": {"type": "text", "id": "1", "text": "SYNTHETIC_PRIVATE_TEXT",
                            "quoteToken": "synthetic-quote-token"}}

    def message_event(self, message, **kwargs):
        event = self.text_event(**kwargs)
        event["message"] = message
        return event

    def location_event(self, **kwargs):
        return self.message_event({"type": "location", "id": "1", "latitude": 35.6812, "longitude": 139.7671},
                                  **kwargs)

    def image_event(self):
        return self.message_event({"type": "image", "id": "1", "contentProvider": {"type": "line"},
                                   "quoteToken": "synthetic-quote-token"})

    def postback_event(self, data, user_id=USER_ID):
        return {**EVENT_FIELDS, "type": "postback", "replyToken": "synthetic-reply-token",
                "source": {"type": "user", "userId": user_id}, "postback": {"data": data}}

    def clear_records(self):
        self.events.clear()
        self.http.sent.clear()

    def replies(self):
        """Return the bodies of the reply requests sent to the LINE Messaging API, in order."""
        return [request.json() for request in self.http.requests_to("POST", LINE_REPLY_URL)]

    def replied_messages(self):
        """Return the messages of the only reply sent to LINE."""
        replies = self.replies()
        self.assertEqual(len(replies), 1)
        return replies[0]["messages"]

    def labels(self, message):
        return [item["action"]["label"] for item in message["quickReply"]["items"]]

    def assert_menu(self, message):
        # LINE shows quick reply buttons only when they are attached to the last message of a reply.
        self.assertEqual([(item["action"]["type"], item["action"]["label"])
                          for item in message["quickReply"]["items"]], MENU)

    def assert_error_reply(self):
        """The reply is only the fixed error message, without translation or menu."""
        self.assertEqual(self.replied_messages(), [{"type": "text", "text": self.message.ERROR_MESSAGE("api_error")}])

    def api_failures(self):
        return [(event["tags"].get("external_service"), event["tags"].get("failure"), event["tags"].get("http_status"))
                for event in self.events]

    def tap(self, message, label, user_id=USER_ID):
        """Tap a postback button of the message's quick reply, as the LINE app does."""
        [action] = [item["action"] for item in message["quickReply"]["items"] if item["action"]["label"] == label]
        return self.post([self.postback_event(action["data"], user_id)])

    def open_setting(self, user_id, setting):
        """Open a setting from the menu of a reply, and return the message showing its options."""
        self.post([self.text_event(user_id)])
        self.tap(self.replies()[-1]["messages"][-1], "Setting", user_id)
        self.tap(self.replies()[-1]["messages"][-1], setting, user_id)
        return self.replies()[-1]["messages"][-1]

    def save_settings(self, user_id, **settings):
        self.firestore.documents["user_settings", user_id] = {"user_id": user_id, **settings}

    def saved_settings(self, user_id):
        return self.firestore.documents.get(("user_settings", user_id))


class ApplicationTests(ApplicationFixture):
    def test_valid_empty_webhook_and_invalid_signatures_are_quiet(self):
        self.assertEqual(self.post([]).status_code, 200)
        self.assertEqual(self.client.get("/callback").status_code, 405)
        for headers in ({}, {"X-Line-Signature": "invalid"}):
            self.assertEqual(self.client.post("/callback", data='{"events":[]}', headers=headers).status_code, 400)
        self.assertEqual(self.events, [])
        self.assertEqual(self.replies(), [])

    def test_text_message_is_answered_with_usage_guide_and_menu(self):
        self.assertEqual(self.post([self.text_event()]).status_code, 200)
        messages = self.replied_messages()
        self.assertEqual(messages[0]["text"], self.message.REMIND_MESSAGE)
        self.assert_menu(messages[-1])
        # Replies to users of the default language, Japanese, are not translated.
        self.assertEqual(self.http.requests_to("GET", TRANSLATION_URL), [])
        self.assertEqual(self.events, [])

    def test_replies_to_users_of_other_languages_are_translated(self):
        self.save_settings(USER_ID, language="en", restaurant_range=2)
        self.http.handle("GET", TRANSLATION_URL, translate_with_target_prefix)
        self.assertEqual(self.post([self.text_event()]).status_code, 200)
        messages = self.replied_messages()
        self.assertEqual(messages[0]["text"], "[en] " + self.message.REMIND_MESSAGE)
        self.assertTrue(messages[-1]["text"].startswith("[en] "))
        self.assertEqual([(item["action"]["type"], item["action"]["label"]) for item in messages[-1]["quickReply"]["items"]],
                         [("location", "[en] トイレ付きコンビニ検索"), ("camera", "[en] 撮って翻訳"),
                          ("cameraRoll", "[en] 選択して翻訳"), ("postback", "Setting")])
        self.assertEqual(self.events, [])

    def test_processing_failure_is_reported_once_and_replies_fixed_message(self):
        self.save_settings(USER_ID, language="en", restaurant_range=2)
        self.http.handle("GET", TRANSLATION_URL, raising(read_timeout, "SYNTHETIC_PRIVATE_TEXT"))
        self.assertEqual(self.post([self.text_event()]).status_code, 200)
        self.assert_error_reply()
        # The error reply is not translated, so the failed translation API is not called again.
        self.assertEqual(len(self.http.requests_to("GET", TRANSLATION_URL)), 1)
        self.assertEqual(len(self.events), 1)
        self.assertNotIn("SYNTHETIC_PRIVATE", json.dumps(self.events))

    def test_reply_failure_is_captured_by_flask_once(self):
        self.http.handle("POST", LINE_REPLY_URL, raising(read_timeout, "SYNTHETIC_PRIVATE_TOKEN"))
        self.assertEqual(self.post([self.text_event()]).status_code, 500)
        self.assertEqual(len(self.events), 1)
        self.assertNotIn("SYNTHETIC_PRIVATE", json.dumps(self.events))

    def test_places_zero_results_replies_no_store_message_without_reporting(self):
        self.http.respond("GET", PLACES_URL, 200, {"status": "ZERO_RESULTS", "results": []})
        self.assertEqual(self.post([self.location_event()]).status_code, 200)
        messages = self.replied_messages()
        self.assertEqual(messages[0]["text"], self.message.ERROR_MESSAGE(404))
        self.assert_menu(messages[-1])
        self.assertEqual(self.events, [])
        # No store mentions toilets, and no convenience store is nearby either.
        toilet_search, nearby_search = self.http.requests_to("GET", PLACES_URL)
        self.assertEqual(toilet_search.params["keyword"], "トイレ")
        self.assertNotIn("keyword", nearby_search.params)
        self.assertEqual([toilet_search.timeout, nearby_search.timeout], [EXTERNAL_API_TIMEOUT] * 2)

    def test_location_without_toilet_matches_replies_nearby_stores_with_unconfirmed_note(self):
        def places(request):
            if "keyword" in request.params:
                return 200, {"status": "ZERO_RESULTS", "results": []}
            return 200, {"status": "OK", "results": [place(opening_hours={"open_now": False})]}
        self.http.handle("GET", PLACES_URL, places)
        self.assertEqual(self.post([self.location_event()]).status_code, 200)
        messages = self.replied_messages()
        self.assertEqual(messages[0]["text"], "トイレがあると分かるコンビニが見つからなかったため、"
                                              "近くのコンビニを表示します。トイレの有無は確かめられていません")
        self.assertEqual(messages[1]["altText"], "近くのコンビニの検索結果")
        self.assertEqual([column["title"] for column in messages[1]["template"]["columns"]], ["Synthetic Store"])
        self.assert_menu(messages[-1])
        self.assertEqual(len(messages), 3)
        toilet_search, nearby_search = self.http.requests_to("GET", PLACES_URL)
        # The second search drops only the keyword, keeping the same place type, location and range.
        self.assertEqual({key: value for key, value in toilet_search.params.items() if key != "keyword"},
                         nearby_search.params)
        self.assertEqual(nearby_search.params["type"], "convenience_store")
        self.assertEqual(self.events, [])

    def test_nearby_store_note_and_alternative_text_are_translated_for_other_languages(self):
        self.save_settings(USER_ID, language="en", restaurant_range=2)
        self.http.handle("GET", TRANSLATION_URL, translate_with_target_prefix)
        self.http.handle("GET", PLACES_URL, lambda request: (200, {"status": "ZERO_RESULTS", "results": []})
                         if "keyword" in request.params else (200, {"status": "OK", "results": [place()]}))
        self.assertEqual(self.post([self.location_event()]).status_code, 200)
        messages = self.replied_messages()
        self.assertEqual(messages[0]["text"], "[en] " + self.message.TOILET_UNCONFIRMED_MESSAGE)
        self.assertEqual(messages[1]["altText"], "[en] 近くのコンビニの検索結果")

    def test_failed_nearby_search_is_reported_and_replies_no_result_message(self):
        def places(request):
            if "keyword" in request.params:
                return 200, {"status": "ZERO_RESULTS", "results": []}
            return 503, b"Service Unavailable"
        self.http.handle("GET", PLACES_URL, places)
        self.assertEqual(self.post([self.location_event()]).status_code, 200)
        messages = self.replied_messages()
        self.assertEqual(messages[0]["text"], self.message.ERROR_MESSAGE(400))
        self.assertEqual(len(messages), 2)
        self.assertEqual(self.api_failures(), [("places", "http", 503)])

    def test_places_http_and_business_failures_are_reported(self):
        for response, failure in [((503, b"Service Unavailable"), ("places", "http", 503)),
                                  ((200, {"status": "REQUEST_DENIED"}), ("places", "api", None))]:
            with self.subTest(failure=failure[1]):
                self.clear_records()
                self.http.respond("GET", PLACES_URL, *response)
                self.assertEqual(self.post([self.location_event()]).status_code, 200)
                self.assertEqual(self.replied_messages()[0]["text"], self.message.ERROR_MESSAGE(400))
                self.assertEqual(self.api_failures(), [failure])

    def test_vision_no_text_is_quiet_but_api_failures_are_reported(self):
        self.http.respond("POST", VISION_URL, 200, {"responses": [{}]})
        self.assertEqual(self.post([self.image_event()]).status_code, 200)
        self.assertEqual(self.replied_messages()[0]["text"], self.message.ERROR_MESSAGE(2100))
        self.assertEqual(self.events, [])
        [vision] = self.http.requests_to("POST", VISION_URL)
        self.assertEqual(vision.timeout, EXTERNAL_API_TIMEOUT)
        for response, failure in [((500, b"Internal Server Error"), ("vision", "http", 500)),
                                  ((200, {"responses": [{"error": {"message": "private"}}]}), ("vision", "api", None)),
                                  ((200, {"responses": []}), ("vision", "response", None))]:
            with self.subTest(failure=failure[1]):
                self.clear_records()
                self.http.respond("POST", VISION_URL, *response)
                self.assertEqual(self.post([self.image_event()]).status_code, 200)
                self.assertEqual(self.replied_messages()[0]["text"], self.message.ERROR_MESSAGE(2200))
                self.assertEqual(self.api_failures(), [failure])

    def test_translation_success_http_business_and_bad_payload(self):
        self.http.respond("POST", VISION_URL, 200, detected_text("Synthetic text"))
        self.http.respond("GET", TRANSLATION_URL, 200, {"status": 200, "result": {"text": "translated"}})
        self.assertEqual(self.post([self.image_event()]).status_code, 200)
        self.assertEqual(self.replied_messages()[0]["text"], "translated")
        [translation] = self.http.requests_to("GET", TRANSLATION_URL)
        self.assertEqual(translation.timeout, EXTERNAL_API_TIMEOUT)
        self.assertEqual(self.events, [])
        for response, failure in [((502, b"Bad Gateway"), ("translation", "http", 502)),
                                  ((200, {"status": 500}), ("translation", "api", None)),
                                  ((200, {"status": 200, "result": {}}), ("translation", "response", None))]:
            with self.subTest(failure=failure[1]):
                self.clear_records()
                self.http.respond("GET", TRANSLATION_URL, *response)
                self.assertEqual(self.post([self.image_event()]).status_code, 200)
                self.assertEqual(self.replied_messages()[0]["text"], self.message.ERROR_MESSAGE("translation_error"))
                self.assertEqual(self.api_failures(), [failure])

    def test_location_replies_carousel_of_convenience_stores_with_toilets(self):
        store = place(icon="https://example.invalid/icon", opening_hours={"open_now": True}, rating=4)
        self.http.respond("GET", PLACES_URL, 200, {"status": "OK", "results": [store]})
        self.assertEqual(self.post([self.location_event()]).status_code, 200)
        messages = self.replied_messages()
        # The alternative text is shown in notifications and the chat list.
        self.assertEqual(messages[0]["altText"], "トイレ付きコンビニの検索結果")
        self.assertEqual(messages[0]["template"]["columns"], [{
            "title": "Synthetic Store", "text": "営業中 評価: 4 / 5",
            "actions": [{"type": "uri", "label": "Location",
                         "uri": "https://www.google.co.jp/maps/?q=Synthetic%20Store@35.6815,139.7665"}]}])
        self.assert_menu(messages[-1])
        # Stores that mention toilets were found, so the search without the keyword is not sent.
        [places] = self.http.requests_to("GET", PLACES_URL)
        self.assertEqual({key: places.params[key] for key in ("key", "keyword", "type", "location")},
                         {"key": ENVIRONMENT["GOOGLE_API_KEY"], "keyword": "トイレ", "type": "convenience_store",
                          "location": "35.6812,139.7671"})
        self.assertEqual(self.events, [])

    def test_image_text_is_translated_into_user_language_and_replied_with_menu(self):
        self.save_settings(USER_ID, language="en", restaurant_range=2)
        self.http.respond("POST", VISION_URL, 200, detected_text("Synthetic\ntext"))
        self.assertEqual(self.post([self.image_event()]).status_code, 200)
        messages = self.replied_messages()
        self.assertEqual(messages[0]["text"], "Synthetic text")
        self.assert_menu(messages[-1])
        # The image sent by the user is passed to Vision text detection as base64.
        [vision] = self.http.requests_to("POST", VISION_URL)
        self.assertEqual(vision.params["key"], ENVIRONMENT["GOOGLE_API_KEY"])
        [annotate] = vision.json()["requests"]
        self.assertEqual(base64.b64decode(annotate["image"]["content"]), IMAGE)
        self.assertEqual(annotate["features"], [{"type": "TEXT_DETECTION"}])
        self.assertIn({"text": "Synthetic text", "target": "en"},
                      [request.params for request in self.http.requests_to("GET", TRANSLATION_URL)])
        self.assertEqual(self.events, [])

    def test_each_setting_option_saves_its_value_and_the_default_of_the_other_setting(self):
        cases = [("言語", label, {"language": code, "restaurant_range": 2})
                 for label, code in LANGUAGE_CODES.items()]
        cases += [("指定位置からのコンビニ検索範囲", label, {"language": "ja", "restaurant_range": value})
                  for label, value in RANGE_VALUES.items()]
        options = {setting: self.open_setting(USER_ID, setting) for setting in ("言語", "指定位置からのコンビニ検索範囲")}
        for index, (setting, option, saved) in enumerate(cases):
            # Each option is chosen by a user who has no saved settings yet.
            user_id = "U" + format(index, "032x")
            with self.subTest(setting=setting, option=option):
                self.assertEqual(self.tap(options[setting], option, user_id).status_code, 200)
                self.assertEqual(self.saved_settings(user_id), {"user_id": user_id, **saved})
                messages = self.replies()[-1]["messages"]
                self.assertEqual(messages[0]["text"], f"{setting}を{option}に設定しました")
                self.assert_menu(messages[-1])
        self.assertEqual(self.events, [])

    def test_changing_one_setting_keeps_the_other_saved_settings(self):
        user_id = LINE_FORMAT_USER_ID
        self.save_settings(user_id, language="fr", restaurant_range=4, saved_elsewhere="kept")
        self.tap(self.open_setting(user_id, "言語"), "English", user_id)
        self.assertEqual(self.saved_settings(user_id), {
            "user_id": user_id, "language": "en", "restaurant_range": 4, "saved_elsewhere": "kept"})
        self.tap(self.open_setting(user_id, "指定位置からのコンビニ検索範囲"), "1km", user_id)
        self.assertEqual(self.saved_settings(user_id), {
            "user_id": user_id, "language": "en", "restaurant_range": 3, "saved_elsewhere": "kept"})
        self.assertEqual(self.events, [])

    def test_unhandled_event_type_is_quiet(self):
        # An event of a type that the SDK does not know yet is ignored like the known ones that the bot does not handle.
        for event in ({"type": "follow", "follow": {"isUnblocked": False}}, {"type": "futureEvent"}):
            with self.subTest(event_type=event["type"]):
                self.assertEqual(self.post([{**EVENT_FIELDS, **event, "replyToken": "synthetic",
                                             "source": {"type": "user", "userId": "synthetic"}}]).status_code, 200)
        self.assertEqual(self.replies(), [])
        self.assertEqual(self.events, [])
