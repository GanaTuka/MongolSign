"""Geometric fixtures test the software only. These poses are not MSL definitions."""
import json
import numpy as np
import pytest
from fastapi.testclient import TestClient
import app
from src import storage, template_store as store
from src.templates import sequence, decision, rank
from scripts.evaluate_templates import evaluate

def pose(x=.35,curl=0,side="Right"):
    p=[[x,.7,0]]
    for finger in range(5):
        for joint in range(4):
            p.append([x+(finger-2)*.035+joint*.003,.64-.008*(2-abs(2-finger))-.035*joint+curl*.022*joint**2,
                      -.004*finger+curl*.012*joint**2])
    return dict(side=side,points=p)


def clip(motion=0,curl=0,two=False,reverse=False,n=12):
    frames=[]
    for i in range(n):
        progress=(n-i-1 if reverse else i)/(n-1)
        hands=[pose(.35+motion*progress,curl)]
        if two:hands.append(pose(.72,.25,"Left"))
        frames.append(dict(t=i*.08,hands=hands))
    return frames


def prototype(label,frames,kind,count=1):
    proto,q=sequence(frames,count,kind)
    return dict(id=label,label=label,hands=count,kind=kind,prototype=proto,quality=q)


def test_software_pilot():
    static=prototype("А",clip(),"static")
    similar=prototype("Б",clip(curl=.9),"static")
    dynamic=prototype("Д",clip(.16,.4),"dynamic")
    two=prototype("В",clip(two=True),"static",2)
    templates=[static,similar,dynamic,two]
    for frames,label in [(clip(curl=.01),"А"),(clip(curl=.89),"Б"),(clip(.17,.4,n=17),"Д"),(clip(two=True),"В")]:
        result=decision(rank(frames,templates))
        assert result["label"]==label
        assert "orientation" in result["scores"][0]["groups"]
    assert not decision(rank(clip(.16,.4,reverse=True),templates))["label"]
    assert not decision(rank([dict(t=i*.1,hands=[]) for i in range(12)],templates))["label"]
    assert decision(rank(clip(),[static,dict(static,id="other",label="Б")]))["label"] is None
    assert rank(clip(two=True),[static])==[]
    assert rank(clip(),[dynamic],instant=True)==[]


def test_quality():
    frames=clip(.16)
    frames[4]["t"]=frames[3]["t"]
    with pytest.raises(ValueError):sequence(frames,1,"dynamic")
    with pytest.raises(ValueError):sequence(clip(),1,"dynamic")
    frames=clip(.16);frames[-1]["hands"]=[]
    with pytest.raises(ValueError):sequence(frames,1,"dynamic")
    frames=clip();frames[3]["hands"][0]["side"]="Left"
    with pytest.raises(ValueError):sequence(frames,1,"static")


def test_api_review_regenerate_delete(tmp_path,monkeypatch):
    monkeypatch.setitem(store.CFG,"recognition_mode","mixed")
    monkeypatch.setattr(storage,"LOCAL",tmp_path)
    storage.init()
    client=TestClient(app.app)
    with pytest.raises(ValueError):
        evaluate([{"path":str(__file__),"start":0,"end":1,"label":"А"}],
                 [{"label":"А","digest":store.file_hash(__import__("pathlib").Path(__file__))}])
    media=client.post("/api/templates/media",content=b"bad")
    assert media.status_code==422
    asset=client.post("/api/templates/media",content=b"\x00\x00\x00\x10ftypisom").json()["asset"]
    monkeypatch.setattr(store,"extract",lambda path,start,end:clip(.16,.4))
    spec=dict(asset=asset,label="Д",kind="dynamic",hands=1,source="fixture",license="unit test",start=0,end=1)
    draft=client.post("/api/templates",json=spec).json()
    ident=draft["id"]
    assert not store.enabled() and draft["status"]=="draft"
    assert client.get("/api/templates/"+ident).json()["frames"]
    assert client.post("/api/templates/"+ident+"/review?status=enabled&note=test").is_success
    match=client.post("/api/templates/match",json={"frames":clip(.17,.4)})
    assert match.json()["label"]=="Д"
    assert client.post("/api/practice?level=letter&model=template").json()["target"]=="Д"
    assert client.put("/api/templates/"+ident,json=spec).is_success
    assert not store.enabled()
    assert client.delete("/api/templates/"+ident).is_success
    assert not store.catalog()


def test_pilot_report_keeps_unknown_denominator():
    from scripts.evaluate_templates import summarize,METHODS
    tpl=prototype("А",clip(),"static")
    def row(label,frames):
        return dict(label=label,signer="evaluation",methods={
            m:dict(**decision(rank(frames,[tpl],m)),match_ms=1) for m in METHODS})
    rows=[row("А",clip(curl=.01)),row("unknown",clip(two=True))]
    report=summarize(rows,[dict(tpl,signer="reference")])
    assert not report["cases"][0]["signer_overlap"]
    assert report["metrics"]["temporal"]["confusion"]==[[1,0],[0,1]]
    assert report["metrics"]["temporal"]["false_positive_rate"]==0
    assert summarize(rows[:1],[tpl])["metrics"]["temporal"]["unknown_rejection"] is None


