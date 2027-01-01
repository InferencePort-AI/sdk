import os
import unittest
from unittest import mock

from inferenceport import InferencePort


class CredentialsTest(unittest.TestCase):
    def test_trimmed_with_environment_fallback(self):
        client = InferencePort("ipa_live_x\n", base_url=" https://api.test/ \n")
        self.assertEqual((client.api_key, client.base_url), ("ipa_live_x", "https://api.test"))
        with mock.patch.dict(os.environ, INFERENCEPORT_API_KEY="from-env"):
            self.assertEqual(InferencePort(" \n").api_key, "from-env")


if __name__ == "__main__":
    unittest.main()
