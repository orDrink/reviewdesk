"""Test continuous PDF reader endpoints with a local synthetic fixture."""

from struct import unpack_from
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import pymupdf

from reviewdesk.app import create_app


class PDFReaderTest(unittest.TestCase):
    def setUp(self):
        data_dir = self.enterContext(TemporaryDirectory())
        self.client = self.enterContext(TestClient(create_app(data_dir), base_url="http://127.0.0.1"))
        with pymupdf.open() as document:
            document.new_page(width=600, height=800).insert_text((50, 50), "Synthetic paragraph for selection.")
            document.new_page(width=300, height=500).set_rotation(90)
            pdf_bytes = document.tobytes()
        item = self.client.post("/api/manuscripts", files={"files": ("synthetic.pdf", pdf_bytes, "application/pdf")})
        self.assertTrue(item.is_success, item.text)
        self.paper = item.json()["id"]
        self.file_url = "/api/files/" + item.json()["files"][0]["id"]

    def test_find_local_text_and_show_coverage_without_ocr(self):
        endpoint = self.file_url + "/find"
        payload = {"query": "  synthetic  PARAGRAPH   "}
        found = self.client.post(endpoint, json=payload).json()
        self.assertEqual((found["text_pages"], found["total_pages"]), (1, 2))
        self.assertEqual(found["pages"], [{"page": 1, "before": "", "match": "Synthetic paragraph",
                                          "after": " for selection."}])
        boxes = self.client.post(endpoint, json={**payload, "page": 1}).json()["rects"]
        self.assertTrue(boxes)
        self.assertTrue(all(0 <= v <= 1 for box in boxes for v in box))
        self.assertEqual(self.client.post(endpoint, json={"query": ".*"}).json()["pages"], [])
        self.assertEqual(self.client.post(endpoint, json={"query": "  "}).status_code, 400)

    def test_reading_page_persists_without_editing_manuscript(self):
        endpoint = self.file_url + "/reading-page"
        old = self.client.get("/api/manuscripts").json()[0]
        self.assertIsNone(old["reading_page"])
        self.assertEqual(self.client.put(endpoint, json={"page": 2}).status_code, 204)
        self.assertEqual(self.client.put(endpoint, json={"page": 3}).status_code, 400)
        self.assertEqual(self.client.put(endpoint, json={"page": True}).status_code, 422)
        self.assertEqual(self.client.get("/api/manuscripts").json()[0], {**old, "reading_page": 2})
        record = self.client.get("/api/manuscripts/" + self.paper).json()
        self.assertEqual(record["files"][0]["reading_page"], 2)

    def test_layout_has_rotation_aware_dimensions_and_supports_batches(self):
        self.assertEqual(self.client.get(self.file_url + "/page-layout?limit=1").json(), {
            "page_count": 2, "pages": [{"page": 1, "width": 600.0, "height": 800.0}],
        })
        self.assertEqual(self.client.get(self.file_url + "/page-layout?start=2").json(), {
            "page_count": 2, "pages": [{"page": 2, "width": 500.0, "height": 300.0}],
        })
        self.assertEqual(self.client.get(self.file_url + "/page-layout?start=3").json()["pages"], [])

    def test_raster_accepts_high_density_width_and_retains_legacy_scale(self):
        image = self.file_url + "/pages/1/image"
        self.assertEqual(self.png_dimensions(image), (900, 1200))
        self.assertEqual(self.png_dimensions(image + "?width=2400"), (2400, 3200))
        width, height = self.png_dimensions(image + "?width=4096")
        self.assertLess(width, 4096)
        self.assertLessEqual(width * height, 12_000_000)
        self.assertEqual(self.client.get(image + "?width=4097").status_code, 422)

    def png_dimensions(self, url):
        png = self.client.get(url)
        self.assertEqual(png.status_code, 200)
        self.assertEqual(png.headers["Content-Type"], "image/png")
        self.assertEqual(png.content[:8], b"\x89PNG\r\n\x1a\n")
        return unpack_from(">II", png.content, 16)

    def test_selection_consent_is_bound_to_model_and_endpoint_but_not_the_key(self):
        first = self.client.put("/api/settings", json={"model": "fixture-one"}).json()["selection_target"]
        updated = self.client.put("/api/settings", json={"api_key": "synthetic-key"}).json()["selection_target"]
        self.assertEqual(first, updated)
        current = self.client.put("/api/settings", json={"model": "fixture-two"}).json()["selection_target"]
        self.assertNotEqual(first, current)
        self.assertEqual(self.client.get("/api/settings").json()["selection_target"], current)
        request = {"page": 1, "text": "Synthetic paragraph", "allow_ai": True}
        endpoint = self.file_url + "/translate-selection"
        with patch("reviewdesk.app.translation.translate_selection", return_value={"translation": "示例译文"}) as translate:
            self.assertEqual(self.client.post(endpoint, json={**request, "target": first}).status_code, 409)
            translate.assert_not_called()
            # Fresh profiles use a remote model and require separate permission for selection.
            self.assertEqual(self.client.post(endpoint, json={**request, "target": current}).status_code, 403)
            translate.assert_not_called()
            request["allow_remote"] = True
            self.assertEqual(self.client.post(endpoint, json={**request, "target": current}).status_code, 200)
            self.assertEqual(self.client.post(endpoint, json=request).status_code, 200)
            self.assertEqual(translate.call_count, 2)


if __name__ == "__main__":
    unittest.main()
