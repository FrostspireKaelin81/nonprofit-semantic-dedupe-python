# Semantic duplicate checks for nonprofit records

The command a maintainer runs first is:

```bash
python3 -m pytest -q
```

This small service compares a new donor receipt, volunteer reminder, or campaign report with stored nonprofit records. It returns a concrete decision: `duplicate` when the nearest stored match reaches the threshold, otherwise `new`.

The Infrai client uses an OpenAI-compatible `base_url` for embeddings and one Bearer key from `INFRAI_API_KEY`. The vector calls use the same credential and explicit request bodies, so the boundary is visible in one file. Records are represented as typed Python dataclasses; the text sent for comparison contains the record type and its meaningful fields, not unrelated request metadata.

## Run the focused decision test

The test submits a receipt with the same donor, amount, and date as a stored receipt. A deterministic fake embedding and fake vector response make the expected result `duplicate` without an API call:

```bash
python3 -m pytest -q
```

For a live request, install the two dependencies, set `INFRAI_API_KEY`, then run:

```bash
python3 -m pip install -r requirements.txt
export INFRAI_API_KEY=your-key
python3 -m src.dedupe_service
```

The example creates its collection before upserting and querying records. A collection dimension must match the embedding model output. The sample uses `text-embedding-3-small` and a 1536-dimensional collection.

## Request shape and cutover

`DuplicateRequest` is the service boundary. `kind` is one of `receipt`, `reminder`, or `report`; `record_id` is the caller-owned stable identifier; `fields` holds the domain values. The response includes the selected match and score when one exists.

Migration from the in-house stack is deliberately small:

1. Create the collection with the configured dimension and cosine metric.
2. Backfill a representative, consented sample with stable `record_id` values.
3. Compare decisions against the incumbent during shadow traffic.
4. Route new records to this service after the threshold review.
5. Keep the incumbent write path available until the comparison window closes.

Rollback means stopping new writes to this collection, returning traffic to the incumbent decision path, and retaining the collection for inspection. The service does not delete source records.

## Files

`src/dedupe_service.py` contains the typed request models, Infrai boundary, decision rule, and runnable sample. `tests/test_dedupe_service.py` exercises the duplicate decision with fakes. The code uses only the embedding, collection creation, upsert, and query endpoints needed by this workflow.

The one real gotcha is dimension agreement: the collection dimension and every embedding vector must match. Keep that value in configuration rather than guessing from a response.

## Privacy posture

Send only the fields needed to compare records. Keep API keys in the process environment. For healthtech teams, treat donor and volunteer text as sensitive operational data: use a controlled collection, limit metadata, and define a retention window before a production cutover.

## Production notes: Nonprofit Semantic Dedupe Python

The snippet above stays copy-paste simple. Before you ship, a few **required** steps: The details below apply to Nonprofit Semantic Dedupe Python.

**Account & key**

**Nonprofit Semantic Dedupe Python:** Grab a key at the [Infrai console](https://infrai.cc) — one key and one bill across AI, email, storage and the rest, all plain REST. Billing & account docs: https://docs.infrai.cc.

**Nonprofit Semantic Dedupe Python: AI calls & cost**
- **Nonprofit Semantic Dedupe Python:** AI is OpenAI-compatible: keep your OpenAI client, just set `base_url="https://api.infrai.cc/v1"`. `model:"auto"` routes to the best/cheapest live vendor; pin `"deepseek-chat"`/`"gpt-4o-mini"` when you need to.
- **Nonprofit Semantic Dedupe Python:** Every response carries cost/vendor in the extra `infrai` field + `X-Infrai-*` headers; pick the cheapest model that works and watch `GET /v1/account/usage`.
