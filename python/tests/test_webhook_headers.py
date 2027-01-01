import time
import unittest

from inferenceport import WebhookError, verify_webhook


class WebhookHeadersTest(unittest.TestCase):
    def test_missing_or_absurd_headers_are_rejected(self):
        now = str(int(time.time()))
        for stamp, signature in ((None, "sha256=0"), (now, None), (now, ""), ("", "sha256=0"), ("9" * 5000, "sha256=0")):
            with self.assertRaises(WebhookError):
                verify_webhook("s", stamp, signature, b"{}")


if __name__ == "__main__":
    unittest.main()
