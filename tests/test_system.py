import json
import subprocess
import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
import app
from src import storage, ml
from src.vision import features, DIM, ROOT
from src.nlp import Language, aligned, distance, experiment, metrics, tokens


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(storage,"LOCAL",tmp_path)
    storage.init()
    return TestClient(app.app)


def hand(offset=0,variant=0):
    p=np.arange(63,dtype=float).reshape(21,3)/100
    p[5:12,1]+=variant
    return dict(points=(p+offset).tolist(),side="Right")


def test_features():
    f=features([hand()])
    assert f.shape==(DIM,) and f[65]==0
    np.testing.assert_allclose(f,features([hand(2)]),atol=1e-12)
    h=hand();h["points"]=(np.array(h["points"])*2).tolist()
    np.testing.assert_allclose(f,features([h]))
    assert features([hand(),hand(1)])[65]==1
    np.testing.assert_equal(features([hand(),hand(1)]),features([hand(1),hand()]))
    with pytest.raises(ValueError):features([dict(side="Right",points=[[0,0,0]])])


def test_text():
    engine=Language(["Сайн байна уу","Би сургуульд явна","Сайн байна уу"])
    assert tokens(" Өө, ҮҮ! Е\u0308 ")==["өө","үү","ё"]
    assert distance("сургуль","сургууль")==1
    assert engine.tri["сайн","байна","уу"]==2 and engine.bi["сайн","байна"]==2
    assert engine.grams["^^с"]==3
    assert engine.analyze("САЙН БАЙНА")["suggestions"][0][0]=="уу"
    assert engine.correct("БИ СУРГУЛЬД ЯВНА!")=="БИ СУРГУУЛЬД ЯВНА!"
    assert engine.correct("ӨВӨРМӨЦ")=="ӨВӨРМӨЦ"
    assert Language([]).analyze("ӨҮ")["related"]==[]
    assert metrics("ААВ","АВ")["cer"]==pytest.approx(1/3)
    assert metrics("А Б","А Б В")["wer"]==.5
    assert (None,"в") in aligned(["а"],["а","в"])
    e=experiment(engine,"Би сургуульд явна","Би сургульд явна")
    assert e["raw"]["cer"]>0 and e["context"]["correction_precision"]==1


def test_api_empty(client):
    s=client.get("/api/state").json()
    assert len(s["cards"])==35 and s["report"]=={} and s["recordings"]==[]
    assert client.get("/").status_code==200
    assert client.post("/api/train").status_code==422
    assert client.post("/api/practice?level=word").status_code==422
    assert client.post("/api/frame",content=b"bad").status_code==422
    jpeg=cv2.imencode(".jpg",np.zeros((128,128,3),np.uint8))[1].tobytes()
    r=client.post("/api/frame",content=jpeg)
    assert r.status_code==200 and r.json()["hands"]==[] and r.json()["scores"]==[]
    assert client.post("/api/sessions",json={"raw":"ААВ"}).status_code==200
    assert TestClient(app.app).get("/api/research").json()["sessions"][0]["raw"]=="ААВ"


def payload(person,label):
    return dict(participant=person,session="s1",label=label,frames=[
        dict(timestamp="2026-01-02T00:00:00Z",hands=[hand(0,i+.1*(label=="Б"))]) for i in [0,.15,.15]])


def test_record_validation(client):
    p=payload("p1","А")
    p["frames"][0]["hands"]*=2
    assert client.post("/api/recordings",json=p).status_code==422
    p["label"]="Ё"
    assert client.post("/api/recordings",json=p).status_code==422
    assert client.get("/api/state").json()["recordings"]==[]


def test_group_training(client):
    for person in ("p1","p2","p3","p4"):
        for l in "АБ":
            r=client.post("/api/recordings",json=payload(person,l))
            assert r.json()["accepted"]==2
    X,y,p,ids=ml.dataset()
    dev,test,folds,unit=ml.partitions(y,p,ids,42)
    assert unit=="participant" and set(p[dev]).isdisjoint(p[test])
    for a,b in folds:
        assert set(p[a]).isdisjoint(p[b]) and set(ids[a]).isdisjoint(ids[test])
    dev,test,folds,unit=ml.partitions(y,np.array(["p"]*len(y)),ids,42)
    assert unit=="recording" and set(ids[dev]).isdisjoint(ids[test])
    report=client.post("/api/train").json()
    assert set(report["models"])=={"RF","KNN","SVM"}
    for model in report["models"]:
        scores,scale=ml.predict([hand()],model)
        assert scores and scale in {"margin","vote"}
    task=client.post("/api/practice?level=letter&label=А&model=RF").json()
    result=client.post("/api/practice/"+task["id"],json={"raw":"Б"}).json()
    assert not result["baseline"]["exact"]
    assert client.post("/api/practice/"+task["id"],json={"raw":"А"}).status_code==422
    assert "feature_schema_version" in client.get("/api/export").text


def test_stability():
    subprocess.run(["node",str(ROOT/"tests/stability.mjs")],check=True)


def test_references_import_and_corpus(client,tmp_path,monkeypatch):
    monkeypatch.setattr(app,"local",tmp_path)
    monkeypatch.setattr(app,"engine",Language(["Сайн байна уу"]))
    for d in ("corpus","references"): (tmp_path/d).mkdir()
    image=cv2.imencode(".png",np.zeros((4,4,3),np.uint8))[1].tobytes()
    assert client.put("/api/reference/А",content=image).status_code==200
    assert client.get("/api/state").json()["cards"]["А"]["asset"].endswith(".png")
    assert client.post("/api/corpus?format=csv",content="missing\nАав").status_code==422
    assert client.post("/api/corpus?format=csv",content="text\nНогоон өвс").status_code==200
    assert "ногоон" in json.loads((tmp_path/"corpus.json").read_text())["vocabulary"]
    r=client.post("/api/evaluation",json=dict(reference="Ногоон өвс",raw="Ногон өвс",source="synthetic"))
    assert r.json()["training_overlap"] and r.json()["source"]=="synthetic"


def test_retry_delete_schema(client):
    p=payload("p1","А")
    p["recording_id"]="a"*32
    for _ in range(2):assert client.post("/api/recordings",json=p).json()["accepted"]==2
    path="/api/recordings/"+p["recording_id"]
    rows=client.get(path).json()
    assert len(rows)==2
    assert client.delete(path+"?sample="+str(rows[0]["sample_id"])).is_success
    assert len(client.get(path).json())==1
    assert client.delete(path).is_success
    assert not client.get(path).json()
    run=storage.LOCAL/"models"/"bad"
    run.mkdir(parents=True)
    (run.parent/"current").write_text("bad")
    (run/"report.json").write_text('{"schema":"obsolete"}')
    assert client.get("/api/state").json()["model_issue"]


def test_context_changes_ranking():
    lm=Language(["Би тал харна"]*4+["Мал ирнэ"]*5)
    assert lm.correct("Би сал","context")=="Би тал"
    assert lm.correct("Би сал","frequency")=="Би мал"
    assert lm.analyze("Би тал")["related"][0][1]>0
    assert lm.correct("Би тал","context")=="Би тал"
