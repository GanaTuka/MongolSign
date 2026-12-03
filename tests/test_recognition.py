"""Pilot reference replays verify behavior and compatibility, not signer accuracy."""
from copy import deepcopy
import numpy as np
import pytest
from fastapi.testclient import TestClient
import app
from src import storage, pilot, template_store
from src.recognition import Recognizer
from src.templates import CFG, SCHEMA


@pytest.fixture(scope="module")
def pilot_data(tmp_path_factory):
    old_mode=CFG["recognition_mode"]
    CFG["recognition_mode"]="mixed"
    original=storage.LOCAL
    storage.LOCAL=tmp_path_factory.mktemp("pilot")
    try:
        list(pilot.install())
        templates=template_store.enabled()
        hands={t["label"]:[f["hands"] for f in template_store.get(t["id"])["frames"]] for t in templates}
        yield templates,hands
    finally: storage.LOCAL=original;CFG["recognition_mode"]=old_mode


def run(templates,seq):
    engine=Recognizer()
    return [engine.update(i*.1,h,templates) for i,h in enumerate(seq)]


def emitted(results):
    return [r["label"] for r in results if r["label"]]


def anim(h,indices=range(7)):
    return [h["З"][i] for i in indices for _ in range(3)]


def shifted(h,offset,noise=0,seed=0):
    h=deepcopy(h)
    for hand in h:
        p=np.array(hand["points"]);p[:,0]+=offset
        p+=np.random.default_rng(seed).normal(0,noise,p.shape)
        hand["points"]=p.tolist()
    return h


@pytest.mark.parametrize("letter",list("АМТШ"))
def test_noisy_static_entrance_exit_without_release(pilot_data,letter):
    ts,h=pilot_data;pose=h[letter][0]
    entering=[shifted(pose,x) for x in [.10,.07,.04]]
    hold=[shifted(pose,0,.0008,i) for i in range(18)]
    rows=run(ts,entering+hold+entering[::-1]+[[]]*4)
    assert emitted(rows)==[letter]
    assert emitted(rows[:len(entering)+len(hold)])==[letter]
    assert rows[-1]["confirmed"]["label"]==letter and rows[-1]["leading"] is None


def test_gap_repeat_and_switch(pilot_data):
    ts,h=pilot_data;m=h["М"][0];t=h["Т"][0]
    rows=run(ts,[m]*8+[[]]+[m]*8+[t]*9+[[]]*4+[t]*10)
    assert emitted(rows)==["М","Т","Т"]
    assert rows[0]["leading"]["label"]=="М" and rows[0]["label"] is None
    assert rows[0]["threshold"]==CFG["static_threshold"]
    assert rows[0]["reason"]=="UNSTABLE_POSE"
    assert rows[0]["runner_up"] and rows[0]["prototype_id"] and rows[0]["leading"]["groups"]


@pytest.mark.parametrize("count",[2,3,4,5,6])
def test_partial_motion(pilot_data,count):
    ts,h=pilot_data;seq=anim(h,range(count))+[h["З"][count-1]]*10+[[]]*4
    rows=run(ts,seq)
    assert not emitted(rows)
    assert any(r["reason"] in {"INCOMPLETE_MOTION","INSUFFICIENT_MOTION","INSUFFICIENT_FRAMES"} for r in rows)


def test_reverse_motion(pilot_data):
    ts,h=pilot_data;rows=run(ts,anim(h,reversed(range(7)))+[[]]*4)
    assert not emitted(rows)
    assert any(d["reason"]=="REVERSED_MOTION" for r in rows for d in r.get("dynamic_candidates",[]))


def test_motion_endpoints_and_transitions(pilot_data):
    ts,h=pilot_data
    poses=[h["А"][0]]*10+anim(h)+[h["З"][-1]]*10+[h["Ш"][0]]*10
    rows=run(ts,poses)
    assert emitted(rows)==["А","З","Ш"]
    assert emitted(run(ts,anim(h)+[[]]*5))==["З"]
    mirrored=anim(h)+[h["З"][-1]]*10
    mirrored=[[dict(side="Right",points=[[1-x,y,z] for x,y,z in hands[0]["points"]])] for hands in mirrored]
    assert emitted(run(ts,mirrored))==["З"]


def test_wrong_hand_count_unknown_and_compatibility(pilot_data):
    ts,h=pilot_data
    assert all(t["schema"]==SCHEMA=="prototype-v1" for t in ts)
    assert not emitted(run(ts,[[*h["М"][0],*h["Т"][0]]]*12))
    assert run(ts,[[*h["М"][0],*h["Т"][0]]])[0]["reason"]=="HAND_COUNT_MISMATCH"
    closed=deepcopy(h["А"][0]);closed[0]["points"][4][1]=-1
    assert run(ts,[closed])[0]["reason"]=="INVALID_LANDMARKS"
    # Deliberate neutral pose here is an unenrolled valid gesture (with only М and Т enabled).
    subset=[t for t in ts if t["label"] in "МТ"]
    assert emitted(run(subset,[h["М"][0]]*8+[h["А"][0]]*9+[h["М"][0]]*9))==["М","М"]


def test_live_api_diagnostics_and_stream_isolation(pilot_data,monkeypatch):
    ts,h=pilot_data;monkeypatch.setattr(app,"detect",lambda data:h["Т"][0])
    jpeg=(app.ROOT/"assets/references/pilot/Т.JPG").read_bytes()
    client=TestClient(app.app)
    def request(stream,t):
        r=client.post("/api/frame",params={"model":"template","stream_id":stream,"t":t},content=jpeg)
        assert r.is_success
        return r.json()["template"]
    rows=[request("steady",i*.1) for i in range(10)]
    assert emitted(rows)==["Т"]
    other=request("separate",0.)
    assert other["label"] is None and other["confirmed"] is None and other["leading"]["label"]=="Т"


def test_reframed_m_geometry(pilot_data,monkeypatch):
    import cv2
    from src.vision import detect,ROOT
    ts,_=pilot_data
    image=cv2.imread(str(ROOT/"assets/references/pilot/М.JPG"))
    frame=np.full((480,640,3),200,np.uint8)
    frame[40:440,142:498]=cv2.resize(image,(356,400))
    hands=detect(cv2.imencode(".jpg",frame)[1].tobytes())
    current=run(ts,[hands]*10)
    assert emitted(current)==["М"]
    monkeypatch.setitem(CFG,"static_spread_weight",0)
    previous=run(ts,[hands]*10)
    assert current[-1]["margin"]>previous[-1]["margin"]
    assert previous[-1]["reason"]=="AMBIGUOUS_CANDIDATES"
