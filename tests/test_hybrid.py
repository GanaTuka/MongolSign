import pytest
import app
from fastapi.testclient import TestClient
from src import calibration,storage
from src.templates import aggregate,decision
from src.recognition import Recognizer
from test_templates import clip


def test_source_balance_and_isolation():
    templates=[dict(id="p",asset="/references/pilot/А.JPG"),dict(id="l",recording_id="r",signer="P"),dict(id="other",signer="Q")]
    assert [t["id"] for t in calibration.library(templates,"personal","P")]==["l"]
    assert [t["id"] for t in calibration.library(templates,"general","P")]==["p"]
    rows=[dict(id="p",source_type="publisher",score=.8),dict(id="l",source_type="local",score=.9)]
    assert aggregate([rows],"hybrid")[0]["score"]==pytest.approx(.865)
    assert aggregate([[rows[0]]],"hybrid")[0]["score"]==.8


def test_partition_draft_review_and_rollback(tmp_path,monkeypatch):
    from datetime import datetime,timezone,timedelta
    monkeypatch.setattr(storage,"LOCAL",tmp_path)
    storage.init()
    c=TestClient(app.app)
    for i,role in enumerate(["generate","calibration","final"]):
        timestamp=datetime.now(timezone.utc)
        frames=[dict(timestamp=(timestamp+timedelta(seconds=j*.1)).isoformat(),hands=f["hands"]) for j,f in enumerate(clip(.045+i*.001,.3+i*.1))]
        # Use actual frame timestamps and grouping; fixture geometry only.
        import json
        from src.vision import features,SCHEMA
        rid=str(i)
        with storage.db() as db:
            for j,f in enumerate(frames):
                db.execute("INSERT INTO frames VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,?)",("P","S",rid,"А",f["timestamp"],1,'["Right"]',"static",j,json.dumps(features(f["hands"]).tolist()),"accepted",SCHEMA,json.dumps(f["hands"])))
        assert calibration.batch(calibration.Batch(ids=[rid],action=role))[rid]=="ok"
    assert calibration.batch(calibration.Batch(ids=["2"],action="generate"))["2"]!="ok"
    assert calibration.batch(calibration.Batch(ids=["0"],action="generate"))["0"]=="ok"
    assert calibration.batch(calibration.Batch(ids=["0"],action="approve"))["0"]=="ok"
    with storage.db() as db:
        assert db.execute("SELECT count(*) FROM prototypes").fetchone()[0]==1
        assert db.execute("SELECT json_extract(meta,'$.session_id') FROM prototypes").fetchone()[0]=="S"
    report=calibration.compare("P","recording")
    assert [c["recording_id"] for c in report["cases"]]==["1"]
    assert "hybrid" in report["metrics"]
    assert "hybrid" not in calibration.compare("P","session")["metrics"]
    rules=calibration.settings("P","apply","А",.89,.05)
    assert decision([dict(label="А",score=.86,kind="static")],rules)["reason"]=="LOW_SIMILARITY"
    assert calibration.settings("P","restore")=={}


def test_one_lead_flip_preserves_window(monkeypatch):
    from src import recognition
    frames=clip(.04,.3)
    hand=frames[0]["hands"]
    templates=[dict(id=l,label=l,kind="static",hands=1,prototype=l) for l in "АМ"]
    tick=[0]
    def similarity(snapshot,prototype,dynamic):
        high=(prototype=="А") != (tick[0]==3)
        return (.98 if high else .85),{}
    monkeypatch.setattr(recognition,"compare",similarity)
    engine=Recognizer()
    emitted=[]
    for i in range(13):
        tick[0]=i
        r=engine.update(i/10,hand,templates)
        if i==3:assert r["usable_frames"]==4
        if r["label"]:emitted.append(r["label"])
    assert emitted==["А"]
