import unittest

from retrieval.features import minimize, passages, tokens, vector


class Features(unittest.TestCase):
    def test_minimize_before_split(self):
        text = "x " * 447 + "person@example.org +12345678901 Bearer sample"
        for body, _ in passages(minimize(text + " agenda report")):
            self.assertNotIn("person", body)
            self.assertNotIn("123456", body)
            self.assertNotIn("sample", body)

    def test_projection(self):
        words = tokens("onde fica o arquivo")
        self.assertEqual(words, ["fica", "arquivo"])
        self.assertEqual(vector(words), vector(words[::-1]))
        self.assertEqual(len(vector(words).strip("[]").split(",")), 384)
        with self.assertRaises(ValueError):
            vector([])

    def test_overlapping_passages(self):
        text = "report " * 160
        chunks = list(passages(text))
        self.assertEqual(len(chunks), 2)
        self.assertEqual(chunks[1][0], text[800:].strip())
