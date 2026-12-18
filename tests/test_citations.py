import unittest
from unittest.mock import patch
from uuid import uuid4

from pydantic import ValidationError

from retrieval.citations import ResolutionRequest, resolve


class CitationContract(unittest.TestCase):
    def setUp(self):
        self.first = dict(document=str(uuid4()), revision=1, passage=1)
        self.second = dict(document=str(uuid4()), revision=31, passage=0)

    def test_coordinate_bounds_and_uniqueness(self):
        bad = [
            [], [self.first, dict(self.first, document=self.first["document"].upper())],
            [dict(self.first, passage=i) for i in range(9)],
            [dict(self.first, revision=True)], [dict(self.first, revision=0)],
            [dict(self.first, revision=2**63)], [dict(self.first, passage=32768)],
            [dict(self.first, passage=-1)], [dict(self.first, document="broken")],
            [dict(self.first, text="client-supplied")], [dict(self.first, tenant=str(uuid4()))],
        ]
        for refs in bad:
            with self.subTest(refs=refs), self.assertRaises(ValidationError):
                ResolutionRequest(citations=refs)

    @patch("retrieval.citations.scoped")
    def test_one_lookup_and_no_partial_response(self, scoped):
        request = ResolutionRequest(citations=[self.first, self.second])
        tenant = uuid4()
        db = scoped.return_value.__enter__.return_value
        rows = db.execute.return_value.fetchall
        rows.return_value = [("keep private",)]
        self.assertEqual(resolve("pool", tenant, request), {"state": "stale", "sources": []})
        scoped.assert_called_once_with("pool", tenant)
        db.execute.assert_called_once()
        rows.return_value = [("alpha",), ("beta",)]
        self.assertEqual(resolve("pool", tenant, request), {
            "state": "ready",
            "sources": [dict(self.first, text="alpha"), dict(self.second, text="beta")],
        })
