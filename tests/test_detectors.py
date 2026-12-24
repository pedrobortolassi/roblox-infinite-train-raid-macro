import unittest
from PIL import Image, ImageDraw
import macro


class TestStateDetectors(unittest.TestCase):
    def _make_canvas(self, bg=(30, 50, 70), size=(1280, 720)):
        return Image.new("RGB", size, bg)

    def test_combat_screen_has_no_false_positives(self):
        img = self._make_canvas(bg=(25, 35, 30))
        self.assertFalse(macro.detect_replay_screen(img))
        self.assertFalse(macro.detect_cutscene_skip(img))
        self.assertFalse(macro.detect_drop_banner(img))

    def test_detect_replay_screen_positive(self):
        img = self._make_canvas(bg=(20, 20, 20))
        draw = ImageDraw.Draw(img)
        w, h = img.size
        # Bright green REPLAY button in bottom-right region
        draw.rectangle([int(w * 0.73), int(h * 0.91), int(w * 0.90), int(h * 0.98)], fill=(45, 220, 75))
        self.assertTrue(macro.detect_replay_screen(img))
        self.assertFalse(macro.detect_cutscene_skip(img))

    def test_detect_cutscene_skip_positive(self):
        img = self._make_canvas(bg=(60, 40, 80))
        draw = ImageDraw.Draw(img)
        w, h = img.size
        # Black letterbox bar at top
        draw.rectangle([0, 0, w, int(h * 0.08)], fill=(5, 5, 5))
        # Gray SKIP button at bottom-right
        draw.rectangle([int(w * 0.88), int(h * 0.89), int(w * 0.97), int(h * 0.96)], fill=(120, 125, 138))
        self.assertTrue(macro.detect_cutscene_skip(img))
        self.assertFalse(macro.detect_replay_screen(img))

    def test_detect_drop_banner_positive(self):
        img = self._make_canvas(bg=(120, 90, 40))
        draw = ImageDraw.Draw(img)
        w, h = img.size
        # Dark drop banner strip
        draw.rectangle([0, int(h * 0.34), w, int(h * 0.58)], fill=(18, 18, 22))
        # Bright card top border in center
        draw.rectangle([int(w * 0.43), int(h * 0.345), int(w * 0.57), int(h * 0.37)], fill=(130, 120, 145))
        # Bright "1 IN ..." text area on right
        draw.rectangle([int(w * 0.58), int(h * 0.42), int(w * 0.78), int(h * 0.49)], fill=(160, 160, 165))
        self.assertTrue(macro.detect_drop_banner(img))
        self.assertFalse(macro.detect_replay_screen(img))
        self.assertFalse(macro.detect_cutscene_skip(img))


if __name__ == "__main__":
    unittest.main()
