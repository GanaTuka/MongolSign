"""Shared reference and live descriptors. Image coordinates follow the detector's selfie view."""
import json
from collections import defaultdict
from itertools import combinations
import numpy as np
from scipy.spatial.distance import cdist
from .vision import ROOT

CFG=json.loads((ROOT/"config/templates.json").read_text())
SCHEMA="prototype-v1"
TIPS=[4,8,12,16,20]
PAIRS=list(combinations(TIPS,2))


def unit(v):
    n=np.linalg.norm(v,axis=-1,keepdims=True)
    if np.any(n<1e-6): raise ValueError("Давхцсан цэгүүд.")
    return v/n


def descriptor(hands):
    if len(hands) not in (1,2): raise ValueError("Нэг эсвэл хоёр гар шаардлагатай.")
    hands=sorted(hands,key=lambda h:h["side"])
    if len(hands)==2 and hands[0]["side"]==hands[1]["side"]: raise ValueError("Гарын тал тогтворгүй.")
    groups=defaultdict(list)
    scales=[]
    for hand in hands:
        p=np.asarray(hand["points"],dtype=float)
        if p.shape!=(21,3) or not np.isfinite(p).all() or np.any((p[:,:2]<0)|(p[:,:2]>1)):
            raise ValueError("Гар кадрт бүрэн багтаагүй.")
        scale=np.linalg.norm(p[9]-p[0])
        if scale<CFG["min_palm_scale"]: raise ValueError("Гар хэт жижиг.")
        q=(p-p[0])/scale
        bones=np.diff(q[1:].reshape(5,4,3),axis=1)
        axes=unit(bones)
        angles=np.arccos(np.clip((axes[:,1:]*axes[:,:-1]).sum(axis=2),-1,1))/np.pi
        groups["angles"].extend(angles.ravel())
        groups["shape"].extend(q.ravel())
        groups["distances"].extend(np.linalg.norm(q[a]-q[b]) for a,b in PAIRS)
        groups["orientation"].extend(unit(np.cross(q[5],q[17])))
        groups["extension"].extend(np.linalg.norm(q[TIPS]-q[[1,5,9,13,17]],axis=1)/np.linalg.norm(bones,axis=2).sum(axis=1))
        groups["wrist"].extend(p[0,:2])
        groups["handedness"].append(float(hand["side"]=="Right"))
        scales.append(scale)
    groups["scale"]=scales
    if len(hands)==2:
        wrists=np.reshape(groups["wrist"],(2,2))
        groups["interhand"]=[*((wrists[1]-wrists[0])/np.mean(scales)),np.log(scales[1]/scales[0])]
    return {k:np.array(v) for k,v in groups.items()}


