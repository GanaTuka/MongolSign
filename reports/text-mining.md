# Text mining experiment

The seeded simulation used 20 separately authored held-out prompts and the original 102-utterance corpus. Exact training-sentence overlaps excluded: 0. The four single-edit scenarios contribute 20 cases each. Metrics below are per-utterance means; the same raw text was supplied to every method. Multiple corruptions of the same prompt are dependent observations.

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

## Public corpus comparison

Both runs used the same CPU, code, seed (42), 20 prompts, 80 single-edit corruptions, autocomplete prefixes, and next-word contexts. The comparison script checks the reference/raw pairs across all cohorts before publishing. A separate random stream for observed-pair simulation preserves the historical single-edit examples as local recognition records grow. Timings are in-process after one warm-up and exclude startup, HTTP and rendering.

| Measure | Original | Expanded |
|---|---:|---:|
| Sentences | 102 | 10728 |
| Tokens | 356 | 125928 |
| Vocabulary | 196 | 25097 |
| Held-out token coverage | 95.56% | 100.00% |
| Context correction CER / WER | 0.37% / 1.54% | 1.10% / 5.09% |
| Autocomplete Top-1 / 3 / 5 | 51.11% / 65.56% / 80.00% | 31.11% / 50.00% / 58.89% |
| Next-word Top-1 / 3 / 5 | 37.14% / 48.57% / 50.00% | 15.71% / 27.14% / 27.14% |
| Full live NLP median / p95 (ms) | 0.73 / 0.99 | 3.01 / 3.62 |

The larger corpus improved vocabulary coverage but reduced context-correction and suggestion accuracy on these short everyday prompts. Frequency competition from the read-speech and written sources is a plausible explanation; this experiment does not isolate its causal effect. The original domain-matched baseline remains useful. The live analysis timing includes correction, suggestions and TF-IDF retrieval.

The separate observed-pair and unsupported-letter scenarios use the current local recognition snapshot. All per-method metrics, cohort sizes and paired-case digest are in [corpus-comparison.json](corpus-comparison.json). The original six-attempt result above is historical.
