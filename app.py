import json
import random
from collections import Counter
from datetime import datetime
from io import BytesIO
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Literal
from uuid import uuid4
import pandas as pd
from fastapi import FastAPI, Request, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from PIL import Image
import plotly
from src import calibration, storage, ml, template_api, template_store
from src.templates import decision, rank
from src.text_study import study, expansion, DEFAULT_SHORT
from src.nlp import Language, read_lines, experiment, aligned, tokens
from src.vision import ROOT, detect

storage.init()
local = storage.LOCAL
for directory in ("references","corpus"):
    (local/directory).mkdir(exist_ok=True)
app = FastAPI(title="MongolSign")
app.include_router(template_api.router)
app.include_router(calibration.router)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1","testserver","[::1]"])
app.mount("/ui",StaticFiles(directory=ROOT/"frontend"),name="ui")
app.mount("/media",StaticFiles(directory=local/"references"),name="media")
app.mount("/references",StaticFiles(directory=ROOT/"assets/references"),name="references")


@app.middleware("http")
async def local_requests(request,call_next):
    origin=request.headers.get("origin")
    if request.method not in {"HEAD","GET"} and origin and origin!=str(request.base_url).rstrip("/"):
        return JSONResponse({"detail":"Local origin required"},403)
    return await call_next(request)


@app.exception_handler(ValueError)
async def invalid(request,err):
    return JSONResponse({"detail":str(err)},422)


def rebuild():
    files = [*sorted((ROOT/"data/corpus").glob("*.txt")),*sorted((local/"corpus").glob("*.*"))]
    obj=Language(line for p in files if p.suffix in {".csv",".txt"} for line in read_lines(p))
    tmp=local/("corpus-"+uuid4().hex+".tmp")
    tmp.write_text(json.dumps(obj.artifact(),ensure_ascii=False))
    tmp.replace(local/"corpus.json")
    return obj


engine=rebuild()
write_lock=Lock()


@app.get("/")
def home():
    return FileResponse(ROOT/"frontend/index.html")


@app.get("/plotly.js")
def plotly_script():
    return FileResponse(Path(plotly.__file__).parent/"package_data/plotly.min.js",media_type="text/javascript")


@app.get("/api/state")
def state():
    try:
        _,report=ml.registry()
        issue=None
    except (ValueError,OSError) as exc:
        report,issue={},str(exc)
    with storage.db() as c:
        recordings=[dict(r) for r in c.execute("""SELECT participant_id,session_id,recording_id,label,
            min(timestamp) AS timestamp,count(*) AS frames FROM frames GROUP BY recording_id ORDER BY timestamp DESC""")]
    return dict(cards=storage.cards(),recordings=recordings,report=report,model_issue=issue,
                corpus=dict(lines=len(engine.lines),words=len(engine.words),digest=engine.digest),
                detector=(ROOT/"assets/hand_landmarker.task").is_file())


async def body(request,limit):
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>limit: raise HTTPException(413,"Файл хэт том.")
    if not data: raise ValueError("Хоосон файл.")
    return bytes(data)


