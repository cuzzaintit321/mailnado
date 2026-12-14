import unittest
from designer import render_email
class DesignerTest(unittest.TestCase):
    def test_escape(self):
        result=render_email("<script>","<img>","Brand","#123456")
        self.assertNotIn("<script>",result)
        self.assertIn("&lt;img&gt;",result)
    def test_color(self):
        with self.assertRaises(ValueError):
            render_email("Title","Body","Brand","invalid")
