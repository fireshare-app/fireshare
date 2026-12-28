"""Sending a webhook to the address an administrator set, but never to this machine.

Services in the container trust whoever reaches them on loopback. The check is made on the connection itself, before anything
is sent, so neither a host name whose address changes nor a redirect gets around it.
Other machines on the local network are allowed: people run their own services there.
"""
import ipaddress

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool


class _ThisMachine(Exception):
    """Not an OSError, which urllib3 would take for a failed connection."""


def _is_this_machine(address):
    ip = ipaddress.ip_address(address.split('%')[0])
    ip = getattr(ip, 'ipv4_mapped', None) or ip
    return ip.is_loopback or ip.is_unspecified


class _Checked:
    def _new_conn(self):
        sock = super()._new_conn()
        try:
            here = _is_this_machine(sock.getpeername()[0])
        except BaseException:
            sock.close()
            raise
        if here:
            sock.close()
            raise _ThisMachine()
        return sock


class _CheckedHTTPConnection(_Checked, HTTPConnection):
    pass


class _CheckedHTTPSConnection(_Checked, HTTPSConnection):
    pass


class _CheckedHTTPPool(HTTPConnectionPool):
    ConnectionCls = _CheckedHTTPConnection


class _CheckedHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _CheckedHTTPSConnection


class _CheckedAdapter(HTTPAdapter):
    # Only direct connections. Through a proxy (HTTP_PROXY), it is the proxy that connects.
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {'http': _CheckedHTTPPool, 'https': _CheckedHTTPSPool}


def post_webhook(url, **kwargs):
    """requests.post, refusing this machine with a requests.exceptions.InvalidURL."""
    with requests.Session() as session:
        session.mount('http://', _CheckedAdapter())
        session.mount('https://', _CheckedAdapter())
        try:
            return session.post(url, **kwargs)
        except _ThisMachine:
            raise requests.exceptions.InvalidURL(
                "Webhooks can't be sent to the machine Fireshare runs on (localhost)") from None
