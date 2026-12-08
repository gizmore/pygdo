import unittest

from gdo.base.Util import Random


class ReadableCodeTest(unittest.TestCase):
    def test_codes_use_an_unambiguous_alphabet(self):
        alphabet = Random.READABLE_CODE_ALPHABET
        self.assertGreaterEqual(len(set(alphabet)), 26)
        self.assertEqual(len(alphabet), len(set(alphabet)))
        self.assertFalse(set('O0IL1').intersection(alphabet))
        for group in ('B8', 'S5', 'Z2', 'G6'):
            self.assertLessEqual(len(set(group).intersection(alphabet)), 1)

        code = Random.readable_code(128)
        self.assertEqual(128, len(code))
        self.assertLessEqual(set(code), set(alphabet))
