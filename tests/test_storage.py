"""Requires a disposable migrated database and a restricted runtime login."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from psycopg_pool import ConnectionPool

from retrieval.store import Conflict, replace, retrieve, scoped


@unittest.skipUnless(os.getenv("RETRIEVAL_TEST_DSN"), "set RETRIEVAL_TEST_DSN")
class Storage(unittest.TestCase):
    def setUp(self):
        self.pool = ConnectionPool(os.environ["RETRIEVAL_TEST_DSN"], min_size=1, max_size=4)
        self.addCleanup(self.pool.close)
        self.a, self.b, self.doc = uuid4(), uuid4(), uuid4()

    def test_tenant_reuse_and_deletion(self):
        for tenant, body in [(self.a, "Orchard dispatch"), (self.b, "Marble shipments")]:
            replace(self.pool, tenant, self.doc, 0, body)
        with scoped(self.pool, self.b) as db:
            rows = db.execute("SELECT body FROM retrieval.passages").fetchall()
            self.assertEqual(rows, [("Marble shipments",)])
        with self.pool.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM retrieval.passages").fetchone(), (0,))
        self.assertEqual(retrieve(self.pool, self.a, "Orchard", 1)["state"], "evidence")
        self.assertEqual(retrieve(self.pool, self.b, "Orchard", 1)["state"], "abstain")
        self.assertEqual(replace(self.pool, self.a, self.doc, 1, None), 2)
        self.assertEqual(replace(self.pool, self.a, self.doc, 1, None), 2)
        self.assertEqual(retrieve(self.pool, self.a, "Orchard", 1)["state"], "abstain")
        with self.assertRaises(Conflict):
            replace(self.pool, self.a, self.doc, 0, "Orchard dispatch")

    def test_one_writer_wins(self):
        replace(self.pool, self.a, self.doc, 0, "original version")

        def write(body):
            try:
                return replace(self.pool, self.a, self.doc, 1, body)
            except Conflict:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(write, ["first change", "second change"]),
                                  [2, "conflict"])
