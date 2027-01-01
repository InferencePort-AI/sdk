import socket
import threading
import unittest

from inferenceport import APIError, InferencePort


class CutOffTest(unittest.TestCase):
    def test_error_answer_that_is_cut_off_keeps_its_status(self):
        with socket.create_server(("127.0.0.1", 0)) as server:
            def answer():
                conn, _ = server.accept()
                with conn:
                    conn.recv(65536)
                    conn.sendall(b"HTTP/1.1 402 Payment Required\r\nContent-Length: 500\r\n\r\n{")

            threading.Thread(target=answer, daemon=True).start()
            client = InferencePort("k", base_url=f"http://127.0.0.1:{server.getsockname()[1]}")
            with self.assertRaises(APIError) as caught:
                client.account.me()
        self.assertEqual((caught.exception.status, caught.exception.message), (402, "Payment Required"))


if __name__ == "__main__":
    unittest.main()
