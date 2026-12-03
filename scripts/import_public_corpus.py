"""Rebuild bundled public text. Run as python -m scripts.import_public_corpus (requires pyarrow)."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import re
import struct
import subprocess
import tempfile
from rapidfuzz.distance import Levenshtein
from src.nlp import normalize, tokens

ROOT=Path(__file__).resolve().parents[1]
HF="https://huggingface.co/datasets/Blgn94/mongolian-stt-dataset"
REV="d10e5263dbe46c5007d080d5cc39d657a8b193c7"
MD="https://data.mendeley.com/public-api/datasets/7xpzh9fv8f/files?folder_id=root&version=3"


def fetch(url,*args):
    return subprocess.check_output(["curl","-fsSL","--retry","3","--max-time","90",*args,url])


def text_columns(shard):
    import pyarrow.parquet as pq
    url=f"{HF}/resolve/{REV}/data/train-{shard:05}-of-00011.parquet"
    def read(start,end):
        length=end-start+1
        data=fetch(f"{url}?region={start}-{end}","-H",f"Range: bytes={start}-{end}","--max-filesize",str(max(4096,length)))
        if len(data)!=length:raise ValueError("Unexpected partial response")
        return data
    with tempfile.NamedTemporaryFile() as header,tempfile.TemporaryFile() as sparse:
        tail=fetch(url+"?region=footer8","-H","Range: bytes=-8","-D",header.name,"--max-filesize","4096")
        size=int(re.findall(rb"content-range: bytes \d+-\d+/(\d+)",Path(header.name).read_bytes(),re.I)[-1])
        if tail[4:]!=b"PAR1":raise ValueError("Invalid parquet footer")
        start=size-8-struct.unpack("<I",tail[:4])[0]
        sparse.write(b"PAR1");sparse.seek(start);sparse.write(read(start,size-1))
        table=pq.ParquetFile(sparse)
        # One row group per training shard bounds the local MVP and covers all shards.
        group=table.metadata.row_group(0)
        for i in range(group.num_columns):
            col=group.column(i)
            if col.path_in_schema not in ("sentence","source"):continue
            start=col.dictionary_page_offset if col.has_dictionary_page else col.data_page_offset
            sparse.seek(start);sparse.write(read(start,start+col.total_compressed_size-1))
        rows=table.read_row_group(0,columns=["sentence","source"]).to_pylist()
    return [(r["source"],r["sentence"]) for r in rows]


def tree_sentences(data):
    text=data.decode("utf-8-sig")
    for tree in re.split(r"(?m)^\(\s*$",text):
        leaves=re.findall(r"\([^()\s]+\s+([^()]+?)\)",tree)
        if leaves and leaves[-1].strip() in (".","?","!","…"):
            yield re.sub(r"\s+([.,!?;:…])",r"\1"," ".join(t.strip() for t in leaves))


def clean(s):
    s=normalize(s)
    if not re.fullmatch(r"""[А-Яа-яЁёӨөҮү0-9 .,?!…:;—–«»“”„"'()-]+""",s):return None
    if not 2<=len(tokens(s))<=65:return None
    return s


def overlaps(seq,held):
    for target in held:
        # Also exclude a complete evaluation sentence embedded in a longer quotation.
        if len(seq)>=len(target) and any(seq[i:i+len(target)]==target for i in range(len(seq)-len(target)+1)):return True
        if Levenshtein.distance(seq,target,score_cutoff=1)<=1:return True
        if Levenshtein.normalized_similarity(" ".join(seq)," ".join(target),score_cutoff=.86)>=.86:return True
    return False


def main():
    folder=ROOT/"data/corpus"
    seen={tuple(tokens(s)) for name in ("development","everyday") for s in (folder/f"{name}.txt").read_text().splitlines()}
    held=[tuple(tokens(s)) for s in (ROOT/"data/evaluation/heldout.txt").read_text().splitlines()]
    manifest={}
    def save(name,batches,meta):
        lines=[];counts=Counter();ranges=[]
        for source,rows in batches:
            first=len(lines)+1
            for raw in rows:
                counts["examined"]+=1
                s=clean(raw)
                if not s:counts["filtered"]+=1;continue
                key=tuple(tokens(s))
                if key in seen:counts["duplicate"]+=1;continue
                if overlaps(key,held):counts["heldout_overlap"]+=1;continue
                lines.append(s);seen.add(key)
            if first<=len(lines):ranges.append(dict(source=source,first_line=first,last_line=len(lines)))
        if not lines:raise ValueError("Empty source: "+name)
        data=("\n".join(lines)+"\n").encode()
        (folder/f"{name}.txt").write_bytes(data)
        manifest[name]=dict(**meta,counts=dict(counts,retained=len(lines)),ranges=ranges,sha256=hashlib.sha256(data).hexdigest())
    with ThreadPoolExecutor(max_workers=6) as pool:
        groups=list(pool.map(text_columns,range(11)))
    batches=[]
    for shard,rows in enumerate(groups):
        for source in sorted({r[0] for r in rows}):
            batches.append((f"train shard {shard}, group 0, {source}",[text for src,text in rows if src==source]))
    save("speech",batches,dict(url=HF,revision=REV,license="CC-BY-4.0",attribution="Blgn94; Common Voice, FLEURS and MBSpeech as credited in the upstream dataset card"))
    batches=[];files={}
    for f in json.loads(fetch(MD)):
        if not f["filename"].endswith(".tbf"):continue
        info=f["content_details"];data=fetch(info["download_url"])
        if hashlib.sha256(data).hexdigest()!=info["sha256_hash"]:raise ValueError("Treebank hash mismatch")
        files[f["filename"]]=info["sha256_hash"];batches.append((f["filename"],list(tree_sentences(data))))
    save("treebank",batches,dict(url="https://doi.org/10.17632/7xpzh9fv8f.3",license="CC-BY-NC-3.0",attribution="Altangerel Chagnaa and Oyundari Nyamdavaa, Mongolian treebank, version 3",files=files))
    (folder/"public-sources.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n")
    print({k:v["counts"] for k,v in manifest.items()})


if __name__=="__main__":main()