def test_bundled_pilot_install_and_release(tmp_path,monkeypatch):
    monkeypatch.setitem(store.CFG,"recognition_mode","mixed")
    from src import pilot
    monkeypatch.setattr(storage,"LOCAL",tmp_path)
    refs=list(pilot.install())
    assert len(refs)==5 and list(pilot.install())==[]
    assert {r["label"] for r in refs if r["kind"]=="static"}==set("АМТШ")
    enabled=store.enabled()
    client=TestClient(app.app)
    for r in refs:
        original=store.get(r["id"])["frames"]
        # Replay at webcam cadence to check data plumbing, not user accuracy.
        if r["kind"]=="dynamic":
            assert len(original)==7 and original[-1]["t"]==3
            frames=[dict(t=i*.1,hands=original[min(i//5,6)]["hands"]) for i in range(35)]
        else:
            assert len(original)==1
            frames=[dict(t=i*.1,hands=original[0]["hands"]) for i in range(10)]
        assert client.post("/api/templates/match",json={"frames":frames}).json()["label"]==r["label"]
        assert client.get(r["asset"]).is_success


def test_full_static_catalog(tmp_path,monkeypatch):
    from src import pilot
    from src.recognition import replay
    monkeypatch.setattr(storage,"LOCAL",tmp_path)
    results=pilot.install_catalog()
    assert len(results)==35 and sum(c["kind"]=="static" for c in store.ALPHABET.values())==25
    assert {l for l,r in results.items() if r=="dynamic"}==set("ДЁЗЙКӨЦЩЪЬ")
    pilot.enroll("З.gif")
    enabled=store.enabled()
    assert {t["label"] for t in enabled}==set("АГЛМНПСТУҮХШЮЯ")
    rng=np.random.default_rng(42)
    for t in enabled:
        hand=store.get(t["id"])["frames"][0]["hands"][0]
        clip=[dict(t=i*.1,hands=[dict(hand,points=(np.array(hand["points"])+
              rng.normal(0,.0004,(21,3))).tolist())]) for i in range(10)]
        result=replay(clip,enabled)
        assert [e["label"] for e in result["events"]]==[t["label"]]
    reviewed=enabled[0]
    client=TestClient(app.app)
    client.post("/api/templates/"+reviewed["id"]+"/review",params=dict(status="needs_improvement",note="check"))
    second=pilot.install_catalog()
    assert not any(r.startswith("generated") for r in second.values())
    pilot.install_catalog(rebuild=True)
    assert store.get(reviewed["id"])["status"]=="needs_improvement"
    assert len(store.catalog())==24
    monkeypatch.setitem(store.ALPHABET["А"],"sha256","incorrect")
    assert pilot.install_catalog()["А"].startswith("failed: Reference SHA")
    monkeypatch.setitem(store.ALPHABET["А"],"reference_file","missing.JPG")
    assert pilot.install_catalog()["А"].startswith("failed:")


def test_same_performance_counts_once(monkeypatch):
    from src.templates import aggregate
    monkeypatch.setitem(store.CFG,"aggregation_k",2)
    rows=[dict(id=str(i),score=s,performance=d) for i,(s,d) in enumerate([(.95,"x"),(.95,"x"),(.75,"y")])]
    assert aggregate([rows])[0]["score"]==pytest.approx(.85)


def test_guided_hold_to_live_and_duplicate_protection(tmp_path,monkeypatch):
    from datetime import datetime,timezone,timedelta
    from uuid import uuid4
    monkeypatch.setattr(storage,"LOCAL",tmp_path)
    storage.init()
    c=TestClient(app.app)
    start=datetime.now(timezone.utc)
    hands=clip()[0]["hands"]
    frames=[dict(hands=hands,timestamp=(start+timedelta(seconds=i/10)).isoformat()) for i in range(25)]
    frames[0]["hands"]=[]
    payload=dict(participant="P",session="S",label="В",enrollment=True,frames=frames)
    def capture():
        rid=uuid4().hex
        res=c.post("/api/recordings",json=dict(payload,recording_id=rid))
        assert res.json()["accepted"]==24
        return c.post("/api/templates/recording/"+rid)
    draft=capture().json()
    assert draft["status"]=="draft" and draft["quality"]["representative_index"]<24
    assert not store.enabled()
    assert c.post("/api/templates/"+draft["id"]+"/review",params=dict(status="enabled",note="software fixture",revision=draft["revision"])).is_success
    stream=[dict(t=i*.1,hands=hands) for i in range(12)]
    res=c.post("/api/templates/match?profile=hybrid&participant=P",json=dict(frames=stream)).json()
    assert [r["label"] for r in res["events"]]==["В"]
    assert capture().status_code==422
    assert len(store.catalog())==1
    with storage.db() as db:
        assert db.execute("SELECT count(*) FROM recording_roles WHERE role='enroll'").fetchone()[0]==2
        assert db.execute("SELECT count(*) FROM frames").fetchone()[0]==48
