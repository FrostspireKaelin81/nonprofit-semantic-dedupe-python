from src.dedupe_service import DuplicateRequest, NonprofitDeduplicator


class FakeClient:
    def embedding(self, text):
        assert "kind=receipt" in text
        return [0.1, 0.2]

    def query(self, collection, embedding):
        assert collection == "records"
        assert embedding == [0.1, 0.2]
        return {"matches": [{"score": 0.97, "metadata": {"record_id": "old-receipt"}}]}


def test_same_receipt_is_marked_duplicate():
    request = DuplicateRequest("receipt", "new-receipt", {"donor": "A. Chen", "amount": "50", "date": "2026-10-24"})
    result = NonprofitDeduplicator(FakeClient(), "records", threshold=0.92).decide(request)
    assert result.decision == "duplicate"
    assert result.match_id == "old-receipt"

