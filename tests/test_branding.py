import unittest
from test_workspace import app
from branding import brand_page

class BrandingTests(unittest.TestCase):
    def test_login_has_logo_and_favicon(self):
        response=app.test_client().get("/login")
        html=response.get_data(as_text=True)
        self.assertEqual(response.status_code,200)
        self.assertIn("mailnado-favicon.png?v=3",html)
        self.assertIn("mailnado-icon.webp",html)
        self.assertIn('aria-label="MailNado home"',html)
        self.assertIn("Administrator sign in",html)

    def test_brand_injects_once_and_preserves_html_title(self):
        html=brand_page('<html><meta charset="utf-8"><h1>Analytics</h1></html>')
        self.assertIn('<h1>Analytics</h1>',html)
        self.assertEqual(html.count("mn-brand-bar"),2) # style definition + UI
        self.assertEqual(html.count('aria-label="MailNado home"'),1)
        self.assertIn('rel="icon"',html)

    def test_icon_is_served(self):
        with app.test_client().get("/static/mailnado-icon.webp") as result:
            self.assertEqual(result.status_code,200)
            self.assertGreater(len(result.data),1000)
            self.assertEqual(result.mimetype,"image/webp")

    def test_new_favicon_is_png(self):
        with app.test_client().get("/static/mailnado-favicon.png") as result:
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.mimetype,"image/png")
            self.assertTrue(result.data.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_non_html_unchanged(self):
        response=app.test_client().get("/healthz")
        self.assertEqual(response.status_code,200)
        self.assertNotIn(b'mn-brand',response.data)
