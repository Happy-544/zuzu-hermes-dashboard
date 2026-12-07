import pathlib
import tempfile
import unittest
from unittest.mock import patch

import media
import server


class VideoDeliveryTests(unittest.TestCase):
    def test_video_ranges_for_mobile_player(self):
        self.assertEqual(server._video_byte_range("bytes=0-1", 100), (0, 1))
        self.assertEqual(server._video_byte_range("bytes=25-", 100), (25, 99))
        self.assertEqual(server._video_byte_range("bytes=-10", 100), (90, 99))
        with self.assertRaises(ValueError):
            server._video_byte_range("bytes=100-", 100)

    def test_saved_video_still_appears_after_job_memory_is_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "123_video_zuzu_playing.mp4"
            path.write_bytes(b"video")
            with patch.object(media.workspace, "UPLOADS", pathlib.Path(folder)), patch.object(media, "JOBS", {}):
                jobs = media.jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["status"], "done")
        self.assertEqual(jobs[0]["url"], "/uploads/123_video_zuzu_playing.mp4")


if __name__ == "__main__":
    unittest.main()
