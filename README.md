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

## Workflow

1. **Сурах** browses all 35 letters. Each card shows verification status, hand count where known, example words and a source. Upload a permitted JPEG, PNG, MP4 or WebM to associate it with a letter. The source verification, gesture type and hand-count requirements remain explicit in `config/alphabet.json`. Keep externally configured media under `assets/references` and use a URL beginning with `/references/`.
2. **Өгөгдөл ба модел** collects one performance per recording. Assign an anonymous participant code and a session code. Reuse the same participant code across sessions. Start the webcam, choose a verified static sign, start recording, perform and hold the sign, then stop and save. Release the sign and reposition before beginning the next independent recording. Vary lighting and sessions. Target about 20 independent recordings per class across several participants. The server rejects wrong hand counts and near-duplicate feature vectors, preserving the retained frame indices. A minimum of two distinct usable frames is required at capture. Inspect landmark previews, delete invalid frames or recordings, and export all rows as CSV. An interrupted recording can be recovered on reload of the same browser tab. Closing the tab can lose an unsaved recording.
3. **Модел сургах** trains the three classifiers and publishes a versioned run when all artifacts are ready. The minimum is two classes with three independent recordings each. This is a software minimum. Collect substantially more before drawing conclusions. Select an exported model in the recognition settings.
4. **Таних** shows the mirrored hand skeleton, alternatives, hand count, inference FPS and stability. An 850 ms rolling window requires at least three agreeing frames, 80% agreement and 350 ms elapsed. Low support enters the unknown state. A 250 ms hand release or a different stable sign permits another occurrence. Manual acceptance permits deliberate double letters. RF/KNN report class votes. SVM uses the decision-score gap and a separate threshold. None of these scores is a calibrated probability of correctness. Space, deletion and clearing affect the raw buffer. Accepting a correction selects the copy/save output while preserving raw text.
5. **Дасгал** selects a letter, word or sentence using the classes present in the trained model. Configure the exercise bank in `config/exercises.json`. Spelling comes from stabilized visual predictions; sentences have a manual space control. The result stores raw output, independently corrected output, alignment errors and elapsed time. The learning card can request its specific letter.
6. **Судалгаа** shows actual recordings, model comparisons, confusion matrices, aligned text errors and learning history. Enter a reference and a raw transcription to benchmark. Specify observed recognition or synthetic corruption. Practice automatically creates real pairs. Keep final references and frame data out of corpus construction and model tuning.

## Source and supported classes

The collection set contains **А Б В Г Ж И Л М Н О П С Т Ү Ш**. These 15 one-handed poses were checked against the labeled photographs on page 4 of *Архив, бичиг хэргийн ажилтан — Багшийн гарын авлага*, Ulaanbaatar, 2023, ISBN 978-9919-9942-6-6. Static eligibility is an interpretation of single poses without movement arrows on that chart. A fluent Mongolian signer should confirm local variants and supervise labels before a study. Other letters are explicitly marked dynamic or unverified. Published images require permission to copy, so the catalog links to the chart and provides a missing-local-reference state. [Handbook, page 4](https://sdgbeproject.mn/public/storage/media/fe68536e-16aa-40d0-8fef-a2a2e4d1329e.pdf#page=4)

For a reviewed two-hand static sign set `hands` to 2, `kind` to `static`, and supply its source, description and examples. Restart after configuration edits and retrain after changing gesture definitions. The detector and feature schema already support two hands. Configured dynamic gestures are excluded from collection, training and practice. An out-of-vocabulary moving gesture can pass through a familiar static pose and produce a false positive. A sequence classifier and unknown-gesture validation data are needed to evaluate that risk.

## Architecture and storage

Browser camera → JPEG → FastAPI → mirrored OpenCV RGB → MediaPipe Tasks → landmark features → sklearn classifier → confidence gate and temporal window → character buffer → Mongolian text engine. The same feature function processes collected original landmarks for storage, training and live predictions.

| Location | Responsibility |
|---|---|
| `src/vision.py` | Detection and versioned 133-value representation. Two slots each hold presence, handedness and 63 wrist-relative coordinates normalized by largest wrist distance. Slots follow image x position. Two wrist offsets and a scale ratio retain inter-hand geometry. Orientation is preserved. Crossed hands can swap slots. |
| `src/storage.py` | SQLite transactions, validated recording groups, corpus-independent session and practice history |
| `src/ml.py` | Grouped partitions, identical comparisons, pipelines, model export and registry |
| `src/nlp.py` | Corpus statistics, correction, sequence alignment, language modeling and retrieval |
| `app.py`, `frontend/` | Local API, practice lifecycle, five Mongolian workspaces, local Plotly |
| `data/local/` | SQLite database, corpus imports and processed tables, user references and versioned model runs |
| `notebooks/` | Four Mongolian-language lab notebooks using application modules |

Set `MONGOLSIGN_DATA` before startup for an independent study directory. Back it up with the application stopped, alongside the configuration and corpus. Images from the camera are processed in memory. SQLite stores original coordinates and normalized features. The dataset export contains anonymous IDs and landmarks. Load only joblib artifacts produced by a trusted local training run.

## Experiments

**A — Visual classification.** Each independent recording contributes one real frame closest to its feature median. All its frames stay together. Prefer a participant-disjoint test and participant-disjoint inner validation folds with all classes represented. Where class coverage prevents this, use stratified folds over distinct recordings and report the fallback. Recording-level results can include the same signer on both sides. Compare RF, scaled SVM and scaled KNN using identical splits and the seed and parameters in `config/models.json`. K is capped by the smallest training fold. Choose the default by inner mean macro F1 with single-recording prediction time as tiebreaker (F1 rounded to four decimals). Refit on development recordings and evaluate each model on the held-out test. Reports include per-class precision/recall/F1, balanced accuracy, macro averages, confusion matrix, validation/test IDs, test predictions, time and artifact size. Retraining after inspecting final results requires a fresh final test set.

**B — Text mining.** The included 17 sentences are an original development corpus for functional testing. Import UTF-8 text, one sentence per line, or CSV with a `text` column. Imported texts persist alongside the development corpus. NFC, lowercase lexical tokens and sentence boundaries preserve Ө, Ү and Ё. The engine counts words, characters, within-word character trigrams, word bigrams and trigrams. It saves tables and a corpus digest. A missing corpus produces empty suggestions. Use a representative licensed corpus for research and record its source and license.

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

No human gesture dataset or trained Mongolian classifier ships with this project. Add locally approved card media, supervise initial collection, validate handedness and thresholds on multiple signers, and reserve independent final references. Future research can add a temporal model, a larger morphological corpus and confidence calibration using group-isolated validation data.
