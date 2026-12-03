"""Per-camera, timestamped arbitration of stable poses and completed movements."""
from collections import defaultdict, deque
from dataclasses import dataclass
import numpy as np
from .templates import CFG, aggregate, align_hand, compare, decision, descriptor


@dataclass
class Sample:
    t: float
    d: dict
    scores: list


def displacement(a,b):
    wrist=(a["wrist"]-b["wrist"])/np.repeat((a["scale"]+b["scale"])/2,2)
    return max(float(np.linalg.norm(wrist)),float(np.sqrt(np.mean((a["shape"]-b["shape"])**2))))


def candidate(t,score,groups,reason=None):
    return dict(id=t["id"],label=t["label"],kind=t["kind"],asset=t.get("asset"),
                score=score,groups=groups,reason=reason,performance=t.get("digest"),source_type=t.get("source_type","publisher"))


def ranked(rows,method="nearest"):
    by_label=defaultdict(list)
    for row in rows:by_label[row["label"]].append(row)
    return aggregate(by_label.values(),method)


def snapshot(d):
    return {k:v[None,:] for k,v in d.items()}


def fit_motion(samples,targets):
    """Resample once per completed movement. Check endpoints and traveled path separately from DTW."""
    times=[s.t for s in samples]
    grid=np.linspace(times[0],times[-1],CFG["resample"])
    seq={}
    for key in samples[0].d:
        values=np.stack([s.d[key] for s in samples])
        seq[key]=np.stack([np.interp(grid,times,col) for col in values.T],axis=1)
    seq["trajectory"]=(seq["wrist"]-seq["wrist"][0])/np.repeat(np.median(seq["scale"],axis=0),2)
    def path(p):
        wrist=np.linalg.norm(np.diff(p["trajectory"],axis=0),axis=1)
        shape=np.sqrt(np.mean(np.diff(p["shape"],axis=0)**2,axis=1))
        return np.maximum(wrist,shape).sum()
    length=path(seq)
    rows=[]
    for tpl in targets:
        ref=tpl["prototype"]
        detail={}
        aligned=align_hand(seq,ref,True)
        score,groups=compare(aligned,ref,True,diagnostics=detail)
        ratio=float(length/max(path(ref),1e-6))
        endpoints=[compare({k:v[i:i+1] for k,v in seq.items()},
                           {k:v[i:i+1] for k,v in ref.items()},False)[0] for i in (0,len(grid)-1)]
        radius=max(np.linalg.norm(ref["trajectory"],axis=1).max(),CFG["min_dynamic_motion"])
        endpoint_error=float(np.linalg.norm(aligned["trajectory"][-1]-ref["trajectory"][-1])/radius)
        reason=detail.get("reason")
        if not reason and (not CFG["min_path_ratio"]<=ratio<=CFG["max_path_ratio"] or
                           endpoint_error>CFG["endpoint_displacement_tolerance"] or min(endpoints)<CFG["endpoint_pose_min"] or groups["motion"]<CFG["min_motion_similarity"]):
            reason="INCOMPLETE_MOTION"
        row=candidate(tpl,score,groups,reason)
        row.update(path_ratio=ratio,endpoints=endpoints,endpoint_error=endpoint_error)
        rows.append(row)
    return rows