def sequence(frames,count,kind,*,max_gap=None):
    valid=[]; rejected=0
    times=np.array([r["t"] for r in frames])
    if not len(times) or not np.isfinite(times).all() or np.any(np.diff(times)<=0):
        raise ValueError("Кадрын хугацааг шалгана уу.")
    for i,row in enumerate(frames):
        try:
            if len(row["hands"])!=count: raise ValueError()
            d=descriptor(row["hands"])
        except ValueError:
            rejected+=1
            continue
        valid.append((i,d))
    if len(valid)<CFG["min_frames"] or len(valid)<.7*len(frames):
        raise ValueError("Чанартай кадр дутуу. Интервалыг нарийсгана уу.")
    idx=[i for i,_ in valid]
    if kind=="dynamic" and (idx[0]!=0 or idx[-1]!=len(frames)-1):
        raise ValueError("Хөдөлгөөний эхлэл эсвэл төгсгөл дутуу.")
    t=times[idx]
    if np.max(np.diff(t))>(CFG["max_gap"] if max_gap is None else max_gap) or t[-1]-t[0]<CFG["min_seconds"] or t[-1]-t[0]>CFG["max_seconds"]:
        raise ValueError("Интервал хэт богино, урт эсвэл тасалдсан.")
    d={k:np.stack([v[k] for _,v in valid]) for k in valid[0][1]}
    if np.any(d["handedness"]!=d["handedness"][0]): raise ValueError("Гарын тал солигдсон.")
    d["trajectory"]=(d["wrist"]-d["wrist"][0])/np.repeat(np.median(d["scale"],axis=0),2)
    movement=max(np.linalg.norm(d["trajectory"],axis=1).max(),
                 np.sqrt(((d["shape"]-d["shape"][0])**2).mean(axis=1)).max())
    if kind=="dynamic" and movement<CFG["min_dynamic_motion"]: raise ValueError("Хөдөлгөөн хангалтгүй.")
    if kind=="static":
        n=max(3,len(t)//2)
        def variance(start):
            return sum(np.var(d[k][start:start+n],axis=0).mean() for k in ("shape","trajectory"))
        start=min(range(len(t)-n+1),key=variance)
        if variance(start)**.5>CFG["max_static_motion"]: raise ValueError("Тогтвортой хэсэг олдсонгүй.")
        window=d["shape"][start:start+n]
        center=start+np.linalg.norm(window-np.median(window,axis=0),axis=1).argmin()
        proto={k:v[center:center+1] for k,v in d.items()}
    else:
        grid=np.linspace(t[0],t[-1],CFG["resample"])
        proto={k:np.stack([np.interp(grid,t,v[:,j]) for j in range(v.shape[1])],axis=1) for k,v in d.items()}
    return proto,dict(**({"representative_index":idx[center],"stable_frames":n} if kind=="static" else {}),usable=len(valid),rejected=rejected,motion=float(movement),duration=float(t[-1]-t[0]))


def costs(a,b,coordinate=False):
    weights={"shape":1} if coordinate else CFG["weights"]
    groups={}
    for key,w in weights.items():
        if key not in a or w<=0: continue
        x,y=a[key],b[key]
        if key=="orientation":
            # Mean angular distance of corresponding palm normals, in half-turns.
            angles=[]
            for j in range(0,x.shape[1],3):
                angles.append(np.arccos(np.clip(unit(x[:,j:j+3])@unit(y[:,j:j+3]).T,-1,1))/np.pi)
            values=np.mean(angles,axis=0)
        else:
            values=cdist(x,y)/np.sqrt(x.shape[1])
            if key in ("interhand","distances","shape"): values=values/(1+values)
        groups[key]=np.clip(values,0,1)
    total=sum(weights[k]*v for k,v in groups.items())/sum(weights[k] for k in groups)
    return total,groups


def dtw(matrix):
    n,m=matrix.shape
    accum=np.full((n+1,m+1),np.inf);accum[0,0]=0
    previous={}
    for i in range(1,n+1):
        for j in range(max(1,i-CFG["dtw_band"]),min(m,i+CFG["dtw_band"])+1):
            choices=[(i-1,j-1),(i-1,j),(i,j-1)]
            p=min(choices,key=lambda ij:accum[ij])
            accum[i,j]=accum[p]+matrix[i-1,j-1];previous[i,j]=p
    path=[];i,j=n,m
    while i or j:
        path.append((i-1,j-1));i,j=previous[i,j]
    return tuple(np.array(path).T)


def align_hand(a,b,motion):
    """Compare opposite hands in reference-hand coordinates, retaining the handedness penalty."""
    if (not CFG.get("align_opposite_static_hands") or a["handedness"].shape[1]!=1
            or a["handedness"][0,0]==b["handedness"][0,0]):
        return a
    a=dict(a)
    a["shape"]=a["shape"].copy()
    a["shape"][:,::3]*=-1
    a["orientation"]=a["orientation"]*np.array([1,-1,-1])
    if motion:a["trajectory"]=a["trajectory"]*np.array([-1,1])
    return a


def compare(a,b,dynamic,coordinate=False,diagnostics=None):
    if not dynamic:a=align_hand(a,b,False)
    total,groups=costs(a,b,coordinate)
    if dynamic:
        x,y=a["trajectory"],b["trajectory"]
        path_distance=cdist(x,y)/np.sqrt(x.shape[1])
        trajectory=path_distance/(1+path_distance)
        def velocity(x):
            dx=np.diff(x,axis=0,prepend=x[:1])
            return dx/np.maximum(np.linalg.norm(dx,axis=1,keepdims=True),.05)
        direction=np.clip(cdist(velocity(x),velocity(y))/2,0,1)
        groups["motion"]=.65*trajectory+.35*direction
        w=CFG["motion_weight"]
        total=(1-w)*total+w*groups["motion"]
        path=dtw(total)
        # Anchor both ends; a reversed directional gesture cannot align away its endpoints.
        distance=.75*total[path].mean()+.125*(total[0,0]+total[-1,-1])
        reversed_shape,_=costs(a,{k:v[::-1] for k,v in b.items()},coordinate)
        reverse_y=y[::-1]-y[-1]
        rd=cdist(x,reverse_y)/np.sqrt(x.shape[1])
        reverse_motion=.65*rd/(1+rd)+.35*np.clip(cdist(velocity(x),velocity(reverse_y))/2,0,1)
        reversed_cost=(1-w)*reversed_shape+w*reverse_motion
        rp=dtw(reversed_cost)
        reverse_distance=.75*reversed_cost[rp].mean()+.125*(reversed_cost[0,0]+reversed_cost[-1,-1])
        if reverse_distance+.025<distance:
            distance=max(distance,.5)
            if diagnostics is not None:diagnostics["reason"]="REVERSED_MOTION"
        forward=np.linalg.norm(x[-1]-y[-1])
        backward=np.linalg.norm(x[-1]+y[-1])
        if min(np.linalg.norm(x[-1]),np.linalg.norm(y[-1]))>.2 and backward<forward*.5:
            distance=max(distance,.5)
            if diagnostics is not None:diagnostics["reason"]="REVERSED_MOTION"
    else:
        path=([0],[0]);distance=float(total[0,0])
        if not coordinate:
            # Projected gap / palm width remains interpretable when depth is noisy.
            # Derive it from stored v1 shape; a floor limits sensitivity for edge-on palms.
            def spread(p):
                xy=p["shape"].reshape(-1,21,3)[:,:,:2]
                gaps=np.linalg.norm(np.diff(xy[:,[8,12,16]],axis=1),axis=2)
                width=np.maximum(np.linalg.norm(xy[:,5]-xy[:,17],axis=1),.3)
                return gaps/width[:,None]
            delta=float(np.sqrt(np.mean((spread(a)-spread(b))**2)))
            cost=delta/(1+delta)
            weight=CFG["static_spread_weight"]
            distance=(1-weight)*distance+weight*cost
            groups["spread"]=np.array([[cost]])
    return float(1/(1+distance)),{k:float(1/(1+v[path].mean())) for k,v in groups.items()}


def rank(frames,templates,method="temporal",instant=False,aggregation="nearest"):
    if not frames:return []
    candidates=defaultdict(list)
    inputs={}
    for tpl in templates:
        kind=tpl["kind"];count=tpl["hands"]
        dynamic=kind=="dynamic" and method in ("dtw","temporal")
        if instant and dynamic: continue
        key=(count,dynamic)
        if key not in inputs:
            try:
                if instant:
                    if len(frames[-1]["hands"])!=count:continue
                    d=descriptor(frames[-1]["hands"])
                    inputs[key]={k:v[None,:] for k,v in d.items()}
                else:
                    p,q=sequence(frames,count,"dynamic" if dynamic else "static")
                    if method=="temporal" and not dynamic and q["motion"]>CFG["max_static_motion"]:
                        raise ValueError("Moving pose")
                    inputs[key]=p
            except ValueError: inputs[key]=None
        a=inputs.get(key)
        if a is None:continue
        b=tpl["prototype"]
        if not dynamic and kind=="dynamic": b={k:v[len(v)//2:len(v)//2+1] for k,v in b.items()}
        score,groups=compare(a,b,dynamic,method in ("coordinates","dtw"))
        candidates[tpl["label"]].append(dict(label=tpl["label"],score=score,groups=groups,kind=kind,id=tpl["id"],source_type=tpl.get("source_type","publisher"),performance=tpl.get("digest"),asset=tpl.get("asset")))
    return aggregate(candidates.values(),aggregation)


def aggregate(classes,method="nearest"):
    ranked=[]
    for entries in classes:
        ordered=sorted(entries,key=lambda r:-r["score"])
        distinct={}
        for row in ordered:
            distinct.setdefault(row.get("performance") or row["id"],row)
        k=CFG["personal_k"] if method in ("hybrid","topk") else CFG["aggregation_k"]
        unique=list(distinct.values())
        sources={}
        for source in ("publisher","local"):
            subset=[r["score"] for r in unique if r.get("source_type","publisher")==source][:k]
            if subset:sources[source]=float(np.mean(subset))
        score=float(np.mean([r["score"] for r in unique[:k]]))
        if method=="hybrid" and len(sources)==2:
            weight=CFG["local_weight"]
            score=(1-weight)*sources["publisher"]+weight*sources["local"]
        ranked.append(dict(unique[0],score=score,source_scores=sources,prototype_count=len(unique)))
    return sorted(ranked,key=lambda r:-r["score"])


def decision(rows,settings=None):
    margin=rows[0]["score"]-rows[1]["score"] if len(rows)>1 else None
    best=rows[0] if rows else None
    threshold=(CFG["class_thresholds"].get(best["label"],CFG[best["kind"]+"_threshold"]) if best else None)
    rule=(settings or {}).get(best["label"],{}) if best else {}
    threshold=rule.get("threshold",threshold)
    margin_floor=rule.get("margin",CFG["margin"])
    reason=("NO_VALID_PROTOTYPE" if not best else best.get("reason") or
            ("LOW_SIMILARITY" if best["score"]<threshold else
             "AMBIGUOUS_CANDIDATES" if margin is not None and margin<margin_floor else None))
    return dict(scores=rows,margin=margin,label=best["label"] if not reason else None,
                threshold=threshold,reason=reason,leading=best,runner_up=rows[1] if len(rows)>1 else None)
