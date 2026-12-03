import csv
import hashlib
import io
import json
import math
import re
import unicodedata
from bisect import bisect_left
from heapq import nlargest
from rapidfuzz import process
from rapidfuzz.distance import Levenshtein
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

WORD = re.compile(r"[а-яёөү]+",re.I)
METHODS = ("raw","frequency","distance","character","context","hybrid")


WEIGHTS=json.loads((Path(__file__).resolve().parents[1]/"config/text_mining.json").read_text())


def normalize(text):
    return " ".join(unicodedata.normalize("NFC",text).split())


def tokens(text):
    return WORD.findall(normalize(text).lower())


def distance(a,b):
    prev = list(range(len(b)+1))
    for i,x in enumerate(a,1):
        row = [i]
        for j,y in enumerate(b,1):
            row.append(min(row[-1]+1,prev[j]+1,prev[j-1]+(x!=y)))
        prev = row
    return prev[-1]


def aligned(a,b):
    d = [[0]*(len(b)+1) for _ in range(len(a)+1)]
    for i in range(len(a)+1): d[i][0]=i
    for j in range(len(b)+1): d[0][j]=j
    for i,x in enumerate(a,1):
        for j,y in enumerate(b,1):
            d[i][j]=min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+(x!=y))
    pairs=[]
    i,j=len(a),len(b)
    while i or j:
        if i and j and d[i][j]==d[i-1][j-1]+(a[i-1]!=b[j-1]):
            pairs.append((a[i-1],b[j-1])); i-=1; j-=1
        elif i and d[i][j]==d[i-1][j]+1:
            pairs.append((a[i-1],None)); i-=1
        else:
            pairs.append((None,b[j-1])); j-=1
    return pairs[::-1]


def metrics(ref,out):
    r,h = normalize(ref).lower(),normalize(out).lower()
    words = aligned(tokens(r),tokens(h))
    chars = aligned(r,h)
    cer = sum(a!=b for a,b in chars)/max(1,len(r))
    return dict(cer=cer,wer=sum(a!=b for a,b in words)/max(1,len(tokens(r))),
                char_accuracy=max(0,1-cer),word_accuracy=sum(a==b for a,b in words)/max(1,len(tokens(r))),
                exact=r==h,errors=[(a,b) for a,b in chars if a!=b])


def read_lines(path):
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower()==".csv":
        rows = csv.DictReader(io.StringIO(text))
        if "text" not in (rows.fieldnames or []):
            raise ValueError("CSV файлд text багана хэрэгтэй.")
        return [r["text"] for r in rows if r["text"]]
    return text.splitlines()


