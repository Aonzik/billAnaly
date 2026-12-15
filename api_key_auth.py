"""Browser sessions administer keys. Only bearer keys authenticate connectors."""
import hashlib
import json
import secrets
import time
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

import auth

keys = APIRouter(prefix="/api/auth/keys")
bearer = HTTPBearer(auto_error=False)
Scope = Literal["expenses:read", "expenses:create", "expenses:update", "stats:read"]
WRITE = {"expenses:create", "expenses:update"}


def initialize():
    with closing(auth.get_conn()) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS api_keys(
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                name TEXT NOT NULL, digest TEXT UNIQUE NOT NULL, scopes TEXT NOT NULL,
                expires INTEGER NOT NULL, enabled INTEGER DEFAULT 1, last_used INTEGER,
                minute INTEGER DEFAULT 0, hits INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS api_calls(
                id INTEGER PRIMARY KEY, key_id INTEGER, at INTEGER, action TEXT, status INTEGER);
            CREATE INDEX IF NOT EXISTS calls_by_key ON api_calls(key_id,id);
        """)


class KeySpec(BaseModel):
    name: str = Field(min_length=1, max_length=50, pattern=r"^[^<>\r\n]+$")
    days: int = Field(default=90, ge=1, le=365)
    scopes: set[Scope] = Field(min_length=1)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@keys.post("")
def create(spec: KeySpec, response: Response, user=Depends(auth.require_read)):
    if not spec.name.strip():
        raise HTTPException(422, "请输入名称")
    if spec.scopes & WRITE and not user["can_write"]:
        raise HTTPException(403, "当前账号不可写")
    token = "ba_" + secrets.token_urlsafe(32)
    with closing(auth.get_conn()) as db, db:
        kid = db.execute("INSERT INTO api_keys(user_id,name,digest,scopes,expires) VALUES(?,?,?,?,?)",
                         (user["id"], spec.name.strip(), digest(token), json.dumps(sorted(spec.scopes)),
                          int(time.time()) + 86400 * spec.days)).lastrowid
    response.headers["Cache-Control"] = "no-store"
    return {"id": kid, "key": token}


@keys.get("")
def listing(user=Depends(auth.require_user)):
    with closing(auth.get_conn()) as db:
        rows = db.execute("SELECT id,name,scopes,expires,enabled,last_used FROM api_keys "
                          "WHERE user_id=? ORDER BY id DESC", (user["id"],))
        return [dict(dict(row), scopes=json.loads(row["scopes"]), calls=[
            dict(call) for call in db.execute(
                "SELECT at,action,status FROM api_calls WHERE key_id=? ORDER BY id DESC LIMIT 10",
                (row["id"],))]) for row in rows]


@keys.put("/{kid}")
def toggle(kid: int, enabled: bool, user=Depends(auth.require_user)):
    with closing(auth.get_conn()) as db, db:
        if not db.execute("UPDATE api_keys SET enabled=? WHERE id=? AND user_id=?",
                          (enabled, kid, user["id"])).rowcount:
            raise HTTPException(404, "密钥不存在")
    return {"enabled": enabled}


@keys.delete("/{kid}")
def revoke(kid: int, user=Depends(auth.require_user)):
    with closing(auth.get_conn()) as db, db:
        if not db.execute("DELETE FROM api_keys WHERE id=? AND user_id=?", (kid, user["id"])).rowcount:
            raise HTTPException(404, "密钥不存在")
        db.execute("DELETE FROM api_calls WHERE key_id=?", (kid,))
    return {"revoked": True}


def authorize(request: Request, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    if not credentials or not credentials.credentials.startswith("ba_"):
        raise HTTPException(401, "需要 Bearer API Key")
    now = int(time.time())
    with closing(auth.get_conn()) as db, db:
        row = db.execute("""SELECT k.*,u.username,u.can_read,u.can_write,u.role
            FROM api_keys k JOIN users u ON u.id=k.user_id
            WHERE digest=? AND enabled=1 AND expires>?""",
                         (digest(credentials.credentials), now)).fetchone()
        if not row:
            raise HTTPException(401, "密钥无效或已过期")
        kid = row["id"]
        request.state.connector = (kid, row["username"])
        can_write = row["role"] == "admin" or row["can_write"]
        if not (row["can_read"] or can_write):
            raise HTTPException(403, "账号无读取权限")
        scopes = set(json.loads(row["scopes"]))
        if not can_write:
            scopes -= WRITE
        if not db.execute("""UPDATE api_keys SET last_used=?,minute=?,
            hits=CASE WHEN minute=? THEN hits+1 ELSE 1 END
            WHERE id=? AND enabled=1 AND (minute<>? OR hits<60)""",
                          (now, now//60, now//60, kid, now//60)).rowcount:
            raise HTTPException(429, "每分钟最多请求 60 次")
    return {"id": kid, "scopes": sorted(scopes)}


def require(scope: Scope):
    def check(key=Depends(authorize)):
        if scope not in key["scopes"]:
            raise HTTPException(403, "缺少权限 " + scope)
        return key
    return check


def record_call(kid, action, status):
    with closing(auth.get_conn()) as db, db:
        db.execute("INSERT INTO api_calls(key_id,at,action,status) VALUES(?,?,?,?)",
                   (kid, int(time.time()), action, status))
        db.execute("""DELETE FROM api_calls WHERE key_id=? AND id NOT IN
            (SELECT id FROM api_calls WHERE key_id=? ORDER BY id DESC LIMIT 10)""", (kid, kid))
