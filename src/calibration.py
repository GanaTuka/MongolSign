"""Recording-level exploratory comparisons; final-role recordings are never opened here."""
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from time import perf_counter
from uuid import uuid4
import numpy as np
from fastapi import APIRouter
from typing import Literal
from pydantic import BaseModel, Field
from . import storage, template_store as store
from .templates import CFG
from .recognition import replay

router=APIRouter(prefix="/api/calibration")
Profile=Literal["general","personal","hybrid"]


def library(templates,profile,participant):
    selected=[]
    for t in templates:
        local=bool(t.get("recording_id") or t.get("signer") and not (t.get("asset") or "").startswith("/references/pilot/"))
        if local and (profile=="general" or not participant or t.get("signer")!=participant):continue
        if not local and profile=="personal":continue
        selected.append(dict(t,source_type="local" if local else "publisher"))
    return selected


def rules(participant):
    with storage.db() as c:
        row=c.execute("SELECT payload FROM events WHERE kind='hybrid_settings' AND json_extract(payload,'$.participant')=? ORDER BY id DESC LIMIT 1",(participant,)).fetchone()
    return json.loads(row[0])["rules"] if row else {}


class Batch(BaseModel):
    ids:list[str]=Field(min_length=1,max_length=300)
    action:Literal["enroll","calibration","final","generate","approve"]


@router.post("/batch")
def batch(request:Batch):
    outcomes={}
    for rid in dict.fromkeys(request.ids):
        try:
            with storage.db() as c:
                c.execute("BEGIN IMMEDIATE")
                record=c.execute("SELECT label FROM frames WHERE recording_id=?",(rid,)).fetchone()
                if not record:
                    raise ValueError("Missing recording")
                if record[0]=="unknown" and request.action not in ("calibration","final"):raise ValueError("Unknown is evaluation-only")
                role=c.execute("SELECT role FROM recording_roles WHERE recording_id=?",(rid,)).fetchone()
                proto=c.execute("SELECT * FROM prototypes WHERE json_extract(meta,'$.recording_id')=?",(rid,)).fetchone()
                if request.action in ("calibration","final","enroll"):
                    if (proto and request.action!="enroll") or (role and role[0]!=request.action):
                        raise ValueError("Already assigned; partitions are locked")
                    c.execute("INSERT OR IGNORE INTO recording_roles VALUES(?,?)",(rid,request.action))
                else:
                    if role and role[0]!="enroll":raise ValueError("Reserved recording")
                    c.execute("INSERT OR IGNORE INTO recording_roles VALUES(?,'enroll')",(rid,))
                    if request.action=="approve":
                        if not proto:raise ValueError("Generate and inspect draft first")
                        meta=json.loads(proto["meta"])
                        if meta["status"]=="draft":
                            meta.update(status="enabled",reviewed=storage.now(),review="Participant label reviewed in batch")
                            c.execute("UPDATE prototypes SET meta=?,revision=? WHERE id=?",(json.dumps(meta),uuid4().hex,proto["id"]))
                        elif meta["status"] not in ("enabled","validated"):raise ValueError("Review this disabled prototype individually")
            if request.action=="generate":store.from_recording(rid)
            outcomes[rid]="ok"
        except (ValueError,KeyError,TypeError) as exc:outcomes[rid]=str(exc)
    return outcomes


@router.get("/roles")
def roles():
    with storage.db() as c:return dict(c.execute("SELECT * FROM recording_roles"))


def distribution(values):
    if not values:return None
    return dict(n=len(values),mean=float(np.mean(values)),median=float(np.median(values)),min=min(values),max=max(values))


