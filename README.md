# MongolSign

**Монгол дохионы хэлний хуруун цагаан толгойгоор танигдсан текстийн нарийвчлалыг текст өгөгдөл олборлолтын аргаар сайжруулах нь**

Can Mongolian corpus statistics and word context improve text produced by a visual fingerspelling recognizer? MongolSign is a local CPU application for collecting evidence for that question. Its recognition unit is a fingerspelled character. Continuous signed discourse, facial grammar and translation are outside its scope.

## Install and start

The supplied lock targets Linux x86-64 and Python 3.11. Setup needs internet on a fresh machine. Runtime, notebooks, charts and machine learning run locally. The optional handbook link opens an external PDF.

~~~bash
cd /home/ganaa/HandLens
bash scripts/setup.sh
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8765
~~~

Open **http://127.0.0.1:8765** and allow access to the webcam. Use one server process. For Ubuntu installations that lack Python 3.11 with venv support, an alternative is a user-managed Python with uv:

~~~bash
uv python install 3.11
uv venv --python 3.11 .venv
uv pip sync --python .venv/bin/python requirements.txt
uv pip check --python .venv/bin/python
~~~

The detector asset is included. Its pinned upstream URL and SHA-256 are in the setup script. The MediaPipe Tasks Hand Landmarker uses CPU image mode and can process a still JPEG independently. See the [MediaPipe guide](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker/python).

## Recognize with one reference performance

**Таних** opens in template mode. One reviewed local performance enables its class. Each enabled template has its own character, motion type, hand count, source and most recent review note. RF, KNN and SVM are optional experimental baselines in the model selector.

1. Open **Өгөгдөл ба модел → Лавлах видео ба таних загвар**. Choose the character and open its MNSL reference link to check the sign. Select a permitted local MP4/WebM, or start the webcam, confirm recording permission, and use **Камераар загвар бичих**. Recording captures video without audio. Publisher filenames matching the reference catalog prefill the letter and source.
2. Play the local clip. Set start and end in seconds, or use the current playback position buttons. Select one complete performance, up to eight seconds. For motion, include both endpoints. Select static/dynamic and one/two hands, enter the source and license or permission basis, then choose **Загвар үүсгэх**.
3. Scrub the landmark preview. The orange trace shows wrist travel. Check the label, orientation, hand count, stable portion or full motion, usable frame count and missing detections. Add a review note and enable it. Regenerating the interval returns it to draft. Use **Нэмэлт загвар** for a second independent example. The recording list also supports deriving a draft from a previously labeled static landmark recording.
4. Return to **Таних** and enable the webcam. Hold a static sign for about 500 ms. Perform a dynamic sign once and pause at its endpoint. A hand release can also finish the motion. To repeat a letter, briefly withdraw the hand, hold a neutral pose, or use **Үсэг нэмэх** to repeat the last confirmation.
5. Review errors before adding another example. **Сайжруулах** disables an unsuitable template. **Бие даасан сорилоор баталсан** records a human validation claim with a note referencing independent evaluation evidence. Creating or enabling a template establishes no accuracy estimate.

### Static alphabet installation and webcam use

Run `.venv/bin/python -m src.pilot` from the project root, then start `.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8765`. The offline installer checks each authorized file's SHA-256 and reports the outcome per letter. Use `--rebuild` to recalculate bundled descriptors while retaining review status. Local recordings and imported prototypes have separate identities.

The project owner confirmed 25 one-handed static and ten dynamic classes on 2026-12-04. Ч retains its earlier uncertain review in the catalog. Fourteen static letters have enabled reference photos: **А Г Л М Н П С Т У Ү Х Ш Ю Я**. Offline consensus recovered Л and С. The original В and О images still yield out-of-frame landmarks. Nine licensed images (**Б Е Ж И Р Ф Ч Ы Э**) have draft descriptors and require pose verification against the linked MNSL clips. Dynamic classes stay outside the default live library.

