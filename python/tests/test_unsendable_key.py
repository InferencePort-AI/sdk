import unittest

from inferenceport import InferencePort, InferencePortError


class UnsendableKeyTest(unittest.TestCase):
    def test_key_is_refused_without_showing_it(self):
        for key in ("ipa_live_a\nsecret", "ipa_live_\u043a\u043b\u044e\u0447"):
            with self.assertRaisesRegex(InferencePortError, "cannot be sent") as caught:
                InferencePort(api_key=key)
            self.assertNotIn("ipa_live", str(caught.exception))

    def test_normal_key_is_accepted(self):
        self.assertEqual(InferencePort(api_key=" ipa_live_abc-_.= \n").api_key, "ipa_live_abc-_.=")


if __name__ == "__main__":
    unittest.main()