class Recognizer:
    def __init__(self,method="nearest",enhanced=True,settings=None):
        self.method=method
        self.enhanced=enhanced
        self.settings=settings or {}
        self.stable=deque(maxlen=160)
        self.motion=deque(maxlen=160)
        self.targets=[]
        self.previous=None
        self.last_move=None
        self.tried=False
        self.held=None
        self.confirmed=None
        self.missing=None
        self.neutral=None
        self.motion_pose_score=0.
        self.dynamic_end=None
        self.last_time=None
        self.history=deque(maxlen=160)
        self.skipped={}

    def output(self,rows,state,reason=None,progress=0.,samples=(),amplitude=0.,emit=None,**extra):
        result=decision(rows,self.settings)
        if samples and not amplitude:
            amplitude=max(displacement(s.d,samples[0].d) for s in samples)
        result.update(state=state,reason=reason or result["reason"],progress=float(np.clip(progress,0,1)),
                      stable_seconds=self.stable[-1].t-self.stable[0].t if self.stable else 0.,
                      usable_frames=len(samples),motion_amplitude=float(amplitude),label=emit,
                      confirmed=self.confirmed,skipped=dict(self.skipped),prototype_id=rows[0]["id"] if rows else None,**extra)
        return result

    def clear_motion(self):
        self.motion.clear();self.targets=[];self.last_move=None;self.tried=False

    def finish_motion(self,static_rows):
        samples=list(self.motion)
        count=len(samples)
        amplitude=max(displacement(s.d,samples[0].d) for s in samples)
        duration=samples[-1].t-samples[0].t
        if count<CFG["min_frames"] or duration<CFG["min_seconds"] or amplitude<CFG["min_dynamic_motion"]:
            cause="INSUFFICIENT_FRAMES" if count<CFG["min_frames"] else "INSUFFICIENT_MOTION"
            return self.output(static_rows,"transition",cause,samples=samples,amplitude=amplitude)
        dynamic=fit_motion(samples,self.targets)
        rows=ranked(dynamic+static_rows)
        verdict=decision(rows,self.settings)
        lead=verdict["leading"]
        emit=verdict["label"] if lead and lead["kind"]=="dynamic" else None
        rejection=verdict["reason"] or "INCOMPLETE_MOTION"
        if not emit and dynamic and all(r["reason"]=="REVERSED_MOTION" for r in dynamic):
            rejection="REVERSED_MOTION"
        if emit:
            self.confirmed=lead;self.held=emit;self.dynamic_end=samples[-1].d
            self.stable.clear()
        return self.output(rows,"confirmed" if emit else "transition",
                           None if emit else rejection,
                           1 if emit else 0,samples,amplitude,emit,dynamic_candidates=dynamic)

    def update(self,t,hands,templates):
        if self.last_time is not None and t<=self.last_time:raise ValueError("Frame timestamps must increase")
        self.last_time=t
        self.skipped={tpl["id"]:"HAND_COUNT_MISMATCH" for tpl in templates if tpl["hands"]!=len(hands)}
        compatible=[tpl for tpl in templates if tpl["hands"]==len(hands)]
        reason=None
        try:
            if not hands:reason="NO_HAND"
            elif not compatible:reason="HAND_COUNT_MISMATCH" if templates else "NO_VALID_PROTOTYPE"
            d=descriptor(hands) if not reason else None
        except ValueError:
            d=None;reason="INVALID_LANDMARKS"
        if d is None:
            if self.missing is None:self.missing=t
            self.neutral=None
            if t-self.missing>=CFG["loss_seconds"]-1e-8:
                result=self.finish_motion(self.previous.scores) if not hands and self.motion and not self.tried else None
                self.clear_motion();self.stable.clear();self.history.clear();self.previous=None;self.held=None;self.dynamic_end=None
                if result:return result
            return self.output([],"lost",reason)
        prev=self.previous
        if prev and (t-prev.t>CFG["max_gap"] or (self.missing is not None and t-self.missing>CFG["loss_seconds"])
                     or not np.array_equal(prev.d["handedness"],d["handedness"])):
            if self.missing is not None and t-self.missing>=CFG["loss_seconds"]:self.held=None
            self.clear_motion();self.stable.clear();self.history.clear();prev=None;self.dynamic_end=None
            reason="DETECTION_GAP"
        self.missing=None
        snap=snapshot(d)
        statics=[candidate(tpl,*compare(snap,tpl["prototype"],False)) for tpl in compatible if tpl["kind"]=="static"]
        rows=ranked(statics,self.method)
        sample=Sample(t,d,rows)
        self.previous=sample
        self.history.append(sample)
        while len(self.history)>2 and t-self.history[1].t>CFG["hold_seconds"]:self.history.popleft()
        anchor=self.stable[0] if self.stable else prev
        # A static hand may drift slightly in image space while its articulated shape is steady.
        shifted=anchor and (displacement(anchor.d,d)>CFG["static_wrist_jitter"] or
                            np.sqrt(np.mean((anchor.d["shape"]-d["shape"])**2))>CFG["pose_jitter"])
        if shifted or (not self.enhanced and self.stable and self.stable[-1].scores and rows
                       and self.stable[-1].scores[0]["label"]!=rows[0]["label"]):
            self.stable.clear()
        self.stable.append(sample)
        while len(self.stable)>1 and t-self.stable[1].t>=CFG["hold_seconds"]*(1.5 if self.enhanced else 1):self.stable.popleft()
        duration=t-self.stable[0].t
        if self.dynamic_end is not None:
            if displacement(self.dynamic_end,d)<CFG["motion_onset"]:
                return self.output(rows,"held","ALREADY_CONFIRMED",1,self.stable)
            self.dynamic_end=None;self.stable.clear();self.stable.append(sample);duration=0
        if any(t["kind"]=="dynamic" for t in compatible) and not self.motion and anchor and displacement(anchor.d,d)>CFG["motion_onset"]:
            prior=snapshot(anchor.d)
            self.targets=[tpl for tpl in compatible if tpl["kind"]=="dynamic" and compare(
                prior,{k:v[:1] for k,v in tpl["prototype"].items()},False)[0]>=CFG["start_pose_min"]]
            self.skipped.update({tpl["id"]:"START_POSE_MISMATCH" for tpl in compatible
                                 if tpl["kind"]=="dynamic" and all(m["id"]!=tpl["id"] for m in self.targets)})
            if self.targets:
                prefix=[s for s in self.history if s.t>=anchor.t]
                # Trim a stationary lead-in but retain the last still pose before onset.
                first=next((i for i,s in enumerate(prefix) if displacement(anchor.d,s.d)>CFG["pose_jitter"]*.45),0)
                self.motion.extend(prefix[max(0,first-1):]);self.last_move=t;self.tried=False
        elif self.motion:
            if len(self.motion)>=160 or t-self.motion[0].t>CFG["max_seconds"]:
                self.clear_motion();reason="INCOMPLETE_MOTION"
            else:
                if displacement(self.motion[-1].d,d)>CFG["pose_jitter"]*.45:
                    self.motion.append(sample);self.last_move=t;self.tried=False
                elif not self.tried and t-self.last_move>=CFG["endpoint_seconds"]:
                    result=self.finish_motion(rows);self.tried=True
                    # A paused intermediate pose can resemble a static letter. Check shape
                    # evidence before allowing the static path to take over.
                    self.motion_pose_score=max(compare(snap,{k:v[j:j+1] for k,v in tpl["prototype"].items()},False)[0]
                        for tpl in self.targets for j in range(0,CFG["resample"],2))
                    if result["label"]:self.clear_motion();return result
                    # A short pause may be an intermediate keyframe. Keep the prefix for resumed motion.
                    return result
        if self.motion and (not self.tried or duration<CFG["hold_seconds"] or
                            self.motion_pose_score>(rows[0]["score"] if rows else 0)+CFG["margin"]):
            amplitude=max(displacement(self.motion[0].d,s.d) for s in self.motion)
            return self.output(rows,"moving","INCOMPLETE_MOTION" if self.tried else "DYNAMIC_GESTURE_IN_PROGRESS",
                               min(.95,amplitude/max(self.targets[0]["quality"]["motion"],.01)),
                               self.motion,amplitude)
        # Pool per-class evidence across the current stable interval.
        if len(self.stable)>1 and rows:
            averaged=[]
            for row in rows:
                values=[r["score"] for s in self.stable for r in s.scores if r["label"]==row["label"]]
                averaged.append(dict(row,score=float(np.mean(values))))
            rows=sorted(averaged,key=lambda row:-row["score"])
        verdict=decision(rows,self.settings)
        label=verdict["label"]
        if not label:
            if self.neutral is None:self.neutral=t
            if t-self.neutral>=CFG["hold_seconds"]:self.held=None
        else:self.neutral=None
        hold=CFG["hold_seconds"]
        if self.enhanced and rows:
            winner=rows[0]["label"]
            votes=[(s.t,s.scores[0]["label"]==winner) for s in self.stable if s.scores]
            elapsed=votes[-1][0]-votes[0][0]
            persistence=(sum((b[0]-a[0])*(int(a[1])+int(b[1]))/2 for a,b in zip(votes,votes[1:]))/elapsed
                         if elapsed else float(votes[-1][1]))
            rows[0]["persistence"]=persistence
            if persistence<1 or (verdict["margin"] is not None and verdict["margin"]<2*CFG["margin"]):
                hold*=1.5
            if persistence<CFG["persistence"] or sample.scores[0]["label"]!=winner:
                label=None;verdict["reason"]="AMBIGUOUS_CANDIDATES"
        progress=duration/hold
        if duration+1e-8<hold or len(self.stable)<3:
            reason=reason or verdict["reason"] or "UNSTABLE_POSE"
        else:
            reason=verdict["reason"]
            if label:
                if self.held==label:reason="ALREADY_CONFIRMED"
                else:
                    # Wait if a held pose fits the start of a motion at least as well.
                    starts=[compare(snap,{k:v[:1] for k,v in tpl["prototype"].items()},False)[0]
                            for tpl in compatible if tpl["kind"]=="dynamic"]
                    if starts and max(starts)>=max(CFG["start_pose_min"],rows[0]["score"]):
                        return self.output(rows,"awaiting_motion","DYNAMIC_GESTURE_IN_PROGRESS",0,self.stable)
                    self.held=label;self.confirmed=rows[0];self.clear_motion()
                    return self.output(rows,"confirmed",progress=1,samples=self.stable,emit=label)
        return self.output(rows,"holding" if reason!="ALREADY_CONFIRMED" else "held",reason,progress,self.stable)


def replay(frames,templates,**options):
    """Replay timestamps exactly; the explicit clip boundary can complete an active motion."""
    engine=Recognizer(**options)
    emissions=[]
    for frame in frames:
        result=engine.update(frame["t"],frame["hands"],templates)
        if result["label"]:emissions.append(result)
    if engine.motion and not engine.tried:
        result=engine.finish_motion(engine.previous.scores)
        if result["label"]:emissions.append(result)
    final=dict(emissions[-1] if emissions else result)
    final["events"]=[{"label":r["label"],"id":r["leading"]["id"]} for r in emissions]
    return final