@app.post("/api/frame")
async def frame(request:Request, model:str="",profile:calibration.Profile="general",participant:str="",stream_id:str=Query("",max_length=64),t:float=Query(0,ge=0,allow_inf_nan=False)):
    from starlette.concurrency import run_in_threadpool
    data=await body(request,1_000_000)
    def infer():
        start=perf_counter()
        try:
            with Image.open(BytesIO(data)) as im:
                if im.format!="JPEG" or max(im.size)>1920: raise ValueError("JPEG кадр буруу.")
        except OSError as exc: raise ValueError("JPEG кадр шаардлагатай.") from exc
        try: hands=detect(data)
        except (FileNotFoundError,RuntimeError) as exc: raise HTTPException(503,"Hand Landmarker файлыг шалгана уу.") from exc
        mid=perf_counter()
        try:
            if model in ("","template"):
                templates=calibration.library(template_store.enabled(),profile,participant)
                options=dict(method="hybrid" if profile=="hybrid" else "nearest",enhanced=profile!="general",settings=calibration.rules(participant) if profile=="hybrid" else {})
                if stream_id:
                    result=template_api.live(stream_id,t,hands,templates,**options)
                else:
                    result=decision(rank([dict(t=0,hands=hands)],templates,instant=True,aggregation=options["method"]),options["settings"])
                    result["await_release"]=False
                scores,kind=result["scores"],"similarity"
            else:
                scores,kind=ml.predict(hands,model)
                result={}
            issue=None
        except (ValueError,OSError) as exc:
            scores,kind,issue,result=[],None,str(exc),{}
        return dict(template=result,hands=hands,scores=scores,scale=kind,model_issue=issue,landmark_ms=(mid-start)*1000,
                    classification_ms=(perf_counter()-mid)*1000)
    return await run_in_threadpool(infer)


class Frame(BaseModel):
    timestamp:datetime
    hands:list[template_api.PointHand]=Field(max_length=3)


class Recording(BaseModel):
    enrollment:bool=False
    recording_id:str|None=Field(default=None,pattern=r"^[0-9a-f]{32}$")
    participant:str=Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    session:str=Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    label:str=Field(max_length=7)
    frames:list[Frame]=Field(min_length=2,max_length=150)


@app.post("/api/recordings")
def save_recording(r:Recording):
    if r.enrollment and r.label=="unknown":raise ValueError("Статик үсэг сонгоно уу.")
    return storage.record(r.participant,r.session,r.label,[f.model_dump(mode="json") for f in r.frames],r.recording_id,r.enrollment)


@app.get("/api/recordings/{rid}")
def samples(rid:str):
    with storage.db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM frames WHERE recording_id=? ORDER BY frame_index",(rid,))]


@app.delete("/api/recordings/{rid}")
def remove(rid:str,sample:int|None=None):
    with storage.db() as c:
        if sample is None:
            c.execute("DELETE FROM frames WHERE recording_id=?",(rid,))
        else:
            c.execute("DELETE FROM frames WHERE recording_id=? AND sample_id=?",(rid,sample))


@app.get("/api/export")
def export():
    with storage.db() as c:
        data=pd.read_sql("SELECT * FROM frames",c).to_csv(index=False)
    return Response(data,media_type="text/csv",headers={"Content-Disposition":"attachment; filename=landmarks.csv"})


@app.post("/api/train")
def train():
    with write_lock: return ml.train()


@app.put("/api/reference/{label}")
async def reference(label:str,request:Request):
    if label not in storage.cards(): raise ValueError("Үсэг буруу.")
    data=await body(request,20_000_000)
    if data[4:8]==b"ftyp": ext="mp4"
    elif data.startswith(bytes.fromhex("1a45dfa3")): ext="webm"
    else:
        try:
            with Image.open(BytesIO(data)) as im:
                ext={"JPEG":"jpg","PNG":"png"}.get(im.format)
                if not ext or max(im.size)>6000: raise ValueError("PNG, JPEG, MP4, WebM сонгоно уу.")
                im.verify()
        except OSError as exc: raise ValueError("Зураг буруу.") from exc
    name=uuid4().hex+"."+ext
    (local/"references"/name).write_bytes(data)
    with storage.db() as c:
        c.execute("INSERT OR REPLACE INTO assets VALUES(?,?)",(label,"/media/"+name))
    return {"asset":"/media/"+name}


@app.get("/api/corpus/comparison")
def corpus_comparison():
    path=ROOT/"reports/corpus-comparison.json"
    return json.loads(path.read_text()) if path.exists() else {}


@app.get("/api/corpus")
def corpus_stats(compact:bool=False):
    result=engine.artifact()
    if compact:
        for key,table in list(result.items()):
            if isinstance(table,dict):result[key]=dict(Counter(table).most_common(35))
    return result