Run `.venv/bin/python -m src.pilot` to install the catalog. To review or retry photos, open **Өгөгдөл ба модел → Цэгүүдийг шалгах**. Select an individual failed image or retry all failures. For bulk import, fill in the source and license, confirm permission, then choose JPG, JPEG, PNG or WEBP images named e.g. `Л_01.jpg`. Distinct images can supply independent references; identical file digests reuse the existing prototype. Inspect the original beside its landmark overlay, compare the MNSL demonstration and enter a review note before approving. Recovery uses offline thresholds from `config/templates.json`. Fresh installations enable a recovered reference automatically only when both the source hash and the previously reviewed landmark hash match. Environment-dependent differences require a new review.

Open **Таних → Камер асаах**. Keep the wrist and fingertips visible, form a letter and hold it for at least half a second. Switch to a different pose to enter the next letter. Release the hand before deliberately repeating a letter. Inspect both the leading candidate and confirmed output. Similarity floors (0.83, with А/Ш at 0.845), margin (0.025) and tracking-loss tolerance (200 ms) are provisional. The static catalog lacks independent signer calibration.

The default `recognition_mode` in `config/templates.json` is `static`. For a future mixed-mode experiment, set it to `mixed`, install the historical references with `.venv/bin/python -c 'from src.pilot import install; list(install())'`, and restart. The original З animation and stored prototypes remain available.

**Live diagnostics.** The existing JPEG endpoint accepts a per-tab `stream_id` and monotonic capture time `t` in seconds. Its `template` result retains the leading and runner-up candidates, threshold, margin, component scores, prototype ID, usable frames, duration, movement, state, rejection reason, one-shot emission and last confirmed candidate. The server keeps bounded, expiring per-tab state; a change to enabled prototype revisions resets it. The browser keeps a bounded trace in memory. Expand the diagnostic panel and download its JSON immediately after a failed attempt. The export contains hand landmarks and timestamps. Each new camera session starts a fresh trace.

The stored prototype format remains `prototype-v1`. The static spread cost is derived at comparison time from the existing shape coordinates. This update requires no migration or regeneration. Rolling back the app and configuration to the baseline commit restores the previous matcher against the same database.

Reproduce the historical four-static-class preview check with the original local database and the upstream alphabet folder at the pinned revision:

~~~bash
.venv/bin/python scripts/check_static_pilot.py /path/to/sign-android/app/src/main/assets/catAlphabet data/local/static-pilot-check.json
~~~

### Reference catalog

