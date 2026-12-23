import unittest
from xml.etree import ElementTree
from fastapi.testclient import TestClient

from main import app
from bot import ASK, FALLBACK, WELCOME, find_answer, session
from database import get_faqs

client = TestClient(app)
url = "/whatsapp-webhook"


class BotTests(unittest.TestCase):
    def setUp(self):
        session.cache_clear()

    def ask(self, body, sender="whatsapp:+970500000000"):
        response = client.post(url, data={"Body": body, "From": sender})
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/xml", response.headers["content-type"])
        root = ElementTree.fromstring(response.content)
        self.assertEqual(root.tag, "Response")
        return root.findtext("Message")

    def test_database(self):
        rows = get_faqs()
        self.assertGreaterEqual(len(rows), 10)
        for question, answer in rows:
            self.assertEqual(find_answer(question), answer)

    def test_hours(self):
        self.assertIn("الجمعة عطلة", self.ask("شو دوامكم؟"))

    def test_follow_up(self):
        self.assertEqual(self.ask("كم سعر الطباعة؟"), ASK)
        self.assertEqual(self.ask("مش عارفة"), ASK)
        self.assertIn("بشيكلين", self.ask("ملون"))
        self.assertIn("بشيكلين", self.ask("كم السعر؟"))
        self.assertIn("بنصف", self.ask("أبيض وأسود"))

    def test_separate_senders(self):
        self.ask("ملون")
        self.assertEqual(self.ask("كم السعر", "web:abc"), ASK)

    def test_reset(self):
        for command in ("مسح", "إلغاء", "تعديل"):
            self.ask("ملون")
            self.assertEqual(self.ask(command), WELCOME)
            self.assertEqual(self.ask("كم السعر"), ASK)

    def test_invalid(self):
        self.assertEqual(self.ask("شو الطقس؟"), FALLBACK)
        self.assertIn("قصير", self.ask("   "))
        self.assertIn("قصير", self.ask("س" * 301))
        self.assertIn("المقاسات", self.ask("سعر طباعة A3"))
        self.assertEqual(client.post(url, data={"Body": "hi"}).status_code, 422)
        self.assertEqual(client.post(url, data={"From": "a"}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
