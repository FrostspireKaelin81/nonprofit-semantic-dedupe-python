"""Typed nonprofit record deduplication service."""

from dataclasses import dataclass
import json
import os
import time
from typing import Any, Callable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from openai import OpenAI


@dataclass(frozen=True)
class DuplicateRequest:
    kind: str
    record_id: str
    fields: Mapping[str, str]


@dataclass(frozen=True)
class DuplicateResult:
    decision: str
    match_id: str | None
    score: float | None


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Any, status: int):
        super().__init__(f"Infrai request rejected: {code}")
        self.code = code
        self.detail = detail
        self.status = status


def record_text(request: DuplicateRequest) -> str:
    values = "; ".join(f"{key}={request.fields[key]}" for key in sorted(request.fields))
    return f"kind={request.kind}; {values}"


class InfraiVectorClient:
    def __init__(self, api_key: str, opener: Callable[..., Any] = urlopen):
        self.api_key = api_key
        self.opener = opener
        self.embedding_client = OpenAI(api_key=api_key, base_url="https://api.infrai.cc/v1")

    def embedding(self, text: str) -> list[float]:
        response = self.embedding_client.embeddings.create(model="text-embedding-3-small", input=text)
        return list(response.data[0].embedding)

    def _call(self, path: str, body: Mapping[str, Any]) -> Mapping[str, Any]:
        payload = json.dumps(body).encode("utf-8")
        for attempt in range(4):
            request = Request(
                f"https://api.infrai.cc{path}",
                data=payload,
                method="POST",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            )
            try:
                with self.opener(request, timeout=20) as response:
                    status = response.status
                    envelope = json.loads(response.read().decode("utf-8"))
            except HTTPError as error:
                status = error.code
                envelope = json.loads(error.read().decode("utf-8"))
            except URLError as error:
                if attempt == 3:
                    raise RuntimeError("Infrai transport failed") from error
                time.sleep(2**attempt)
                continue
            if not envelope.get("ok"):
                error = envelope.get("error", {})
                if status == 429 and attempt < 3:
                    time.sleep(2**attempt)
                    continue
                raise InfraiError(str(error.get("code", "REQUEST_REJECTED")), error, status)
            return envelope.get("data", {})
        raise RuntimeError("Infrai request did not complete")

    def create_collection(self, collection: str, dimension: int) -> Mapping[str, Any]:
        return self._call("/v1/vector/collection/create", {"collection": collection, "dimension": dimension, "metric": "cosine", "metadata": {}})

    def upsert(self, collection: str, vectors: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
        return self._call("/v1/vector/upsert", {"collection": collection, "vectors": list(vectors)})

    def query(self, collection: str, embedding: Sequence[float], top_k: int = 1) -> Mapping[str, Any]:
        return self._call("/v1/vector/query", {"collection": collection, "embedding": list(embedding), "top_k": top_k, "filter": {}, "include_metadata": True})


class NonprofitDeduplicator:
    def __init__(self, client: InfraiVectorClient, collection: str, threshold: float = 0.92):
        self.client = client
        self.collection = collection
        self.threshold = threshold

    def decide(self, request: DuplicateRequest) -> DuplicateResult:
        matches = self.client.query(self.collection, self.client.embedding(record_text(request)))
        items = matches.get("matches", matches.get("results", []))
        if not items:
            return DuplicateResult("new", None, None)
        best = items[0]
        score = float(best.get("score", 0.0))
        metadata = best.get("metadata", {})
        match_id = metadata.get("record_id")
        decision = "duplicate" if score >= self.threshold else "new"
        return DuplicateResult(decision, match_id if decision == "duplicate" else None, score)


def main() -> None:
    api_key = os.environ["INFRAI_API_KEY"]
    client = InfraiVectorClient(api_key)
    collection = "nonprofit-records"
    client.create_collection(collection, dimension=1536)
    stored = DuplicateRequest("receipt", "receipt-2026-000", {"donor": "A. Chen", "amount": "50", "date": "2026-10-24"})
    client.upsert(collection, [{
        "id": stored.record_id,
        "values": client.embedding(record_text(stored)),
        "metadata": {"record_id": stored.record_id},
    }])
    request = DuplicateRequest("receipt", "receipt-2026-001", {"donor": "A. Chen", "amount": "50", "date": "2026-10-24"})
    result = NonprofitDeduplicator(client, collection).decide(request)
    print(json.dumps({"record_id": request.record_id, "decision": result.decision, "match_id": result.match_id, "score": result.score}))


if __name__ == "__main__":
    main()
