"""Run from the repository with python -m scripts.evaluate_text."""
import json
from pathlib import Path
import app


if __name__=="__main__":
    result=app.text_study()
    out=app.storage.LOCAL/"text-study.json"
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(out)
    for group,row in result["groups"].items():
        print(group,row["n"],{m:round(v["cer"],4) for m,v in row["metrics"].items()})
