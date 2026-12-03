"""Evaluate reviewed prototypes against manually labeled, independent local video intervals."""
import argparse
import json
from collections import Counter
from pathlib import Path
import sys
from time import perf_counter
import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import storage, template_store
from src.templates import CFG, decision, rank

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
        result={}
        for method in METHODS:
            clock=perf_counter()
            scores=decision(rank(frames,templates,method))
            result[method]=dict(**scores,match_ms=(perf_counter()-clock)*1000)
        rows.append(dict(**case,digest=digest,methods=result))
    return summarize(rows,templates)


def summarize(rows,templates):
    truth=[r["label"] for r in rows]
    labels=sorted({t["label"] for t in templates}|set(truth)|{"unknown"})
    metrics={}
    for method in METHODS:
        results=[r["methods"][method] for r in rows]
        pred=[r["label"] or "unknown" for r in results]
        unknown=[p for y,p in zip(truth,pred) if y=="unknown"]
        fpr=sum(p!="unknown" for p in unknown)/len(unknown) if unknown else None
        metrics[method]=dict(accuracy=accuracy_score(truth,pred),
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
    parser.add_argument("manifest",type=Path);parser.add_argument("output",type=Path)
    args=parser.parse_args();storage.init()
    cases=json.loads(args.manifest.read_text())
    for case in cases:case["path"]=str(args.manifest.parent/case["path"])
    report=evaluate(cases,template_store.enabled())
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
