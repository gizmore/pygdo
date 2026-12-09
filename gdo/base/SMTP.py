import smtplib
import socket

from gdo.base.Application import Application


class IPv4SMTP(smtplib.SMTP):
    """Restrict socket resolution to IPv4 without changing the SMTP/TLS hostname."""

    def _get_socket(self, host, port, timeout):
        if timeout == 0:
            raise ValueError('Non-blocking socket (timeout=0) is not supported')
        failure = None
        for family, kind, protocol, _, address in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
            connection = None
            try:
                connection = socket.socket(family, kind, protocol)
                if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                    connection.settimeout(timeout)
                if self.source_address:
                    connection.bind(self.source_address)
                connection.connect(address)
                return connection
            except OSError as error:
                failure = error
                if connection is not None:
                    connection.close()
        if failure is not None:
            raise failure
        raise socket.gaierror(socket.EAI_NONAME, 'No IPv4 address for SMTP host')


def connect_smtp(host, port, **kwargs):
    smtp = smtplib.SMTP if Application.use_ipv6() else IPv4SMTP
    return smtp(host, port, **kwargs)
