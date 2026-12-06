import hashlib
import gzip
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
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
            db.execute("""CREATE TABLE IF NOT EXISTS workspace_state (
                owner TEXT, kind TEXT, payload TEXT, PRIMARY KEY (owner, kind)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS trades (
                owner TEXT, id TEXT, payload TEXT, recorded REAL, PRIMARY KEY (owner, id)
            )""")

    def workspace(self, uid, kind):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT payload FROM workspace_state WHERE owner=? AND kind=?", (uid, kind)).fetchone()
        return json.loads(row[0]) if row else {}

    def market_data(self):
        return self.workspace("", "market_data")

    def update_market_data(self, update):
        return self.update_workspace("", "market_data", update)

    def update_workspace(self, uid, kind, update):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM workspace_state WHERE owner=? AND kind=?", (uid, kind)).fetchone()
            state = json.loads(row[0]) if row else {}
            result = update(state)
            db.execute("INSERT OR REPLACE INTO workspace_state VALUES (?, ?, ?)", (uid, kind, json.dumps(state)))
        return result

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
            return self.active_holdings(db, uid)

    def active_holdings(self, db, uid):
        rows = db.execute("SELECT id, payload FROM purchases WHERE owner=? AND confirmed IS NOT NULL ORDER BY confirmed DESC",
                          (uid,)).fetchall()
        return [{"id": key, **holding} for key, payload in rows if not (holding := json.loads(payload)).get("closed")]

    def trades(self, uid):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT payload FROM trades WHERE owner=? ORDER BY recorded DESC", (uid,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def trade(self, uid, key):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT payload FROM trades WHERE owner=? AND id=?", (uid, key)).fetchone()
        return json.loads(row[0]) if row else None

    def record_trade(self, uid, key, update):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM trades WHERE owner=? AND id=?", (uid, key)).fetchone()
            if row:
                return json.loads(row[0])
            trade, changes = update(self.active_holdings(db, uid))
            recorded = time()
            for holding_id, holding in changes.items():
                if trade["side"] == "buy":
                    db.execute("INSERT INTO purchases VALUES (?, ?, ?, ?, ?)",
                               (holding_id, uid, json.dumps(holding), recorded, recorded))
                else:
                    db.execute("UPDATE purchases SET payload=? WHERE id=? AND owner=?",
                               (json.dumps(holding), holding_id, uid))
            db.execute("INSERT INTO trades VALUES (?, ?, ?, ?)", (uid, key, json.dumps(trade), recorded))
        return trade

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

    def seed_demo(self, uid, seed, expires_at=None):
        account = self.account(uid)
        if account.get().exists:
            return

        @self.firestore.transactional
        def initialize(transaction):
            if account.get(transaction=transaction).exists:
                return
            holdings, trades, plan = seed()
            for key, holding in holdings.items():
                transaction.create(account.collection("holdings").document(key), {
                    "holding": holding, "confirmed_at": self.firestore.SERVER_TIMESTAMP,
                })
            for key, trade in trades.items():
                transaction.create(account.collection("trades").document(key), {
                    "trade": trade, "recorded_at": datetime.fromisoformat(trade["trade_date"]).replace(tzinfo=timezone.utc),
                })
            transaction.create(account.collection("workspace").document("plan"), plan)
            transaction.create(account, {"demo_seeded_at": self.firestore.SERVER_TIMESTAMP,
                                         "demo_expires_at": expires_at})

        initialize(self.db.transaction())

    def active_demo(self, uid):
        state = self.account(uid).get().to_dict() or {}
        return (state.get("demo_expires_at") or 0) > time()

    def workspace(self, uid, kind):
        return self.account(uid).collection("workspace").document(kind).get().to_dict() or {}

    def update_workspace(self, uid, kind, update):
        return self.update_document(self.account(uid).collection("workspace").document(kind), update)

    def market_data(self):
        record = self.db.collection("market_data").document("daily").get().to_dict() or {}
        return json.loads(gzip.decompress(record["payload"])) if "payload" in record else record

    def update_market_data(self, update):
        ref = self.db.collection("market_data").document("daily")

        @self.firestore.transactional
        def publish(transaction):
            record = ref.get(transaction=transaction).to_dict() or {}
            data = json.loads(gzip.decompress(record["payload"])) if "payload" in record else record
            result = update(data)
            transaction.set(ref, {"payload": gzip.compress(json.dumps(data, separators=(",", ":")).encode())})
            return result

        return publish(self.db.transaction())

    def update_document(self, ref, update):
        @self.firestore.transactional
        def edit(transaction):
            state = ref.get(transaction=transaction).to_dict() or {}
            result = update(state)
            transaction.set(ref, state)
            return result

        return edit(self.db.transaction())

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
        return self.active_holdings(records)

    @staticmethod
    def active_holdings(records):
        return [{"id": record.id, **holding} for record in records
                if not (holding := record.to_dict()["holding"]).get("closed")]

    def trades(self, uid):
        records = self.account(uid).collection("trades").order_by(
            "recorded_at", direction=self.firestore.Query.DESCENDING).stream()
        return [record.to_dict()["trade"] for record in records]

    def trade(self, uid, key):
        record = self.account(uid).collection("trades").document(key).get().to_dict()
        return record["trade"] if record else None

    def record_trade(self, uid, key, update):
        account = self.account(uid)
        trade_ref = account.collection("trades").document(key)
        holdings_ref = account.collection("holdings")

        @self.firestore.transactional
        def commit(transaction):
            current = trade_ref.get(transaction=transaction).to_dict()
            if current:
                return current["trade"]
            trade, changes = update(self.active_holdings(holdings_ref.stream(transaction=transaction)))
            for holding_id, holding in changes.items():
                ref = holdings_ref.document(holding_id)
                if trade["side"] == "buy":
                    transaction.create(ref, {"holding": holding, "confirmed_at": self.firestore.SERVER_TIMESTAMP})
                else:
                    transaction.update(ref, {"holding": holding})
            transaction.create(trade_ref, {"trade": trade, "recorded_at": self.firestore.SERVER_TIMESTAMP})
            return trade

        return commit(self.db.transaction())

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
