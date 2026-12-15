import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import api_key_auth
import auth
import db_manager
import expense_service
import logger
import server


class ConnectorTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cache = root / "expense_data.json"
        for module, attr, value in [
            (auth, "AUTH_DB_PATH", str(root / "users.db")),
            (server, "DB_PATH", str(root / "bills.db")),
            (db_manager, "DB_PATH", str(root / "bills.db")),
            (expense_service, "CACHE", self.cache),
        ]:
            self.enterContext(patch.object(module, attr, value))
        self.enterContext(patch.object(logger, "log"))
        self.enterContext(patch.object(logger, "log_db"))
        server.ensure_db_initialized()
        auth.init_auth_db()
        api_key_auth.initialize()
        self.web = TestClient(server.app)
        self.web.cookies.set(auth.COOKIE_NAME, auth.create_session(1))
        self.client = TestClient(server.app, base_url="http://testserver/api/v1/")
        self.spec = {"name": "Muse", "scopes": ["expenses:read", "expenses:create", "expenses:update", "stats:read"]}
        self.key = self.web.post("/api/auth/keys", json=self.spec).json()
        self.client.headers["Authorization"] = "Bearer " + self.key["key"]
        self.item = dict(name="午饭", category="餐饮", amount=9.9, date="2026-01-01")
        self.headers = {"Idempotency-Key": "test-0001"}

    def test_writes_and_cache(self):
        def add(**kwargs):
            return self.client.post("expenses", json=self.item, headers=self.headers, **kwargs)
        result = add()
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(self.cache.exists())
        self.assertEqual(add().json(), result.json())
        self.headers["Idempotency-Key"] = "test-0002"
        self.assertEqual(add().status_code, 409)
        self.assertEqual(self.client.get("expenses?keyword=午&limit=1").json()["total"], 1)
        self.assertEqual(self.client.get("expenses/summary?type=EX").json()["data"][0]["amount"], 9.9)
        self.assertEqual(self.client.get("suggestions?q=午").json()[0]["account"], "VX")
        row = self.client.get("expenses/1").json()
        headers = {"If-Match": row["version"]}
        changed = self.client.patch("expenses/1", json={"amount": 12, "date": "2026-02-02"}, headers=headers)
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertFalse(self.cache.with_name("expense_data_2026-01.json").exists())
        self.assertTrue(self.cache.with_name("expense_data_2026-02.json").exists())
        self.assertEqual(self.client.patch("expenses/1", json={"amount": 15}, headers=headers).status_code, 412)
        self.assertEqual(self.client.get("expenses/1").json()["amount"], 12)
        self.assertEqual(self.client.delete("expenses/1").status_code, 405)

    def test_scoped_key_and_rate_limit(self):
        spec = {"name": "查询助手", "scopes": ["expenses:read"]}
        key = self.web.post("/api/auth/keys", json=spec).json()
        self.client.headers["Authorization"] = "Bearer " + key["key"]
        self.assertEqual(self.client.get("accounts").status_code, 200)
        self.assertEqual(self.client.get("expenses/summary").status_code, 403)
        self.assertEqual(self.client.post("expenses", json=self.item, headers=self.headers).status_code, 403)
        with patch("api_key_auth.time.time", return_value=180000):
            with closing(sqlite3.connect(auth.AUTH_DB_PATH)) as db, db:
                db.execute("UPDATE api_keys SET hits=60,minute=3000 WHERE id=?", (key["id"],))
            self.assertEqual(self.client.get("me").status_code, 429)

    def test_web_edits_invalidate_version(self):
        item = {"日期": "2026-02-02", "分类": "日用", "品名": "纸", "实际金额": 3}
        response = self.web.post("/api/db/expenses", json=item)
        self.assertEqual(response.json()["id"], 1)
        version = self.client.get("expenses/1").json()["version"]
        self.web.put("/api/db/expenses/1", json={"实际金额": 4})
        result = self.client.patch("expenses/1", json={"amount": 5}, headers={"If-Match": version})
        self.assertEqual(result.status_code, 412)
        self.assertEqual(self.client.get("expenses/1").json()["amount"], 4)

    def test_keys(self):
        self.assertEqual(self.web.get("/api/v1/me").status_code, 401)
        self.assertEqual(self.web.get("/api/v1/openapi.json").json()["servers"][0]["url"], "/api/v1")
        self.assertEqual(self.client.get("me").status_code, 200)
        self.assertEqual(TestClient(server.app).get("/api/db/expenses", headers=self.client.headers).status_code, 401)
        listing = self.web.get("/api/auth/keys")
        self.assertNotIn(self.key["key"], listing.text)
        self.assertTrue(listing.json()[0]["calls"])
        path = "/api/auth/keys/1"
        self.web.put(path + "?enabled=false")
        self.assertEqual(self.client.get("me").status_code, 401)
        self.web.put(path + "?enabled=true")
        self.assertEqual(self.client.get("me").status_code, 200)
        self.web.delete(path)
        self.assertEqual(self.client.get("me").status_code, 401)

    def test_scopes_and_invalid_input(self):
        for field in [{"amount": -1}, {"amount": 1.001}, {"name": "<script>"}, {"date": "2026-02-30"}]:
            self.assertEqual(self.client.post("expenses", json=self.item | field, headers=self.headers).status_code, 422)
        self.assertEqual(self.client.get("expenses?limit=101").status_code, 422)
        with closing(sqlite3.connect(auth.AUTH_DB_PATH)) as db, db:
            db.execute("UPDATE users SET can_write=0,role='user'")
        self.assertEqual(self.client.post("expenses", json=self.item, headers=self.headers).status_code, 403)
        self.assertEqual(self.web.post("/api/auth/keys", json=self.spec).status_code, 403)
        self.assertEqual(self.client.get("expenses").status_code, 200)
        with closing(sqlite3.connect(auth.AUTH_DB_PATH)) as db, db:
            db.execute("UPDATE api_keys SET expires=0")
        self.assertEqual(self.client.get("me").status_code, 401)