@app.post("/api/corpus")
async def corpus(request:Request,format:Literal["txt","csv"]):
    global engine
    data=await body(request,2_000_000)
    with write_lock:
        file=local/"corpus"/(uuid4().hex+"."+format)
        file.write_bytes(data)
        try:
            if not any(tokens(line) for line in read_lines(file)): raise ValueError("Монгол үг олдсонгүй.")
            engine=rebuild()
        except Exception:
            file.unlink()
            raise
    return {"lines":len(engine.lines)}


def abbreviations():
    values=DEFAULT_SHORT.copy()
    for item in storage.events("shorthand"):
        if item["value"]:values[item["key"]]=item["value"]
        else:values.pop(item["key"],None)
    return values


class Mapping(BaseModel):
    key:str=Field(min_length=1,max_length=40)
    value:str=Field(max_length=120)


@app.get("/api/shorthand")
def shorthand():
    return abbreviations()


@app.put("/api/shorthand")
def update_shorthand(m:Mapping):
    key=" ".join(tokens(m.key))
    if not key:raise ValueError("Товчлол оруулна уу.")
    storage.event("shorthand",dict(key=key,value=m.value.strip()))
    return abbreviations()


class Candidate(BaseModel):
    label:str=Field(min_length=1,max_length=1)
    score:float=Field(allow_inf_nan=False)


class Evidence(BaseModel):
    letter:str=Field(min_length=1,max_length=1)
    candidates:list[Candidate]=Field(max_length=5)
    margin:float|None=Field(default=None,allow_inf_nan=False)
    event_id:str=Field(min_length=1,max_length=100)


class Text(BaseModel):
    raw:str=Field(max_length=1000)
    alternatives:dict[int,Evidence|list[str]]=Field(default_factory=dict,max_length=1000)
    limit:int=Field(default=2,ge=1,le=3)


@app.post("/api/text")
def analyze(t:Text):
    return dict(**engine.analyze(t.raw,t.limit,t.model_dump()["alternatives"]),abbreviation=expansion(t.raw,abbreviations()))


class Session(Text):
    accepted:str|None=Field(default=None,max_length=1000)
    intended:str=Field(default="",max_length=1000)
    input_mode:Literal["camera","manual","mixed"]="manual"
    actions:list[dict]=Field(default_factory=list,max_length=2000)
    model:str=""
    timing:dict[str,float]=Field(default_factory=dict)


@app.post("/api/sessions")
def save_session(s:Session):
    result=engine.analyze(s.raw,s.limit,s.model_dump()["alternatives"])
    storage.event("session",dict(**s.model_dump(),analysis=result))
    return {"saved":True}


class Benchmark(Text):
    reference:str=Field(min_length=1,max_length=1000)
    source:Literal["real","synthetic"]


def benchmark(ref,raw,source,alternatives=None):
    if not tokens(ref): raise ValueError("Жишиг текст шаардлагатай.")
    obj=engine
    result=dict(reference=ref,raw=raw,source=source,corpus=obj.digest,
                training_overlap=tokens(ref) in [tokens(s) for s in obj.lines],
                alternatives=alternatives or {},methods=experiment(obj,ref,raw,alternatives))
    storage.event("evaluation",result)
    return result


@app.post("/api/evaluation")
def evaluate(b:Benchmark):
    return benchmark(b.reference,b.raw,b.source,b.model_dump()["alternatives"])


def targets(level,model,profile="general",participant=""):
    if model=="template":
        labels={t["label"] for t in calibration.library(template_store.enabled(),profile,participant)}
    else:
        _,report=ml.registry()
        if not report: return []
        catalog=storage.cards()
        labels={l for l in report["labels"] if catalog.get(l,{}).get("kind")=="static"}
        if model and model not in report["models"]: raise ValueError("Модел сонгоно уу.")
    if level=="letter": return sorted(labels)
    return [w for w in json.loads((ROOT/"config/exercises.json").read_text())
            if (" " in w)==(level=="sentence") and set(w)-{" "}<=labels]


