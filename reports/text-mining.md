# Text mining experiment

The seeded simulation used 20 separately authored held-out prompts and the 102-utterance bundled corpus. Exact training-sentence overlaps excluded: 0. The four single-edit scenarios contribute 20 cases each. Metrics below are per-utterance means; the same raw text was supplied to every method. Multiple corruptions of the same prompt are dependent observations.

| Method | CER | WER | Exact utterances |
|---|---:|---:|---:|
| raw | 4.24% | 23.21% | 0.00% |
| frequency | 1.09% | 5.34% | 75.00% |
| distance | 0.53% | 2.11% | 90.00% |
| character | 0.51% | 2.36% | 88.75% |
| context | 0.37% | 1.54% | 92.50% |
| hybrid | 0.37% | 1.54% | 92.50% |

Omitting every unsupported letter is a separate simulation. Raw CER/WER were 38.11%/85.29%; context correction produced 36.67%/73.95%.

The six referenced real practice attempts were single letters. Raw and hybrid mean CER/WER were both 33.33%/33.33%. Their historical records lack scored per-character alternatives. A real sentence-level hybrid benefit is unmeasured.

First-character autocomplete on 90 held-out words achieved Top-1/3/5 of 51.11%/65.56%/80.00%, MRR 0.611. The earliest beneficial top-five completion saved 221 input actions in an oracle selection simulation. Next-word prediction on 70 positions achieved 37.14%/48.57%/50.00%. The five explicit shorthand dictionary checks all matched, saving nine input actions.

Reproduce with `.venv/bin/python -m scripts.evaluate_text`. Full per-example output stays in the configured local data directory.
