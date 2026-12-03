"""Evaluate reviewed prototypes against manually labeled, independent local video intervals."""
import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
import sys
from time import perf_counter
import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import storage, template_store
from src.templates import CFG, decision, rank
from src.recognition import replay

METHODS=("coordinates","weighted","dtw","temporal")


def evaluate(manifest,templates):
    if not templates:raise ValueError("Enable reviewed templates before evaluation.")
    if not manifest:raise ValueError("Provide labeled held-out clips.")
    enrolled={t["label"] for t in templates}
    reference_files={t["digest"] for t in templates}
    rows=[];intervals={}
    for case in manifest:
        path=Path(case["path"])
        digest=template_store.file_hash(path)
        start,end=float(case["start"]),float(case["end"])
        if digest in reference_files:raise ValueError("Reference video reused for testing: "+str(path))
        if any(start<b and a<end for a,b in intervals.get(digest,[])):raise ValueError("Overlapping evaluation cases")
        intervals.setdefault(digest,[]).append((start,end))
        label=case["label"]
        if label not in enrolled|{"unknown"}:raise ValueError("Unenrolled reference label: "+label)
        frames=template_store.extract(path,start,end)
        rows.append(dict(**case,digest=digest,methods=compare_methods(frames,templates)))
    return summarize(rows,templates)


def compare_methods(frames,templates):
    results={}
    for method in METHODS:
        clock=perf_counter()
        scores=replay(frames,templates) if method=="temporal" else decision(rank(frames,templates,method))
        results[method]=dict(**scores,match_ms=(perf_counter()-clock)*1000)
    return results


def evaluate_recordings(templates):
    """Retrospective replay of retained static collector frames, at their original times."""
    if not templates:raise ValueError("Enable reviewed prototypes before evaluation.")
    enrolled={t["label"] for t in templates}
    used={t.get("recording_id") for t in templates}
    trials={}
    with storage.db() as c:
        for r in c.execute("SELECT * FROM frames WHERE recording_id NOT IN (SELECT recording_id FROM recording_roles WHERE role IN ('enroll','final')) ORDER BY recording_id,frame_index"):
            rid=r["recording_id"]
            if rid in used:continue
            case=trials.setdefault(rid,dict(recording_id=rid,signer=r["participant_id"],
                original_label=r["label"],label=r["label"] if r["label"] in enrolled else "unknown",frames=[]))
            case["frames"].append(dict(t=datetime.fromisoformat(r["timestamp"]).timestamp(),hands=json.loads(r["original"])))
    if not trials:raise ValueError("No independent recordings available.")
    for case in trials.values():case["methods"]=compare_methods(case.pop("frames"),templates)
    return dict(scope="retrospective sparse collector frames",**summarize(list(trials.values()),templates))


def summarize(rows,templates,methods=METHODS):
    truth=[r["label"] for r in rows]
    labels=sorted({t["label"] for t in templates}|set(truth)|{"unknown"})
    if any(len(v.get("events",[]))>1 for r in rows for v in r["methods"].values()):labels.append("multiple")
    metrics={}
    for method in methods:
        results=[r["methods"][method] for r in rows]
        # A one-character trial with multiple emissions is a substitution/error.
        pred=["multiple" if len(r.get("events",[]))>1 else r["label"] or "unknown" for r in results]
        unknown=[p for y,p in zip(truth,pred) if y=="unknown"]
        fpr=sum(p!="unknown" for p in unknown)/len(unknown) if unknown else None
        precision,recall,_,support=precision_recall_fscore_support(truth,pred,labels=labels,zero_division=0)
        known=[(y,r) for y,r in zip(truth,results) if y!="unknown"]
        metrics[method]=dict(per_character={l:dict(precision=float(p) if l in pred else None,
            recall=float(r) if n else None,support=int(n)) for l,p,r,n in zip(labels,precision,recall,support)},
            top3=sum(any(s["label"]==y for s in r.get("scores",[])[:3]) for y,r in known)/len(known) if known else None,
            accuracy=accuracy_score(truth,pred),
            macro_f1=f1_score(truth,pred,labels=sorted(set(truth)|set(pred)),average="macro",zero_division=0),
            confusion=confusion_matrix(truth,pred,labels=labels).tolist(),
            unknown_rejection=None if fpr is None else 1-fpr,false_positive_rate=fpr,
            mean_match_ms=float(np.mean([r["match_ms"] for r in results])))
    reference_signers={t["signer"] for t in templates if t.get("signer")}
    for row in rows:
        row["signer_overlap"]=(row["signer"] in reference_signers
            if row.get("signer") and all(t.get("signer") for t in templates) else None)
    return dict(config=CFG,labels=labels,templates=[{k:t.get(k) for k in ("id","label","digest","signer","reviewed")} for t in templates],
                counts=dict(Counter(truth)),metrics=metrics,cases=rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--recordings",action="store_true",help="Replay existing SQLite frame recordings")
    parser.add_argument("manifest",type=Path,nargs="?");parser.add_argument("output",type=Path)
    args=parser.parse_args();storage.init()
    if args.recordings:
        if args.manifest:parser.error("Use a manifest or --recordings.")
        report=evaluate_recordings(template_store.enabled())
    else:
        if not args.manifest:parser.error("Provide a manifest or --recordings.")
        cases=json.loads(args.manifest.read_text())
        for case in cases:case["path"]=str(args.manifest.parent/case["path"])
        report=evaluate(cases,template_store.enabled())
    if not args.recordings:
        active=template_store.enabled()
        unique={}
        for t in active:unique.setdefault(t["label"],t)
        if len(unique)<len(active):
            report["single_reference_metrics"]=evaluate(cases,list(unique.values()))["metrics"]
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    storage.event("template_evaluation",dict(scope=report.get("scope","held-out manifest"),counts=report["counts"],
        metrics=report["metrics"],labels=report["labels"],templates=report["templates"]))
