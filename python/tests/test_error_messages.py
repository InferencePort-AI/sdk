import io
import unittest

from inferenceport import APIError, JobFailedError
from inferenceport._client import Stream


class Body(io.BytesIO):
    pass


class ErrorMessagesTest(unittest.TestCase):
    def test_job_failures(self):
        def message(error):
            return str(JobFailedError({"status": "failed", "error": error}))

        self.assertEqual(message("out of memory"), "Job failed: out of memory")
        self.assertEqual(message({"message": "bad image"}), "Job failed: bad image")
        for error in (None, "", {}, {"code": 3}):
            self.assertEqual(message(error), "Job failed: unknown error")

    def test_plain_text_stream_error(self):
        with self.assertRaisesRegex(APIError, "overloaded"):
            list(Stream(Body(b'event: error\ndata: "overloaded"\n\n')))


if __name__ == "__main__":
    unittest.main()
