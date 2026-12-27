"""Host allowlist rules (quick-items M5, D-026, D-027) without a server."""

from __future__ import annotations

import unittest

from matrix_controller.host_allowlist import (
    MAX_HOST_NAME_LENGTH,
    allowed_host_names,
    host_is_allowed,
    normalize_host_name,
)


class HostAllowlistTests(unittest.TestCase):
    NAMES = allowed_host_names("raspberrypi", ("raspberrypi.lan",))

    def test_the_system_hostname_adds_itself_and_its_local_name(self) -> None:
        self.assertEqual(self.NAMES, {"raspberrypi", "raspberrypi.local", "raspberrypi.lan"})
        self.assertEqual(
            allowed_host_names("Matrix.Example.Lan."),
            {"matrix.example.lan", "matrix.local"},
        )
        # An unusable system hostname adds nothing and doesn't stop the service.
        self.assertEqual(allowed_host_names("", ("a.lan",)), {"a.lan"})
        self.assertEqual(allowed_host_names("bad_name"), frozenset())

    def test_ip_literals_localhost_and_own_names_are_allowed_with_any_port(self) -> None:
        for host in (
            "192.168.1.143",
            "192.168.50.1:8080",
            "127.0.0.1:80",
            "[::1]",
            "[::1]:8080",
            "[fe80::1]:8080",
            "[::ffff:192.168.1.2]",
            "localhost:8080",
            "LOCALHOST",
            "raspberrypi",
            "RaspberryPi.Local:8080",
            "raspberrypi.local.",
            "raspberrypi.local.:8080",
            "raspberrypi.lan",
            "raspberrypi:",
        ):
            with self.subTest(host=host):
                self.assertTrue(host_is_allowed(host, self.NAMES))

    def test_other_names_and_malformed_hosts_are_refused(self) -> None:
        for host in (
            "",
            "evil.example",
            "evil.example:8080",
            "raspberrypi.evil.example",
            "raspberrypi.local.evil.example",
            "localhost.evil.example",
            "192.168.1.143.evil.example",
            "1.2.3.4.nip.io",
            "::1",
            "[::1",
            "[::1]x",
            "[::1]:80x",
            "[192.168.1.2]",
            "[evil.example]",
            "raspberrypi:80:80",
            "raspberrypi:http",
            "192.168.1.256",
            "0x7f.0.0.1",
            "r\u00e0spberrypi",
        ):
            with self.subTest(host=host):
                self.assertFalse(host_is_allowed(host, self.NAMES))

    def test_configured_names_are_normalized_or_refused(self) -> None:
        self.assertEqual(normalize_host_name("RaspberryPi.LAN."), "raspberrypi.lan")
        self.assertEqual(normalize_host_name("a" * MAX_HOST_NAME_LENGTH), "a" * MAX_HOST_NAME_LENGTH)
        for name in (
            "",
            ".",
            "raspberrypi:8080",
            "*.lan",
            "raspberrypi..lan",
            ".lan",
            "raspberry pi",
            "raspberrypi/",
            "r\u00e0spberrypi",
            "a" * (MAX_HOST_NAME_LENGTH + 1),
            8080,
            None,
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                normalize_host_name(name)


if __name__ == "__main__":
    unittest.main()
