from collections import Counter
import hashlib
import json
from scripts.import_public_corpus import ROOT,clean,overlaps,tree_sentences
from src.nlp import Language,tokens


def test_filter_and_source_reconstruction():
    assert clean("  Өнөөдөр   үүлтэй. ")=="Өнөөдөр үүлтэй."
    assert clean("Монгол English.") is None
    held=[tuple(tokens("Би өнөөдөр номын санд сууна"))]
    for s in ("Би өнөөдөр номын санд сууна!", "Би маргааш номын санд сууна", "Би өнөөдөр номын санд сууна гэж хэлэв"):
        assert overlaps(tuple(tokens(s)),held)
    assert list(tree_sentences("(\n (NN Ном) (VB уншив) (PUN .))".encode()))==["Ном уншив."]


def test_bundled_sources_and_holdout():
    folder=ROOT/"data/corpus"
    meta=json.loads((folder/"public-sources.json").read_text())
    seen={tuple(tokens(s)) for f in ["development","everyday"] for s in (folder/(f+".txt")).read_text().splitlines()}
    held=[tuple(tokens(s)) for s in (ROOT/"data/evaluation/heldout.txt").read_text().splitlines()]
    for name in ("speech","treebank"):
        data=(folder/(name+".txt")).read_bytes();m=meta[name]
        assert hashlib.sha256(data).hexdigest()==m["sha256"]
        lines=data.decode().splitlines()
        assert len(lines)==m["counts"]["retained"]
        for s in lines:
            key=tuple(tokens(s))
            assert clean(s)==s and key not in seen and not overlaps(key,held)
            seen.add(key)


def test_indexed_ranking_equals_full_vocabulary():
    lm=Language(["сайн байна уу","сайн өдөр","бага байна","сайхан байна"])
    for h in ([],["би"],["сайн"],["сайн","байна"]):
        exhaustive=sorted(lm.words,key=lambda w:(lm.tri[(*h[-2:],w)] if len(h)>=2 else 0,
                          lm.bi[h[-1],w] if h else 0,lm.words[w],w),reverse=True)
        assert lm.next_words(h)==exhaustive[:5]
