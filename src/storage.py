import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import numpy as np
from .vision import ROOT, SCHEMA, features

LOCAL = Path(os.environ.get("MONGOLSIGN_DATA", ROOT/"data/local"))
LOCAL.mkdir(parents=True, exist_ok=True)


@contextmanager
def db():
    conn = sqlite3.connect(LOCAL/"study.sqlite", timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS frames(sample_id INTEGER PRIMARY KEY, participant_id TEXT,
          session_id TEXT, recording_id TEXT, label TEXT, timestamp TEXT, hand_count INTEGER,
          handedness TEXT, gesture_type TEXT, frame_index INTEGER, landmark_features TEXT,
          quality_status TEXT, feature_schema_version TEXT, original TEXT, UNIQUE(recording_id,frame_index));
        CREATE INDEX IF NOT EXISTS recording ON frames(recording_id);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, kind TEXT, timestamp TEXT, payload TEXT);
        CREATE TABLE IF NOT EXISTS prototypes(id TEXT PRIMARY KEY,meta TEXT NOT NULL,frames TEXT NOT NULL,prototype TEXT NOT NULL,revision TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS recording_roles(recording_id TEXT PRIMARY KEY,role TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS assets(label TEXT PRIMARY KEY, filename TEXT);
        """)


def now():
    return datetime.now(timezone.utc).isoformat()


def cards():
    catalog = json.loads((ROOT/"config/alphabet.json").read_text())
    with db() as c:
        for label, filename in c.execute("SELECT label,filename FROM assets"):
            if label in catalog:
                catalog[label]["asset"] = filename
    return catalog


def record(participant,session,label,frames,rid=None,enrollment=False):
    card = cards().get(label,{})
    if label!="unknown" and (card.get("kind") != "static" or not card.get("source")):
        raise ValueError("Баталгаажсан статик үсэг сонгоно уу.")
    rid = rid or uuid4().hex
    rows, kept = [], []
    for i,frame in enumerate(frames):
        hands = frame["hands"]
        if len(hands) not in (1,2) or (label!="unknown" and len(hands)!=card["hands"]):
            continue
        if enrollment:
            from .templates import descriptor
            try:descriptor(hands)
            except ValueError:continue
        f = features(hands)
        if not enrollment and any(np.mean(np.abs(f - old)) < .003 for old in kept):
            continue
        kept.append(f)
        rows.append((participant,session,rid,label,frame["timestamp"],len(hands),
                     json.dumps([h["side"] for h in hands]),"static",i,json.dumps(f.tolist()),
                     "accepted",SCHEMA,json.dumps(hands)))
    if len(rows) < 2:
        raise ValueError("Ялгаатай, шаардлага хангасан хоёр кадраас эхлэн хадгална.")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        existing = c.execute("SELECT count(*),participant_id,session_id,label FROM frames WHERE recording_id=?",(rid,)).fetchone()
        if existing[0]:
            if tuple(existing)[1:] != (participant,session,label):
                raise ValueError("Бичлэгийн код давхардсан.")
            return {"recording_id":rid,"accepted":existing[0],"rejected":len(frames)-existing[0]}
        if enrollment:c.execute("INSERT INTO recording_roles VALUES(?,'enroll')",(rid,))
        c.executemany("INSERT INTO frames VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return {"recording_id":rid,"accepted":len(rows),"rejected":len(frames)-len(rows)}


def event(kind,payload):
    with db() as c:
        c.execute("INSERT INTO events VALUES(NULL,?,?,?)",(kind,now(),json.dumps(payload,ensure_ascii=False)))


def events(kind):
    with db() as c:
        return [dict(json.loads(r["payload"]),timestamp=r["timestamp"]) for r in
                c.execute("SELECT * FROM events WHERE kind=? ORDER BY id",(kind,))]
