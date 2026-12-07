import base64
import unittest
from unittest.mock import patch

import media


class MediaRoutingTests(unittest.TestCase):
    def test_quote_uses_selected_model_and_duration_without_generation(self):
        with patch.object(media, "_caps", return_value=None), patch.object(
            media, "_venice", return_value={"quote": 0.11}
        ) as call:
            result = media.quote_video({"model": "minimax-h3-max-turbo-text-to-video",
                                        "duration": 5, "resolution": "480P", "aspectRatio": "16:9"})
        self.assertEqual(result["quote"], 0.11)
        self.assertEqual(call.call_args.args[0], "video/quote")
        self.assertEqual(call.call_args.args[1]["duration"], "5s")
        self.assertEqual(call.call_args.args[1]["resolution"], "480P")
        self.assertNotIn("audio", call.call_args.args[1])

    def test_minimax_video_queue_omits_unsupported_audio_setting(self):
        with patch.object(media, "_caps", return_value=None), patch.object(
            media, "quote_video", return_value={"quote": 0.11}), patch.object(
            media, "_venice", return_value={"queue_id": "test-queue"}
        ) as call, patch.object(media.threading.Thread, "start"):
            media.create_video("A blue house", {"provider": "venice",
                "model": "minimax-h3-max-turbo-text-to-video", "duration": 5,
                "resolution": "480P", "audio": True})
        self.assertEqual(call.call_args.args[0], "video/queue")
        self.assertEqual(call.call_args.args[1]["resolution"], "480P")
        self.assertNotIn("audio", call.call_args.args[1])

    def test_venice_image_uses_custom_model_and_saves_result(self):
        result = {"images": [base64.b64encode(b"png bytes").decode()]}
        with patch.object(media, "_venice", return_value=result) as call, patch.object(
            media.workspace, "store_upload", return_value={"url": "/uploads/test.png", "name": "test.png"}
        ) as save:
            output = media.create_image("Blue house", {"provider": "venice", "model": "chroma",
                                                      "negativePrompt": "blurry"})
        self.assertEqual(call.call_args.args[1]["model"], "chroma")
        self.assertIs(call.call_args.args[1]["safe_mode"], False)
        self.assertEqual(call.call_args.args[1]["negative_prompt"], "blurry")
        self.assertEqual(save.call_args.args[1], b"png bytes")
        self.assertEqual(output["url"], "/uploads/test.png")

    def test_filtered_image_is_not_saved_as_success(self):
        with patch.object(media, "_venice", return_value={"images": [base64.b64encode(b"blur").decode()],
                                                       "_venice_blurred": True}), patch.object(
            media.workspace, "store_upload"
        ) as save:
            with self.assertRaisesRegex(RuntimeError, "filtered this image"):
                media.create_image("A portrait", {"provider": "venice", "model": "chroma"})
        save.assert_not_called()

    def test_venice_two_k_requests_upscale_before_saving(self):
        image = base64.b64encode(b"original").decode()
        upscaled = b"\x89PNG\r\n\x1a\n" + b"upscaled"
        with patch.object(media, "_venice", side_effect=[{"images": [image]}, (upscaled, "image/png")]) as call, patch.object(
            media.workspace, "store_upload", return_value={"url": "/uploads/large.png", "name": "large.png"}
        ) as save:
            media.create_image("Blue house", {"provider": "venice", "model": "chroma", "resolution": "2K"})
        self.assertEqual(call.call_args_list[1].args[0], "image/upscale")
        self.assertEqual(call.call_args_list[1].args[1]["scale"], 2)
        self.assertEqual(save.call_args.args[1], upscaled)

    def test_missing_start_image_cannot_queue_paid_video(self):
        with patch.object(media, "_venice") as call, patch.object(
            media, "quote_video", return_value={"quote": 0.11}
        ):
            with self.assertRaises(ValueError):
                media.create_video("A moving house", {"provider": "venice",
                    "model": "minimax-h3-max-turbo-image-to-video", "duration": 5})
        call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
