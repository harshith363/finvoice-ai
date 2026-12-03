import hashlib
import json
import sqlite3
from contextlib import closing
from time import time
from uuid import uuid4


class DraftUnavailable(Exception):
    pass


class LocalStore:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS purchases (
                id TEXT PRIMARY KEY, owner TEXT, payload TEXT,
                expires REAL, confirmed REAL
            )""")

    def draft(self, uid, payload):
        key = uuid4().hex
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO purchases VALUES (?, ?, ?, ?, NULL)",
                       (key, uid, json.dumps(payload), time() + 900))
        return {"id": key, **payload}

    def confirm(self, uid, key, catalogue):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload, expires, confirmed FROM purchases WHERE id=? AND owner=?",
                             (key, uid)).fetchone()
            if row is None or (row[2] is None and row[1] < time()):
                raise DraftUnavailable
            payload = json.loads(row[0])
            if row[2] is None:
                if payload.get("instrument") not in catalogue:
                    raise DraftUnavailable
                db.execute("UPDATE purchases SET confirmed=? WHERE id=?", (time(), key))
        return {"id": key, **payload}

    def holdings(self, uid):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id, payload FROM purchases WHERE owner=? AND confirmed IS NOT NULL ORDER BY confirmed DESC",
                              (uid,)).fetchall()
        return [{"id": key, **json.loads(payload)} for key, payload in rows]

    def update_holding(self, uid, key, update):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM purchases WHERE id=? AND owner=? AND confirmed IS NOT NULL",
                             (key, uid)).fetchone()
            if row is None:
                raise DraftUnavailable
            holding = update(json.loads(row[0]))
            db.execute("UPDATE purchases SET payload=? WHERE id=? AND owner=?",
                       (json.dumps(holding), key, uid))
        return {"id": key, **holding}


class FirestoreStore:
    def __init__(self, project):
        from google.cloud import firestore

        self.firestore = firestore
        self.db = firestore.Client(project=project)

    def account(self, uid):
        key = hashlib.sha256(uid.encode()).hexdigest()
        return self.db.collection("portfolios").document(key)

    def draft(self, uid, payload):
        ref = self.account(uid).collection("drafts").document()
        ref.create({"holding": payload, "expires": time() + 900})
        return {"id": ref.id, **payload}

    def confirm(self, uid, key, catalogue):
        account = self.account(uid)
        holding_ref = account.collection("holdings").document(key)
        draft_ref = account.collection("drafts").document(key)

        @self.firestore.transactional
        def commit(transaction):
            holding = holding_ref.get(transaction=transaction).to_dict()
            if holding:
                return holding["holding"]
            draft = draft_ref.get(transaction=transaction).to_dict()
            if not draft or draft["expires"] < time() or draft["holding"].get("instrument") not in catalogue:
                raise DraftUnavailable
            transaction.create(holding_ref, {
                "holding": draft["holding"], "confirmed_at": self.firestore.SERVER_TIMESTAMP,
            })
            transaction.delete(draft_ref)
            return draft["holding"]

        return {"id": key, **commit(self.db.transaction())}

    def holdings(self, uid):
        records = self.account(uid).collection("holdings").order_by(
            "confirmed_at", direction=self.firestore.Query.DESCENDING).stream()
        return [{"id": record.id, **record.to_dict()["holding"]} for record in records]

    def update_holding(self, uid, key, update):
        ref = self.account(uid).collection("holdings").document(key)

        @self.firestore.transactional
        def edit(transaction):
            record = ref.get(transaction=transaction).to_dict()
            if record is None:
                raise DraftUnavailable
            holding = update(record["holding"])
            transaction.update(ref, {"holding": holding})
            return holding

        return {"id": key, **edit(self.db.transaction())}