@router.post("/compare")
def compare(participant:str,group:Literal["recording","session","participant"]="recording",draft_preview:bool=False):
    from scripts.evaluate_templates import summarize
    active=store.enabled()
    if draft_preview:
        with storage.db() as c:
            for row in c.execute("""SELECT p.* FROM prototypes p JOIN recording_roles r
                    ON r.recording_id=json_extract(p.meta,'$.recording_id') WHERE r.role='enroll'
                    AND json_extract(p.meta,'$.status')='draft'"""):
                meta=json.loads(row["meta"])
                if store.eligible(meta) and meta["schema"]==store.SCHEMA:
                    active.append(dict(meta,id=row["id"],prototype={k:np.asarray(v) for k,v in json.loads(row["prototype"]).items()}))
    templates=library(active,"hybrid",participant)
    with storage.db() as c:
        rows=c.execute("""SELECT f.* FROM frames f JOIN recording_roles r USING(recording_id)
            WHERE r.role='calibration' AND participant_id=? ORDER BY recording_id,frame_index""",(participant,)).fetchall()
        enrollment=c.execute("""SELECT recording_id,session_id,original FROM frames WHERE recording_id IN
            (SELECT json_extract(meta,'$.recording_id') FROM prototypes) ORDER BY frame_index""").fetchall()
    def signature(seq):
        return hashlib.sha256(json.dumps([json.loads(x["original"]) for x in seq],sort_keys=True).encode()).digest()
    enrolled=defaultdict(list)
    for row in enrollment:enrolled[row["recording_id"]].append(row)
    signatures={rid:signature(seq) for rid,seq in enrolled.items()}
    trials=defaultdict(list)
    for row in rows:trials[row["recording_id"]].append(row)
    if not trials:raise ValueError("Шалгалт тохируулгын бичлэг сонгоно уу.")
    cases=[];skipped={}
    for rid,trial in trials.items():
        row=trial[0];digest=signature(trial)
        train=[t for t in templates if not t.get("recording_id") or
               (t["recording_id"]!=rid and t["recording_id"] in enrolled and signatures[t["recording_id"]]!=digest
                and (group!="session" or (t["signer"],enrolled[t["recording_id"]][0]["session_id"])!=(participant,row["session_id"]))
                and (group!="participant" or t["signer"]!=participant))]
        pub=[t for t in train if t["source_type"]=="publisher"]
        loc=[t for t in train if t["source_type"]=="local"]
        methods={"publisher":(pub,"nearest",False)}
        if loc:
            methods.update(personal=(loc,"nearest",False),combined=(train,"nearest",False),
                           topk=(train,"topk",False),hybrid=(train,"hybrid",False),temporal=(train,"hybrid",True))
        else:skipped["local / combined / hybrid"]="No eligible reviewed local prototypes in partition"
        frames=[dict(t=datetime.fromisoformat(x["timestamp"]).timestamp(),hands=json.loads(x["original"])) for x in trial]
        results={}
        for name,(lib,method,enhanced) in methods.items():
            start=perf_counter()
            result=replay(frames,lib,method=method,enhanced=enhanced)
            result["match_ms"]=(perf_counter()-start)*1000
            results[name]=result
        cases.append(dict(recording_id=rid,label=row["label"],signer=participant,session=row["session_id"],methods=results))
    common=set.intersection(*(set(c["methods"]) for c in cases))
    report=summarize(cases,templates,methods=sorted(common))
    for method in common:
        metrics=report["metrics"][method]
        metrics["classes"]={}
        for label in sorted({c["label"] for c in cases}-{"unknown"}):
            genuine=[];other=[];margins=[];counts=Counter();pairs=defaultdict(list)
            for c in cases:
                r=c["methods"][method];scores=r["scores"];best=r["leading"]
                target=next((s for s in scores if s["label"]==label),None)
                correct=c["label"]==label
                if target:(genuine if correct else other).append(target["score"])
                if correct:
                    counts["n"]+=1
                    if best and best["label"]==label:
                        counts["guessed"]+=1
                        if not r["label"]:counts["guessed_rejected"]+=1
                    elif best and target:
                        pairs[best["label"]].append({k:target["groups"][k]-v for k,v in best["groups"].items() if k in target["groups"]})
                    if r["label"]==label and len(r["events"])==1:counts["accepted"]+=1
                    if not r["label"]:counts["rejected"]+=1
                    if r["margin"] is not None:margins.append(r["margin"])
                elif r["label"]==label:counts["false_accept"]+=1
            n=counts["n"];neg=len(cases)-n
            metrics["classes"][label]=dict(n=n,top1=counts["guessed"]/n,correct_accept=counts["accepted"]/n,
                guessed_rejected=counts["guessed_rejected"],wrong_guess=n-counts["guessed"],wrong_confirm=n-counts["accepted"]-counts["rejected"],
                false_reject=1-counts["accepted"]/n,false_accept=counts["false_accept"]/neg if neg else None,
                genuine=distribution(genuine),impostor=distribution(other),margin=distribution(margins),
                confusions={l:dict(n=len(ds),component_delta={k:float(np.mean([d[k] for d in ds])) for k in ds[0]}) for l,ds in pairs.items()})
        known=sum(v["n"] for v in metrics["classes"].values())
        metrics["top1"]=sum(v["top1"]*v["n"] for v in metrics["classes"].values())/known if known else None
    report.update(participant=participant,group=group,skipped=skipped,scope="unreviewed draft preview" if draft_preview else "reviewed calibration",rules={},thresholds={})
    for l,v in report["metrics"].get("temporal",report["metrics"]["publisher"])["classes"].items():
        current=CFG["class_thresholds"].get(l,CFG["static_threshold"])
        # No threshold relaxation without observed negative separation and independent unknown trials.
        experiment="temporal" if "temporal" in common else "publisher"
        operating_points=[]
        for threshold in sorted({current,.80,.81,.82,.83,.84,.85}):
            for margin in (.015,CFG["margin"],.04):
                hits=false=0
                for case in cases:
                    r=case["methods"][experiment];best=r["leading"]
                    if best and best["label"]==l and best["score"]>=threshold and (r["margin"] is None or r["margin"]>=margin):
                        if case["label"]==l:hits+=1
                        else:false+=1
                operating_points.append(dict(threshold=threshold,margin=margin,true_pass=hits,false_pass=false))
        suggested=None
        reason="Requires independent genuine and unknown trials; no validated threshold change"
        if not draft_preview and "temporal" in common and v["n"]>=5 and report["counts"].get("unknown",0)>=5:
            base=next(o for o in operating_points if o["threshold"]==current and o["margin"]==CFG["margin"])
            safer=[o for o in operating_points if o["false_pass"]<=base["false_pass"] and o["true_pass"]>base["true_pass"]]
            if safer:
                best=max(safer,key=lambda o:(o["true_pass"],-o["false_pass"],o["threshold"],o["margin"]))
                suggested=best["threshold"]
                report["rules"][l]=dict(threshold=suggested,margin=best["margin"])
                reason="Exploratory geometric gate; confirm on separate final recordings"
        report["thresholds"][l]=dict(geometric_operating_points=operating_points,current=current,suggested=suggested,n=v["n"],margin=CFG["margin"],
            reason=reason)
    report["skipped"]["RF / KNN / SVM"]="Run only with >=3 enrollment performances per class and disjoint validation; current comparison is template-only."
    report["coverage"]={source:dict(Counter(t["label"] for t in templates if t["source_type"]==source)) for source in ("publisher","local")}
    storage.event("hybrid_comparison",report)
    return report


@router.post("/settings")
def settings(participant:str,action:Literal["apply","restore"],label:str="",threshold:float=0.83,margin:float=.025):
    current=rules(participant)
    if action=="restore":
        history=[r for r in storage.events("hybrid_settings") if r["participant"]==participant]
        updated=history[-1]["previous"] if history else {}
    else:
        if label not in store.ALPHABET or not 0<threshold<=1 or not 0<=margin<1:raise ValueError("Invalid threshold")
        updated={**current,label:dict(threshold=threshold,margin=margin)}
    storage.event("hybrid_settings",dict(participant=participant,rules=updated,previous=current))
    return updated
