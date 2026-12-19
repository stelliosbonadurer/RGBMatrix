from __future__ import annotations

import unittest

from matrix_controller.connection_info import (
    CODE_BASELINE,
    CODE_FONT_ASCENT,
    CODE_FONT_DESCENT,
    INFO_FONT_DESCENT,
    connection_details,
    connection_layout,
    text_positions,
    wrap_text,
)


class ConnectionDetailsTests(unittest.TestCase):
    def test_lan_details_use_active_network_and_address(self) -> None:
        pages = connection_details(
            {"ssid": "Studio", "ipv4": "192.168.1.20", "ap": {"active": False}},
            "012345",
        )
        self.assertEqual(pages[0], ("CONNECT WIFI", "Studio"))
        self.assertEqual(pages[1], ("OPEN URL", "192.168.1.20:8080"))
        self.assertEqual(pages[2], ("PAIR CODE", "012345"))

    def test_setup_ap_details_take_precedence(self) -> None:
        pages = connection_details(
            {
                "ssid": "old-profile",
                "ipv4": None,
                "ap": {"active": True, "ssid": "Evolvi-RGB-ABCD", "address": "192.168.50.1"},
            },
            "654321",
        )
        self.assertEqual(pages[0][1], "Evolvi-RGB-ABCD")
        self.assertEqual(pages[1][1], "192.168.50.1:8080")

    def test_ethernet_details_identify_wired_connection(self) -> None:
        pages = connection_details(
            {
                "connection_type": "ethernet",
                "interface": "eth0",
                "ipv4": "192.168.1.21",
                "ap": {"active": False},
            },
            "123456",
        )
        self.assertEqual(pages[0], ("CONNECTION", "ETHERNET"))
        self.assertEqual(pages[1], ("OPEN URL", "192.168.1.21:8080"))

    def test_passphrase_included_in_ap_mode(self) -> None:
        pages = connection_details(
            {
                "ap": {"active": True, "ssid": "Evolvi-RGB-ab", "address": "192.168.50.1"},
            },
            "123456",
            ap_passphrase="race-lamp-bolt",
        )
        # 4 items: SSID, URL, password, code
        self.assertEqual(len(pages), 4)
        self.assertEqual(pages[2], ("WIFI PASSWORD", "race-lamp-bolt"))
        self.assertEqual(pages[3], ("PAIR CODE", "123456"))

    def test_passphrase_not_shown_in_lan_mode(self) -> None:
        pages = connection_details(
            {"ssid": "Studio", "ipv4": "192.168.1.20", "ap": {"active": False}},
            "012345",
            ap_passphrase="race-lamp-bolt",
        )
        self.assertEqual(len(pages), 3)
        labels = [label for label, _ in pages]
        self.assertNotIn("WIFI PASSWORD", labels)

    def test_passphrase_none_gives_three_items_in_ap_mode(self) -> None:
        pages = connection_details(
            {"ap": {"active": True, "ssid": "Evolvi-RGB-ab", "address": "192.168.50.1"}},
            "123456",
            ap_passphrase=None,
        )
        self.assertEqual(len(pages), 3)


class WrapTextTests(unittest.TestCase):
    def test_short_text_returned_as_single_line(self) -> None:
        self.assertEqual(wrap_text("race-lamp-bolt", 4, 64), ("race-lamp-bolt",))

    def test_long_text_splits_at_last_hyphen(self) -> None:
        # 17 chars at 4px = 68px; wraps at the last hyphen before col 16
        result = wrap_text("plane-river-tower", 4, 64)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], "plane-river")
        self.assertEqual(result[1], "tower")

    def test_exact_fit_is_single_line(self) -> None:
        # 16 chars × 4px = 64px — exactly fits
        self.assertEqual(wrap_text("192.168.50.1:808", 4, 64), ("192.168.50.1:808",))

    def test_hard_split_when_no_hyphen(self) -> None:
        long = "a" * 20
        result = wrap_text(long, 4, 64)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], "a" * 16)
        self.assertEqual(result[1], "a" * 4)

    def test_every_remainder_line_fits_after_an_early_hyphen(self) -> None:
        result = wrap_text("home-" + "a" * 27, 4, 64)
        self.assertEqual(result, ("home", "a" * 16, "a" * 11))
        self.assertTrue(all(len(line) * 4 <= 64 for line in result))

    def test_generated_passphrases_always_fit_on_one_line(self) -> None:
        from matrix_network.setup_passphrase import generate_wordlist_passphrase
        for _ in range(50):
            phrase = generate_wordlist_passphrase()
            self.assertEqual(wrap_text(phrase, 4, 64), (phrase,))


class ConnectionLayoutTests(unittest.TestCase):
    def test_real_ap_layout_fits_without_overlap(self) -> None:
        details = connection_details(
            {
                "ap": {
                    "active": True,
                    "ssid": "Evolvi-RGB-ABCD",
                    "address": "192.168.50.1",
                },
            },
            "123456",
            ap_passphrase="race-lamp-bolt",
        )
        info_lines, code_position = connection_layout(details, 64)

        self.assertEqual(
            [(text, x, baseline) for _label, text, x, baseline in info_lines],
            [
                ("Evolvi-RGB-ABCD", 2, 8),
                ("192.168.50.1:808", 0, 16),
                ("0", 30, 24),
                ("race-lamp-bolt", 4, 32),
            ],
        )
        self.assertEqual(code_position, ("123456", 2, CODE_BASELINE))

        last_info_bottom = info_lines[-1][3] + INFO_FONT_DESCENT
        code_top = code_position[2] - CODE_FONT_ASCENT
        code_bottom = code_position[2] + CODE_FONT_DESCENT
        self.assertLess(last_info_bottom, code_top)
        self.assertLessEqual(code_bottom, 64)


class TextPositionsTests(unittest.TestCase):
    def test_short_text_is_centered(self) -> None:
        self.assertEqual(
            text_positions("123456", glyph_width=10, viewport_width=64, elapsed=99),
            (2,),
        )

    def test_long_text_returns_two_positions(self) -> None:
        positions = text_positions(
            "192.168.1.204:8080",
            glyph_width=4,
            viewport_width=64,
            elapsed=1.0,
        )
        self.assertEqual(len(positions), 2)
        self.assertGreater(positions[1], positions[0])


if __name__ == "__main__":
    unittest.main()
