import email.utils
import time
import unittest

from inferenceport._client import _seconds


class RetryAfterTest(unittest.TestCase):
    def test_values(self):
        self.assertEqual((_seconds("7"), _seconds("0.5"), _seconds("-3")), (7.0, 0.5, 0.0))
        for bad in (None, "", "soon", "nan", "inf"):
            self.assertIsNone(_seconds(bad))
        self.assertAlmostEqual(_seconds(email.utils.formatdate(time.time() + 30, usegmt=True)), 30, delta=2)
        self.assertEqual(_seconds("Wed, 21 Oct 2015 07:28:00 GMT"), 0.0)


if __name__ == "__main__":
    unittest.main()
