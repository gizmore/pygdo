import socket
import unittest
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.SMTP import IPv4SMTP, connect_smtp
from gdo.install.Config import Config


class SMTPTest(unittest.TestCase):
    def test_installer_defaults_to_ipv6_and_preserves_explicit_false(self):
        for value, expected in ((None, '1'), (True, '1'), (False, '0'), (0, '0'), ('0', '0')):
            with (self.subTest(value=value), patch.object(Application, 'CONFIG', {'core': {'use_ipv6': value}}),
                  patch.object(Application, 'get_mode', return_value=None)):
                field = Config.data(Application.CONFIG)['core.use_ipv6']
                self.assertEqual(expected, field.get_initial())
                self.assertEqual(expected == '1', Application.use_ipv6())

    def test_smtp_uses_ipv4_only_when_configured_without_replacing_hostname(self):
        for allowed in (True, False):
            with (self.subTest(allowed=allowed), patch.object(Application, 'use_ipv6', return_value=allowed),
                  patch('gdo.base.SMTP.smtplib.SMTP') as normal, patch('gdo.base.SMTP.IPv4SMTP') as ipv4):
                factory, unused = (normal, ipv4) if allowed else (ipv4, normal)
                self.assertIs(factory.return_value, connect_smtp('smtp.example.test', 587, timeout=5))
                factory.assert_called_once_with('smtp.example.test', 587, timeout=5)
                unused.assert_not_called()

    def test_ipv4_transport_tries_the_next_address_and_closes_failed_socket(self):
        first, second = Mock(), Mock()
        first.connect.side_effect = OSError('unreachable')
        client = IPv4SMTP()
        results = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', (address, 587))
                   for address in ('192.0.2.1', '192.0.2.2')]
        with (patch('gdo.base.SMTP.socket.getaddrinfo', return_value=results) as resolve,
              patch('gdo.base.SMTP.socket.socket', side_effect=[first, second])):
            self.assertIs(second, client._get_socket('smtp.example.test', 587, 5))
        resolve.assert_called_once_with('smtp.example.test', 587, socket.AF_INET, socket.SOCK_STREAM)
        first.close.assert_called_once_with()
        second.connect.assert_called_once_with(('192.0.2.2', 587))
        second.settimeout.assert_called_once_with(5)