class Language:
    def __init__(self,lines):
        self.lines=[normalize(s) for s in lines if tokens(s)]
        self.digest=hashlib.sha256(json.dumps(self.lines,ensure_ascii=False).encode()).hexdigest()
        self.words,self.chars,self.grams,self.prefix,self.bi,self.tri = (Counter() for _ in range(6))
        for line in self.lines:
            seq = tokens(line)
            self.words.update(seq)
            self.bi.update(zip(seq,seq[1:]))
            self.tri.update(zip(seq,seq[1:],seq[2:]))
            for w in seq:
                self.chars.update(w)
                padded="^^"+w+"$"
                self.grams.update(padded[i:i+3] for i in range(len(padded)-2))
                self.prefix.update(padded[i:i+2] for i in range(len(padded)-2))
        self.big_context=Counter()
        self.tri_context=Counter()
        for (a,b),n in self.bi.items(): self.big_context[a]+=n
        for (a,b,c),n in self.tri.items(): self.tri_context[a,b]+=n
        self.total_words=self.words.total()
        self.lexicon=sorted(self.words)
        self.char_scores={w:self.char_score(w) for w in self.words}
        self.followers=defaultdict(set)
        for a,b in self.bi:self.followers[a].add(b)
        self.common=sorted(self.words,key=lambda w:(self.words[w],w),reverse=True)[:5]
        self.indices=[]
        if self.lines:
            for vectorizer in (TfidfVectorizer(tokenizer=tokens,token_pattern=None),
                               TfidfVectorizer(analyzer="char",ngram_range=(1,4))):
                self.indices.append((vectorizer,vectorizer.fit_transform(self.lines).T.tocsr()))

    def char_score(self,w):
        padded="^^"+w+"$"
        return sum(math.log((1+self.grams[padded[i:i+3]])/(1+len(self.chars)+self.prefix[padded[i:i+2]]))
                   for i in range(len(w)+1))/(len(w)+1)

    def context(self,h,w):
        size=max(1,len(self.words))
        prior=(self.words[w]+1)/(self.total_words+size)
        if not h: return prior
        big=(self.bi[h[-1],w]+prior)/(self.big_context[h[-1]]+1)
        if len(h)<2: return big
        return (self.tri[h[-2],h[-1],w]+big)/(self.tri_context[h[-2],h[-1]]+1)

    def correct(self,text,method="context",limit=2,alternatives=None):
        if method=="raw":return text
        # Browser evidence uses UTF-16 offsets. NFC can also shorten a decomposed prefix.
        if alternatives and method=="hybrid":
            positions={}
            offset=0
            for i,ch in enumerate(text):
                if offset in alternatives:
                    positions[len(unicodedata.normalize("NFC",text[:i]))]=alternatives[offset]
                offset+=2 if ord(ch)>0xffff else 1
            alternatives=positions
        history=[]
        def replace(m):
            original=m.group()
            w=original.lower()
            chosen=w
            if method!="raw" and w not in self.words and len(w)>=3:
                choices=[]
                for v,d,_ in process.extract_iter(w,self.lexicon,scorer=Levenshtein.distance,score_cutoff=limit):
                    n=self.words[v]
                    if method=="frequency": score=math.log1p(n)
                    elif method=="distance": score=-d+.001*math.log1p(n)
                    else:
                        score=-WEIGHTS["edit"]*d+WEIGHTS["frequency"]*math.log1p(n)+WEIGHTS["character"]*self.char_scores[v]
                        if method in ("context","hybrid"):
                            score+=WEIGHTS["context"]*math.log(self.context(history,v))
                        if method=="hybrid" and alternatives:
                            offset=0
                            for observed,candidate in aligned(w,v):
                                if observed and candidate and observed!=candidate:
                                    event=alternatives.get(m.start()+offset,{})
                                    if isinstance(event,dict) and event.get("letter","").lower()==observed:
                                        scores={r["label"].lower():r["score"] for r in event["candidates"]}
                                        if candidate in scores and observed in scores:
                                            score+=WEIGHTS["visual"]*max(0,1-abs(scores[observed]-scores[candidate]))
                                offset+=observed is not None
                    choices.append((score,v,d))
                choices.sort(reverse=True)
                if choices:
                    s,v,d=choices[0]
                    if (d==1 and (len(choices)==1 or s-choices[1][0]>.05 or method in ("distance","frequency"))) or (len(w)>=6 and self.words[v]>=2 and (len(choices)==1 or s-choices[1][0]>.5)):
                        chosen=v
            history.append(chosen)
            if chosen==w: return original
            return chosen.upper() if original.isupper() else chosen.capitalize() if original.istitle() else chosen
        return WORD.sub(replace,unicodedata.normalize("NFC",text))

    def complete(self,text):
        match=re.search(WORD.pattern+r"$",text,re.I)
        if not match:return []
        prefix=match.group().lower();history=tokens(text[:match.start()])
        candidates=((.4*math.log1p(self.words[w])+.3*self.char_scores[w]+.8*math.log(self.context(history,w)),w)
                    for w in self.lexicon[bisect_left(self.lexicon,prefix):bisect_left(self.lexicon,prefix+chr(0x10ffff))] if w!=prefix)
        return [w for _,w in nlargest(5,candidates)]

    def next_words(self,history):
        pool=set(self.common) | (self.followers.get(history[-1],set()) if history else set())
        return sorted(pool,key=lambda w:(self.tri[(*history[-2:],w)] if len(history)>=2 else 0,
                      self.bi[history[-1],w] if history else 0,self.words[w],w),reverse=True)[:5]

    def analyze(self,text,limit=2,alternatives=None):
        start=perf_counter()
        corrected=self.correct(text,"hybrid",limit=limit,alternatives=alternatives)
        h=tokens(corrected)
        pool=set(self.common) | (self.followers.get(h[-1],set()) if h else set())
        ranked=nlargest(5,((self.context(h,w),w) for w in pool))
        related=[]
        if self.indices and h:
            scores=sum((v.transform([text]) @ matrix).toarray()[0] for v,matrix in self.indices)/2
            related=[(self.lines[i],float(scores[i])) for i in scores.argsort()[::-1][:3] if scores[i]>0]
        return dict(raw=text,corrected=corrected,completion=self.complete(text),next_words=self.next_words(h) if text and not WORD.match(text[-1]) else [],suggestions=[(w,s) for s,w in ranked],related=related,
                    latency_ms=(perf_counter()-start)*1000,corpus=self.digest)

    def similarity(self,left,right):
        if not self.indices: return None
        scores=[]
        for vectorizer,_ in self.indices:
            a,b=vectorizer.transform([left,right])
            scores.append(float(cosine_similarity(a,b)[0,0]))
        return sum(scores)/len(scores)

    def artifact(self):
        return dict(digest=self.digest,lines=len(self.lines),tokens=self.total_words,unique_words=len(self.words),vocabulary=dict(self.words),characters=dict(self.chars),
                    character_trigrams=dict(self.grams),bigrams={" ".join(k):v for k,v in self.bi.items()},
                    trigrams={" ".join(k):v for k,v in self.tri.items()})


def experiment(engine,ref,raw,alternatives=None):
    result={}
    for method in METHODS:
        start=perf_counter()
        output=engine.correct(raw,method,alternatives=alternatives)
        elapsed=(perf_counter()-start)*1000
        before=aligned(tokens(ref),tokens(raw))
        # All correction methods preserve the number and ordering of input tokens.
        corrected=iter(tokens(output))
        changed=fixed=harmed=initially_right=0
        for expected,observed in before:
            after=next(corrected) if observed is not None else None
            changed+=after!=observed
            fixed+=after!=observed and after==expected
            initially_right+=observed==expected
            harmed+=observed==expected and after!=expected
        result[method]=dict(output=output,**metrics(ref,output),latency_ms=elapsed,
            changed=changed,fixed=fixed,harmed=harmed,initially_right=initially_right,
            correction_precision=fixed/changed if changed else None,
            overcorrection=harmed/initially_right if initially_right else None)
    return result
