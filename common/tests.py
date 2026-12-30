from rest_framework.test import APISimpleTestCase


class DocsTests(APISimpleTestCase):
    def test_docs_open_without_login(self):
        self.assertEqual(self.client.get("/docs").status_code, 200)

        response = self.client.get("/schema")
        self.assertEqual(response.status_code, 200)
        self.assertIn("/events/{id}/enroll", response.data["paths"])