@app.post("/api/practice")
def start(level:Literal["letter","word","sentence"], model:str="template",label:str="",profile:calibration.Profile="general",participant:str=""):
    options=targets(level,model,profile,participant)
    if label: options=[s for s in options if s==label]
    if not options: raise ValueError("Сургасан үсгүүдээр хийх боломжтой дасгал алга.")
    record=dict(target=random.choice(options),level=level,model=model or ml.registry()[1]["default"],started=storage.now())
    key=uuid4().hex
    with storage.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS practice_tasks(id TEXT PRIMARY KEY,payload TEXT)")
        c.execute("INSERT INTO practice_tasks VALUES(?,?)",(key,json.dumps(record)))
    return dict(id=key,**record)


@app.post("/api/practice/{key}")
def finish(key:str,t:Text):
    with storage.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS practice_tasks(id TEXT PRIMARY KEY,payload TEXT)")
        row=c.execute("DELETE FROM practice_tasks WHERE id=? RETURNING payload",(key,)).fetchone()
        if not row: raise ValueError("Дасгал олдсонгүй.")
        r=json.loads(row[0])
        elapsed=(datetime.fromisoformat(storage.now())-datetime.fromisoformat(r["started"])).total_seconds()
        evaluation=dict(reference=r["target"],raw=t.raw,alternatives=t.model_dump()["alternatives"],methods=experiment(engine,r["target"],t.raw,t.model_dump()["alternatives"]),
                        corpus=engine.digest,source="real",training_overlap=tokens(r["target"]) in [tokens(s) for s in engine.lines])
        result=dict(**r,raw=t.raw,seconds=elapsed,baseline=evaluation["methods"]["raw"],
                    corrected=evaluation["methods"]["context"],reference_similarity=engine.similarity(t.raw,r["target"]),related=engine.analyze(t.raw)["related"])
        c.executemany("INSERT INTO events VALUES(NULL,?,?,?)",[(k,storage.now(),json.dumps(v)) for k,v in
                      [("practice",result),("evaluation",evaluation)]])
    return result


@app.get("/api/text-study")
def text_study():
    return run_text_study(engine)


def run_text_study(language):
    real=[]
    for r in storage.events("evaluation"):
        if r.get("source")=="real":
            real.append(dict(reference=r["reference"],raw=r["raw"],alternatives={int(k):v for k,v in r.get("alternatives",{}).items()},
                             errors=r["methods"]["raw"]["errors"]))
    for s in storage.events("session"):
        if s.get("intended") and s.get("input_mode")=="camera":
            real.append(dict(reference=s["intended"],raw=s["raw"],alternatives={int(k):v for k,v in s.get("alternatives",{}).items()},
                             errors=aligned(s["intended"],s["raw"])))
    enabled={t["label"] for t in template_store.enabled() if t["kind"]=="static"}
    return study(language,enabled,real,abbreviations())


@app.get("/api/research")
def research():
    practice=storage.events("practice")
    sessions=storage.events("session")
    errors=Counter((a or "∅",b or "∅") for r in practice for a,b in r["baseline"]["errors"])
    misspellings=Counter(a for r in practice for a,b in aligned(tokens(r["target"]),tokens(r["raw"])) if a and a!=b)
    return dict(hybrid=storage.events("hybrid_comparison")[-1:],template_evaluations=storage.events("template_evaluation")[-1:],practice=practice,evaluations=storage.events("evaluation"),sessions=sessions,
                confused=errors.most_common(),misspelled=misspellings.most_common(),
                recognized=Counter("".join(s["raw"] for s in sessions).replace(" ","")).most_common(),
                practiced=Counter(r["target"] for r in practice).most_common(),
                corrections=sum(s["raw"]!=s["analysis"]["corrected"] for s in sessions))
