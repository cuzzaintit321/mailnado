import json
import os
import unittest
from unittest.mock import patch
from test_workspace import app
from ai_writer import configured,compose_prompt,extract_text,request_draft,ENDPOINT

class FakeTransport:
    def __init__(self):
        self.calls=[]
    def __call__(self,req,timeout):
        self.calls.append((req.full_url,req.data,timeout,req.headers))
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return json.dumps({"output":[{"type":"message","content":[
                {"type":"output_text","text":"A useful subject"}]}]}).encode()
        return Response()

class AiWriterTests(unittest.TestCase):
    def test_disabled_by_default(self):
        with patch.dict(os.environ,{"AI_WRITING_ENABLED":"0","OPENAI_API_KEY":"","AI_WRITING_MODEL":""}):
            self.assertFalse(configured())
            with self.assertRaises(PermissionError):
                request_draft("subject","My latest newsletter","friendly")
        self.assertEqual(app.test_client().get("/ai-writer").status_code,302)
    def test_explicit_request_with_fixed_url_and_no_contacts(self):
        fake=FakeTransport()
        with patch.dict(os.environ,{"AI_WRITING_ENABLED":"1",
                                    "OPENAI_API_KEY":"test-key","AI_WRITING_MODEL":"test-model"}):
            self.assertEqual(request_draft("subject","New product update","friendly",transport=fake),"A useful subject")
        self.assertEqual(fake.calls[0][0],ENDPOINT)
        payload=json.loads(fake.calls[0][1])
        self.assertEqual(payload["store"],False)
        self.assertNotIn("contacts",str(payload).lower())
    def test_input_validation(self):
        with self.assertRaises(ValueError):compose_prompt("unsafe","Product update","friendly")
        with self.assertRaises(ValueError):compose_prompt("subject","Hi","friendly")
        with self.assertRaises(ValueError):extract_text({"output":[]})
        client=app.test_client()
        client.get("/login")
        with client.session_transaction() as s:csrf=s["csrf"]
        client.post("/login",data={"csrf":csrf,"password":"test-password"})
        with client.session_transaction() as s:csrf=s["csrf"]
        with patch.dict(os.environ,{"AI_WRITING_ENABLED":"0"}):
            self.assertEqual(client.post("/ai-writer",data={"csrf":csrf,"kind":"subject",
                             "topic":"New product update","tone":"friendly"}).status_code,503)