The MNSL homepage links to **Хурууны үсэг**. Its HTML contains 35 numbered MP4 filenames carrying distinct Cyrillic labels and a separate combined lesson. The metadata refresh command is `.venv/bin/python scripts/discover_references.py`. It reads public HTML, verifies the complete label set, and writes `config/reference_sources.json`. The catalog records publisher-filename verification and unconfirmed reuse licensing. The site shows a copyright notice and disables downloading on the player. The secondary YouTube page identifies a 35-letter lesson. Use authorized local copies for extraction. [MNSL alphabet](https://mnsl.mn/хурууны-үсэг/) · [YouTube lesson](https://www.youtube.com/watch?v=eu60B3VrGuk)

### Matching and uncertainty

Reference and live frames share MediaPipe detection and the same descriptor. Shape is wrist-relative and palm-scaled. The weighted cost combines normalized coordinate RMS, joint-angle differences, fingertip distances, finger extension, palm-normal angular distance and handedness. Two-hand matching uses handedness order, wrist separation and scale ratio. Static prototypes select a real pose closest to the median of the most stable half-window. Motion prototypes retain timestamps, shape, palm turns and signed wrist trajectories. Constrained DTW uses 16 time-resampled steps, trajectory and direction costs, anchored endpoints and a reverse-path check. The nearest template per class sets the default rank. Changing `aggregation_k` averages the nearest k scores.

Similarity is `1 / (1 + distance)`. Edit weights, absolute threshold, class margin, movement gates, sequence length and DTW band in `config/templates.json` and restart. Keep positive weights and a band smaller than the resampled sequence. Regenerate prototypes after changing the descriptor or resampling length. Thresholds are provisional. Determine operating points on an independent calibration set including look-alikes and unknown poses before using a separate final test set. Frontend RF/KNN and SVM thresholds apply to those classifiers.

Hands clipped by the image boundary, degenerate landmarks, long detection gaps and unstable hand identity can cause rejection. Detector landmarks estimate occluded joints, and two-hand occlusion can still cause tracking errors. Similar poses, very subtle finger motion, unmarked gesture boundaries and large viewpoint changes require study. Static-only operation may accept a passing pose during an unenrolled movement.

### Pilot evaluation

Evaluate enabled static classes, including similar pairs such as М/Т and Н/Ү. Include two-handed signs when an authorized reference supports them. Enroll reference performances in the workspace, then record independent webcam clips, preferably from different signers. Include neutral and out-of-vocabulary hand poses tagged `unknown`. Use a JSON array of records with keys `path`, `start`, `end`, `label` and optional anonymous `signer`. Paths are relative to the manifest. Store manifests and outputs under `data/local/`.

~~~bash
.venv/bin/python scripts/evaluate_templates.py data/local/pilot.json data/local/pilot-results.json
# Replay existing timestamped SQLite recordings; append a summary to the research dashboard.
.venv/bin/python scripts/evaluate_templates.py --recordings data/local/pilot-stream-evaluation.json
~~~

All four methods see the same labeled intervals. Coordinates and weighted frame matching reduce motion references to a pose; coordinate-based DTW includes motion; the combined method replays the capture timestamps through the live arbiter and counts multiple emissions in a single-character trial as an error. The report includes per-case rankings and component scores, config, reference hashes, accuracy, macro F1, confusion matrices, unknown rejection, unknown false-positive rate and matching latency excluding video decoding and detection. Exact reference-file reuse and overlapping test intervals are rejected. Separately encoded copies still require manual provenance checks. Missing unknown cases yield undefined rejection rates. A manually segmented benchmark does not measure live boundary detection.

## Existing learning, collection and classifier workflows

1. **Сурах** browses all 35 letters. Each card shows verification status, hand count where known, example words and a source. Upload a permitted JPEG, PNG, MP4 or WebM to associate it with a letter. The source verification, gesture type and hand-count requirements remain explicit in `config/alphabet.json`. Keep externally configured media under `assets/references` and use a URL beginning with `/references/`.
2. **Өгөгдөл ба модел** collects one performance per recording. Assign an anonymous participant code and a session code. Reuse the same participant code across sessions. Start the webcam, choose a verified static sign, start recording, perform and hold the sign, then stop and save. Release the sign and reposition before beginning the next independent recording. Vary lighting and sessions. Target about 20 independent recordings per class across several participants. The server rejects wrong hand counts and near-duplicate feature vectors, preserving the retained frame indices. A minimum of two distinct usable frames is required at capture. Inspect landmark previews, delete invalid frames or recordings, and export all rows as CSV. An interrupted recording can be recovered on reload of the same browser tab. Closing the tab can lose an unsaved recording.
3. **Модел сургах** trains the three classifiers and publishes a versioned run when all artifacts are ready. The minimum is two classes with three independent recordings each. This is a software minimum. Collect substantially more before drawing conclusions. Select an exported model in the recognition settings.
4. **Таних** shows the mirrored hand skeleton, alternatives, hand count, inference FPS and stability. For the optional sklearn classifiers, an 850 ms rolling window requires at least three agreeing frames, 80% agreement and 350 ms elapsed. Low support enters the unknown state. A 250 ms hand release or a different stable sign permits another occurrence. Manual acceptance permits deliberate double letters. RF/KNN report class votes. SVM uses the decision-score gap and a separate threshold. None of these scores is a calibrated probability of correctness. Space, deletion and clearing affect the raw buffer. Accepting a correction selects the copy/save output while preserving raw text.
5. **Дасгал** selects a letter, word or sentence using the classes enabled by the selected recognition method. Configure the exercise bank in `config/exercises.json`. Spelling comes from stabilized visual predictions; sentences have a manual space control. The result stores raw output, independently corrected output, alignment errors and elapsed time. The learning card can request its specific letter.
6. **Судалгаа** shows actual recordings, model comparisons, confusion matrices, aligned text errors and learning history. Enter a reference and a raw transcription to benchmark. Specify observed recognition or synthetic corruption. Practice automatically creates real pairs. Keep final references and frame data out of corpus construction and model tuning.

## Source and supported classes

The collection selector uses the reviewed static entries in the alphabet catalog. Fluent signer review is still needed for local variants and participant study labels.

For a reviewed two-hand static sign set `hands` to 2, `kind` to `static`, and supply its source, description and examples. Restart after configuration edits and retrain after changing gesture definitions. The detector and feature schema already support two hands. The legacy frame-classifier collection and training paths exclude dynamic gestures. The template workspace and template practice support reviewed dynamic performances. An out-of-vocabulary moving gesture can pass through a familiar static pose and produce a false positive. Use held-out unknown gestures to measure this risk.

## Architecture and storage

Browser camera → JPEG → FastAPI → mirrored OpenCV RGB → MediaPipe Tasks → landmark features → weighted templates / DTW or an optional sklearn classifier → confidence gate and temporal window → character buffer → Mongolian text engine. The same feature function processes collected original landmarks for storage, training and live predictions.

| Location | Responsibility |
|---|---|
| `src/vision.py` | Detection and versioned 133-value representation. Two slots each hold presence, handedness and 63 wrist-relative coordinates normalized by largest wrist distance. Slots follow image x position. Two wrist offsets and a scale ratio retain inter-hand geometry. Orientation is preserved. Crossed hands can swap slots. |
| `src/templates.py`, `src/template_store.py`, `src/template_api.py` | Feature groups, DTW, extraction, reference metadata, review lifecycle and matching API |
| `src/storage.py` | SQLite transactions, validated recording groups, corpus-independent session and practice history |
| `src/ml.py` | Grouped partitions, identical comparisons, pipelines, model export and registry |
| `src/nlp.py` | Corpus statistics, correction, sequence alignment, language modeling and retrieval |
| `app.py`, `frontend/` | Local API, practice lifecycle, five Mongolian workspaces, local Plotly |
| `data/local/` | SQLite database, corpus imports and processed tables, user references and versioned model runs |
| `notebooks/` | Four Mongolian-language lab notebooks using application modules |

Set `MONGOLSIGN_DATA` before startup for an independent study directory. Back it up with the application stopped, alongside the configuration and corpus. Images from the camera are processed in memory. SQLite stores original coordinates and normalized features. The dataset export contains anonymous IDs and landmarks. Load only joblib artifacts produced by a trusted local training run.

## Experiments

**A — Visual classification.** Each independent recording contributes one real frame closest to its feature median. All its frames stay together. Prefer a participant-disjoint test and participant-disjoint inner validation folds with all classes represented. Where class coverage prevents this, use stratified folds over distinct recordings and report the fallback. Recording-level results can include the same signer on both sides. Compare RF, scaled SVM and scaled KNN using identical splits and the seed and parameters in `config/models.json`. K is capped by the smallest training fold. Choose the default by inner mean macro F1 with single-recording prediction time as tiebreaker (F1 rounded to four decimals). Refit on development recordings and evaluate each model on the held-out test. Reports include per-class precision/recall/F1, balanced accuracy, macro averages, confusion matrix, validation/test IDs, test predictions, time and artifact size. Retraining after inspecting final results requires a fresh final test set.

**B — Text mining.** The expanded corpus includes the original 102 utterances plus licensed read-speech and treebank text. Import UTF-8 text, one sentence per line, or CSV with a `text` column. Imported texts persist alongside the development corpus. NFC, lowercase lexical tokens and sentence boundaries preserve Ө, Ү and Ё. The engine counts words, characters, within-word character trigrams, word bigrams and trigrams. It saves tables and a corpus digest. A missing corpus produces empty suggestions. Use a representative licensed corpus for research and record its source and license.

All correction methods preserve in-vocabulary words and input punctuation. They compare unknown words within bounded Levenshtein distance (default 2, configurable in the text API). Compare raw output, frequency-first candidates, distance-first candidates, character likelihood plus edit distance, and context scoring. Character transitions use add-one smoothing; word context backs off from trigram to bigram to unigram through additive prior mass. Live correction can use available alternative gesture labels at aligned character positions. The text-only benchmark controls that input across methods. Weighted word and character TF-IDF cosine retrieval provides related examples. The rank scores and cosine similarities serve different purposes from spelling accuracy.

CER and WER count insertions, deletions and substitutions divided by reference character/word count. Normalization ignores case and redundant whitespace; CER includes spaces and punctuation. Word accuracy is aligned correct words divided by reference words. Exact sentence accuracy compares normalized strings. Correction precision is repaired words divided by changed words. Overcorrection is damaged initially correct words divided by initially correct words. Undefined rates are stored as null. Dashboard CER/WER averages weight pairs equally. It filters summary charts by real/synthetic provenance, current corpus digest and exact reference overlap. Near duplicates, signer independence and genuine held-out evaluation still require study design. On later corpus imports, past predictions remain in SQLite.

**C — Runtime.** Saved recognition sessions record browser-observed camera frame rate where supported, inference-loop FPS, detector time, classification time and JPEG capture-to-response time. Text processing is timed independently. These are measurements on the running system and include their respective software overheads.

**D — Learning.** Practice attempts measure duration, edit alignment, raw character and word accuracy and independently corrected text. Error pairs, practiced targets, missed words, correction frequency and chronological performance derive from SQLite. Repetition, user familiarity and target difficulty confound comparisons between sessions.

## Tests and notebooks

~~~bash
.venv/bin/python -m pytest -q
.venv/bin/jupyter notebook notebooks
~~~

Node.js 18+ runs the browser stabilizer unit test. Tests use temporary recording fixtures and disposable databases. They provide software verification only. Notebook 02 publishes a real training run when enough data exists. The notebooks handle empty datasets and explain the collection steps. The interactive API schema is at `/docs`.

No human gesture dataset or trained Mongolian classifier ships with this project. Add locally approved card media, supervise initial collection, validate handedness and thresholds on multiple signers, and reserve independent final references. Future research can compare temporal matching methods, a larger morphological corpus and confidence calibration using group-isolated validation data.

### Personal and hybrid calibration

General uses the reference library and the original temporal decision settings. Select a participant and Personal for their reviewed prototypes, or Hybrid for class-level source scores (0.35 reference, 0.65 personal). A class with only one source uses that source's score. The expandable live diagnostic includes source scores, the strongest individual prototype, class margin and temporal persistence.

In **Өгөгдөл ба модел**, inspect recording landmarks and select entire recordings. Reserve calibration and final recordings before generating drafts. A recording's first assigned role is locked. Generate enrollment drafts in a batch, inspect representative poses and labels, then approve the selected drafts. Repeated generation reuses existing prototypes. The **unknown** collection label is for visible neutral poses, unsupported signs and wrong hand configurations. Reserve these recordings for calibration or final evaluation.

Run comparisons for the selected participant. The research page displays the partition scope, case counts, class outcomes, component differences, score distributions and geometric threshold/margin sweeps. The comparison endpoint accepts `group=recording|session|participant`; disjoint modes exclude overlapping local sources. A developer can run an explicitly labeled offline preview with `draft_preview=true`. Preview drafts never enter live matching. Final-role recordings are excluded from these comparisons and from classifier training. Applying a threshold changes the selected participant's hybrid profile only. Restore reverses the last settings change. Provisional recommendations require genuine and unknown examples before relaxation.

### Text mining demonstration

From the repository root run:

```bash
.venv/bin/python -m scripts.evaluate_text
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8770
```

1. Open **Таних**. Type **сур** and choose a completion. The enhanced buffer gains a word and the raw field retains the input. Select a next-word suggestion after the word boundary.
2. Clear and enter **Би сургульд явна**. Inspect and accept the correction. Try **сн бн** separately and choose its optional expansion. The shorthand editor stores personal mappings in local SQLite.
3. Use the camera, enter the intended sentence and save. Each emitted letter records its event ID, position, candidates, scores and margin. Manual edits remove or shift affected evidence. Typed and mixed sessions remain available for demonstrations. The real study uses referenced camera sessions and logged recognition evaluations.
4. Open **Судалгаа**. Select substitution, deletion, insertion, repetition, unsupported-letter omission or the real cohort. Compare six methods on identical examples. Open **notebooks/03_text_mining.ipynb** for the reusable Mongolian-language lab.

The bundled corpus contains authored demonstration text; provenance is in data/corpus/README.md. Import UTF-8 TXT or CSV (text column) to rebuild it. The study excludes whole sentences present in the active training corpus. Held-out prompts are authored separately and represent a similar domain. The seed is 42. CER/WER are averaged per utterance, precision and overcorrection use pooled word counts. Undefined ratios display a dash. Accuracy derived from CER is clipped at zero. Word accuracy counts aligned correct reference tokens. Empty outputs are retained. Recognition-aware scoring adds soft support from observed alternative substitutions using config/text_mining.json. Known words are preserved, so real-word errors usually survive.

Autocomplete ranks full-vocabulary prefix matches by frequency, character trigrams and preceding context. Top-K and reciprocal rank are measured after one typed character per word, with gold previous words. Action savings assume the user selects the desired top-five completion at the earliest beneficial prefix; one selection costs one action and whitespace is excluded. Next-word Top-K uses gold preceding context. Shorthand is tested on five explicit mapping fixtures, with one selection action per expansion. No detector scores are synthesized. A context/hybrid tie on synthetic data is expected. The full report with outputs, times, corpus hash, alphabet and metrics is written to the configured local data directory as text-study.json.

### Guided webcam enrollment

Open **Өгөгдөл ба модел**, enable the camera and select a static letter from the 25-letter grid. Play its MNSL demonstration beside the camera or open its source link. Enter an anonymous participant and session, keep **Автоматаар загвар үүсгэх** checked and press **Бичлэг эхлүүлэх**. Hold the sign through the 2.5-second capture. Only landmarks are recorded. The system saves usable timestamped observations, selects a real representative frame from a contiguous stable pose and opens its draft for review.

Inspect the highlighted frame against the reference, add a review note, then press **Баталгаажуулж нэмэх**. The interface selects the participant's Hybrid profile immediately. Try the letter on **Таних**. Use **Нэмэлт загвар бичих** for an independent variation or **Дараагийн үсэг** for the next uncovered class. The duplicate gate compares same-letter, same-signer prototypes and retains the underlying recording when it skips a redundant pose. Its 0.995 similarity cutoff is provisional and affects enrollment only.

Existing recordings can use **Загвар үүсгэх** or the batch workflow. For calibration or final tests, uncheck automatic enrollment, record an independent performance and reserve its role before generating prototypes. Publisher-only General and other participants' personal libraries keep their existing scope.

### Public Mongolian corpus

The application loads 10,728 bundled utterances at startup, including 7,622 speech transcripts and 3,004 reconstructed treebank sentences. The original two TXT files are preserved. The expanded corpus yielded 125,928 tokens and 25,097 unique words. On the same 80 single-edit examples, context CER/WER rose from 0.37%/1.54% to 1.10%/5.09%. The research page shows both benchmark runs. Source licenses, changes and credits appear in [corpus provenance](data/corpus/README.md); the treebank portion requires noncommercial reuse.

Normal startup uses the checked-in UTF-8 files offline. From the repository root:

```bash
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m scripts.compare_corpora
.venv/bin/python -m scripts.evaluate_text
.venv/bin/python -m uvicorn app:app --port 8770
```

To reproduce the source import, additionally install `pyarrow==18.1.0` in the project environment and run `.venv/bin/python -m scripts.import_public_corpus` before the comparison. This step uses curl and network access. Restart the server after replacing the files so it rebuilds the language model. See the [paired results](reports/text-mining.md).
