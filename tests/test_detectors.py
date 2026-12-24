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
        draw.rectangle([int(w * 0.73), int(h * 0.91), int(w * 0.90), int(h * 0.98)], fill=(45, 220, 75))
        self.assertTrue(macro.detect_replay_screen(img))
        self.assertFalse(macro.detect_cutscene_skip(img))

    def test_detect_cutscene_skip_positive(self):
        img = self._make_canvas(bg=(60, 40, 80))
        draw = ImageDraw.Draw(img)
        w, h = img.size
        draw.rectangle([0, 0, w, int(h * 0.08)], fill=(5, 5, 5))
        draw.rectangle([int(w * 0.88), int(h * 0.89), int(w * 0.97), int(h * 0.96)], fill=(120, 125, 138))
        self.assertTrue(macro.detect_cutscene_skip(img))
        self.assertFalse(macro.detect_replay_screen(img))

    def test_detect_drop_banner_positive(self):
        img = self._make_canvas(bg=(120, 90, 40))
        draw = ImageDraw.Draw(img)
        w, h = img.size
        draw.rectangle([0, int(h * 0.34), w, int(h * 0.58)], fill=(18, 18, 22))
        draw.rectangle([int(w * 0.43), int(h * 0.345), int(w * 0.57), int(h * 0.37)], fill=(130, 120, 145))
        draw.rectangle([int(w * 0.58), int(h * 0.42), int(w * 0.78), int(h * 0.49)], fill=(160, 160, 165))
        self.assertTrue(macro.detect_drop_banner(img))
        self.assertFalse(macro.detect_replay_screen(img))
        self.assertFalse(macro.detect_cutscene_skip(img))

    def test_skill_cooldown_visual_detection(self):
        img = self._make_canvas(bg=(30, 30, 30))
        draw = ImageDraw.Draw(img)
        w, h = img.size
        # Slot Z: READY (lots of midtone icon pixels)
        zx1, zy1, zx2, zy2 = [int(v) for v in (w * 0.785, h * 0.84, w * 0.835, h * 0.92)]
        draw.rectangle([zx1, zy1, zx2, zy2], fill=(130, 140, 150))
        # Slot C: ON COOLDOWN (dark background + bright white timer text/ring)
        cx1, cy1, cx2, cy2 = [int(v) for v in (w * 0.915, h * 0.84, w * 0.965, h * 0.92)]
        draw.rectangle([cx1, cy1, cx2, cy2], fill=(22, 22, 26))
        draw.rectangle([cx1 + 12, cy1 + 18, cx2 - 12, cy2 - 18], fill=(250, 250, 250))

        self.assertFalse(macro.is_skill_on_cooldown(img, macro.SKILL_SLOTS["Z"]))
        self.assertTrue(macro.is_skill_on_cooldown(img, macro.SKILL_SLOTS["C"]))

    def test_detect_boss_clash_qte_positive(self):
        img = self._make_canvas(bg=(10, 15, 25))
        draw = ImageDraw.Draw(img)
        w, h = img.size
        # Left side white/ice-blue bar, right side hot-pink bar
        draw.rectangle([int(w * 0.16), int(h * 0.76), int(w * 0.60), int(h * 0.815)], fill=(235, 240, 250))
        draw.rectangle([int(w * 0.60), int(h * 0.76), int(w * 0.80), int(h * 0.815)], fill=(245, 95, 165))
        self.assertTrue(macro.detect_boss_clash_qte(img))
        self.assertFalse(macro.detect_replay_screen(img))
        self.assertFalse(macro.detect_cutscene_skip(img))

    def test_parse_rarity_value(self):
        val, label = macro.parse_rarity_value("1 IN 47478")
        self.assertEqual(val, 47478)
        self.assertEqual(label, "1 IN 47,478")
        self.assertLess(val, macro.RARE_ALERT_THRESHOLD)

        val_m, label_m = macro.parse_rarity_value("1 IN 1.5M")
        self.assertEqual(val_m, 1_500_000)
        self.assertGreaterEqual(val_m, macro.RARE_ALERT_THRESHOLD)

        val_commas, _ = macro.parse_rarity_value("1 IN 2,400,000")
        self.assertEqual(val_commas, 2_400_000)
        self.assertGreaterEqual(val_commas, macro.RARE_ALERT_THRESHOLD)


if __name__ == "__main__":
    unittest.main()
