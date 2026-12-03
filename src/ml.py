import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4
import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, balanced_accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import GroupKFold, GroupShuffleSplit, StratifiedKFold
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from . import storage
from .vision import ROOT, SCHEMA, features


def dataset():
    with storage.db() as c:
        rows = c.execute("SELECT * FROM frames WHERE recording_id NOT IN (SELECT recording_id FROM recording_roles WHERE role IN ('calibration','final')) ORDER BY recording_id,frame_index").fetchall()
    eligible = storage.cards()
    recordings = {}
    for r in rows:
        if eligible.get(r["label"],{}).get("kind") != "static":
            continue
        if r["feature_schema_version"] != SCHEMA or r["quality_status"] != "accepted":
            raise ValueError(f"Хуучин эсвэл хүчингүй кадр {r['sample_id']}")
        try:
            hands = json.loads(r["original"])
            vector = features(hands)
        except (KeyError,IndexError,TypeError,ValueError) as exc:
            raise ValueError(f"Гэмтсэн кадр {r['sample_id']}. Шалгаж устгана уу.") from exc
        if len(hands) != eligible[r["label"]]["hands"]:
            raise ValueError("Бичлэгийн гарын тоо тохирохгүй.")
        recordings.setdefault(r["recording_id"],[]).append((vector,r))
    X,y,p,ids = [],[],[],[]
    for rid, samples in recordings.items():
        if len(samples)<2:
            continue
        # One actual pose nearest the recording median gives each performance equal weight.
        matrix = np.stack([f for f,r in samples])
        index = np.linalg.norm(matrix-np.median(matrix,axis=0),axis=1).argmin()
        r = samples[index][1]
        X.append(matrix[index]); y.append(r["label"]); p.append(r["participant_id"]); ids.append(rid)
    return tuple(np.asarray(a) for a in (X,y,p,ids))


def partitions(y, people, ids, seed):
    labels = set(y)
    if len(labels) < 2 or min((y==k).sum() for k in labels) < 3:
        raise ValueError("Дор хаяж хоёр үсэгт тус бүр гурван бие даасан бичлэг хэрэгтэй.")
    idx = np.arange(len(y))
    # Try participant isolation for both outer and inner folds.
    if len(set(people)) >= 3:
        outer = GroupShuffleSplit(48,test_size=max(1,round(len(set(people))*.2)),random_state=seed)
        for dev,test in outer.split(idx,y,people):
            if set(y[test]) != labels or set(y[dev]) != labels:
                continue
            inner = GroupKFold(min(5,len(set(people[dev]))))
            folds = [(dev[a],dev[b]) for a,b in inner.split(dev,y[dev],people[dev])]
            if all(set(y[a]) == set(y[b]) == labels for a,b in folds):
                return dev,test,folds,"participant"
    count = min((y==k).sum() for k in labels)
    dev,test = next(StratifiedKFold(min(5,count),shuffle=True,random_state=seed).split(idx,y))
    count = min((y[dev]==k).sum() for k in labels)
    folds = [(dev[a],dev[b]) for a,b in StratifiedKFold(min(5,count),shuffle=True,random_state=seed).split(dev,y[dev])]
    return dev,test,folds,"recording"


def train():
    X,y,p,ids = dataset()
    cfg = json.loads((ROOT/"config/models.json").read_text())
    seed = cfg["seed"]
    dev,test,folds,unit = partitions(y,p,ids,seed)
    labs = sorted(set(y))
    knn = dict(cfg["KNN"])
    knn["n_neighbors"] = min(knn["n_neighbors"], min(len(a) for a,b in folds))
    models = {"RF":RandomForestClassifier(random_state=seed,**cfg["RF"]),
              "SVM":make_pipeline(StandardScaler(),SVC(**cfg["SVM"])),
              "KNN":make_pipeline(StandardScaler(),KNeighborsClassifier(**knn))}
    report = {"schema":SCHEMA,"labels":labs,"unit":unit,"config":cfg,"folds":[
        {"train":ids[a].tolist(),"valid":ids[b].tolist()} for a,b in folds],
        "test_ids":ids[test].tolist(),"models":{},"created":storage.now()}
    validation = {}
    for name,est in models.items():
        scores,times = [],[]
        for a,b in folds:
            est.fit(X[a],y[a])
            start = perf_counter()
            pred = [est.predict(row[None,:])[0] for row in X[b]]
            times.append((perf_counter()-start)*1000/len(b))
            scores.append(f1_score(y[b],pred,average="macro"))
        validation[name] = (float(np.mean(scores)),float(np.mean(times)))
    report["default"] = max(models,key=lambda n:(round(validation[n][0],4),-validation[n][1]))
    for name,est in models.items():
        start = perf_counter()
        est.fit(X[dev],y[dev])
        seconds = perf_counter()-start
        pred = est.predict(X[test])
        metrics = classification_report(y[test],pred,labels=labs,output_dict=True,zero_division=0)
        report["models"][name] = dict(validation_f1=validation[name][0],latency_ms=validation[name][1],
            seconds=seconds,accuracy=accuracy_score(y[test],pred),balanced=balanced_accuracy_score(y[test],pred),
            classes=len(labs),metrics=metrics,confusion=confusion_matrix(y[test],pred,labels=labs).tolist(),
            predictions=list(zip(ids[test].tolist(),y[test].tolist(),pred.tolist())))
    run = storage.LOCAL/"models"/uuid4().hex
    run.mkdir(parents=True)
    for name,model in models.items():
        file = run/(name+".joblib")
        joblib.dump({"schema":SCHEMA,"model":model},file)
        report["models"][name]["bytes"] = file.stat().st_size
    (run/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    pointer = run.parent/(run.name+".tmp")
    pointer.write_text(run.name)
    pointer.replace(run.parent/"current")
    return report


def registry():
    pointer = storage.LOCAL/"models/current"
    if not pointer.exists():
        return None,{}
    run = pointer.parent/pointer.read_text()
    report = json.loads((run/"report.json").read_text())
    if report["schema"] != SCHEMA:
        raise ValueError("Моделийн шинжийн хувилбар зөрсөн. Дахин сургана уу.")
    return run,report


from functools import lru_cache


@lru_cache(maxsize=6)
def load_model(file):
    bundle = joblib.load(file)
    if bundle["schema"] != SCHEMA:
        raise ValueError("Моделийн схем тохирохгүй.")
    return bundle["model"]


def predict(hands,name=None):
    run,report = registry()
    if not run or len(hands) not in (1,2):
        return [],None
    name = name or report["default"]
    if name not in report["models"]:
        raise ValueError("Модел олдсонгүй.")
    model = load_model(run/(name+".joblib"))
    x = features(hands)[None,:]
    if name == "SVM":
        decision = model.decision_function(x)[0]
        scores = [-decision,decision] if np.ndim(decision)==0 else decision
        scale = "margin"
    else:
        scores = model.predict_proba(x)[0]
        scale = "vote"
    catalog = storage.cards()
    ranks = sorted(zip(model.classes_,scores),key=lambda item:-item[1])
    # Never promote a lower-ranked class when the winning class needs another hand count.
    if any(catalog.get(ranks[0][0],{}).get(k)!=v for k,v in (("hands",len(hands)),("kind","static"))):
        return [],scale
    return [dict(label=l,score=float(v)) for l,v in ranks[:3]],scale
