from src.nlp import Language,experiment
from src.text_study import study,expansion,DEFAULT_SHORT


def test_visual_evidence_separate_from_context():
    lm=Language(["мал","дал"])
    raw="тал"
    ev={0:dict(letter="т",event_id="e",margin=.01,candidates=[dict(label="т",score=.85),dict(label="м",score=.84)])}
    assert lm.correct(raw,"context",alternatives=ev)==raw
    assert lm.correct(raw,"hybrid",alternatives=ev)=="мал"
    assert lm.correct("дал","hybrid",alternatives=ev)=="дал"
    assert experiment(lm,"мал",raw,ev)["hybrid"]["cer"]==0


def test_completion_backoff_expansion():
    lm=Language(["Сайн байна уу","Сайн байна","Сайхан өдөр","Ёс журам"])
    assert lm.complete("Ё")==["ёс"]
    assert "сайн" in lm.complete("са") and not lm.complete("са ")
    assert lm.next_words(["сайн","байна"])[0]=="уу"
    assert expansion("би сн бн",DEFAULT_SHORT)==dict(start=3,value="сайн байна")
    assert expansion("асн",DEFAULT_SHORT) is None
    assert not lm.analyze("сайн")["next_words"]


def test_holdout_overlap_and_no_simulated_camera_evidence():
    lm=Language(["Би өнөөдөр номын санд сууна"])
    result=study(lm,{"А"},[],DEFAULT_SHORT)
    assert result["excluded_overlap"]==1 and "real" not in result["groups"]
    for row in result["groups"]["substitution"]["examples"]:
        assert row["methods"]["hybrid"]["output"]==row["methods"]["context"]["output"]


def test_browser_positions_survive_unicode_normalization():
    lm=Language(["мал","дал"])
    text="🙂 Е\u0308 тал"
    ev={6:dict(letter="т",candidates=[dict(label="т",score=.85),dict(label="м",score=.84)])}
    assert lm.correct(text,"hybrid",alternatives=ev).endswith("мал")
    assert lm.correct(text,"raw")==text
