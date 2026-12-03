"""Re-run paired experiments for the original and bundled public corpora."""
import hashlib
import json
from statistics import median
from time import perf_counter
import app
from src.nlp import Language,read_lines
from src.text_study import summarize


def main():
    folder=app.ROOT/"data/corpus"
    report=dict(models={})
    for name,files in [("Original",["development","everyday"]),("Expanded",["development","everyday","speech","treebank"])]:
        lm=Language(line for f in files for line in read_lines(folder/(f+".txt")))
        r=app.run_text_study(lm)
        cases={k:[(row["reference"],row["raw"]) for row in g["examples"]] for k,g in r["groups"].items()}
        digest=hashlib.sha256(json.dumps(cases,ensure_ascii=False).encode()).hexdigest()
        if digest!=report.setdefault("cases_sha256",digest):raise ValueError("Evaluation examples differ")
        combined=[row for k in ("repeat","substitution","deletion","insertion") for row in r["groups"][k]["examples"]]
        probes=[row["raw"] for row in combined]
        lm.analyze(probes[0])
        times=[]
        for text in probes:
            start=perf_counter();lm.analyze(text);times.append((perf_counter()-start)*1000)
        report["models"][name]=dict(lines=len(lm.lines),tokens=lm.total_words,vocabulary=len(lm.words),digest=lm.digest,
            single_edit=summarize(combined),groups={k:dict(n=g["n"],metrics=g["metrics"]) for k,g in r["groups"].items()},
            autocomplete=r["autocomplete"],next_word=r["next_word"],coverage=r["vocabulary_coverage"],
            live_ms=dict(n=len(times),median=median(times),p95=sorted(times)[int(.95*len(times))-1]))
    (app.ROOT/"reports/corpus-comparison.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    for k,m in report["models"].items():print(k,m["lines"],m["tokens"],m["vocabulary"],m["live_ms"],m["single_edit"]["context"],m["autocomplete"],m["next_word"])


if __name__=="__main__":main()
