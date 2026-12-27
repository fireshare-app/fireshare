"""Webhooks never reach services on this machine."""
import http.server
import socket
import threading
import unittest
from unittest import mock

import requests

from apptest import AppTestCase


class _Server(http.server.ThreadingHTTPServer):
    """Counts connections that sent something, and keeps the requests."""
    daemon_threads = True

    def __init__(self, redirect_to=None):
        self.got = []
        self.redirect_to = redirect_to
        super().__init__(('127.0.0.1', 0), _Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]

    def handle_error(self, request, client_address):
        pass


class _Handler(http.server.BaseHTTPRequestHandler):
    def parse_request(self):
        self.server.got.append(self.raw_requestline)
        return super().parse_request()

    def do_POST(self):
        self.server.got[-1] = (self.path, self.rfile.read(int(self.headers['Content-Length'])))
        self.send_response(307 if self.server.redirect_to else 200)
        if self.server.redirect_to:
            self.send_header('Location', self.server.redirect_to)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def log_message(self, *args):
        pass


def resolves_to(address):
    def getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, port))]
    return mock.patch('socket.getaddrinfo', getaddrinfo)


class WebhookPostTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.server = self.serve()

    def serve(self, **kwargs):
        server = _Server(**kwargs)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def post(self, url):
        from fireshare.webhook_post import post_webhook
        return post_webhook(url, json={'a': 1}, timeout=5)

    def elsewhere(self, *answers):
        """Take loopback for another machine, for the connections given."""
        return mock.patch('fireshare.webhook_post._is_this_machine', side_effect=answers)

    def test_which_addresses_are_this_machine(self):
        from fireshare.webhook_post import _is_this_machine
        for address in ('127.0.0.1', '127.8.8.8', '0.0.0.0', '::1', '::', '::ffff:127.0.0.1'):
            self.assertTrue(_is_this_machine(address), address)
        for address in ('192.168.1.5', '10.0.0.2', '172.17.0.1', '8.8.8.8', 'fe80::1%en0', '::ffff:10.0.0.2'):
            self.assertFalse(_is_this_machine(address), address)

    def test_nothing_is_sent_to_this_machine(self):
        for host in ('127.0.0.1', 'localhost', '127.1', '0.0.0.0'):
            for scheme in ('http', 'https'):
                with self.assertRaises(requests.exceptions.RequestException, msg=(scheme, host)):
                    self.post(f'{scheme}://{host}:{self.server.port}/')
        self.assertEqual(self.server.got, [])

    def test_a_name_that_leads_here_is_refused(self):
        with resolves_to('127.0.0.1'), self.assertRaises(requests.exceptions.InvalidURL):
            self.post(f'http://hooks.example.com:{self.server.port}/')
        self.assertEqual(self.server.got, [])

    def test_a_redirect_here_is_refused(self):
        outside = self.serve(redirect_to=f'http://127.0.0.1:{self.server.port}/inside')
        with self.elsewhere(False, True), self.assertRaises(requests.exceptions.InvalidURL):
            self.post(f'http://127.0.0.1:{outside.port}/')
        self.assertEqual(len(outside.got), 1)
        self.assertEqual(self.server.got, [])

    def test_other_machines_get_the_webhook(self):
        with self.elsewhere(False):
            self.assertEqual(self.post(f'http://127.0.0.1:{self.server.port}/hook').status_code, 200)
        self.assertEqual(self.server.got, [('/hook', b'{"a": 1}')])

    def test_the_test_buttons_say_why(self):
        self.login()
        url = f'http://127.0.0.1:{self.server.port}/inside'
        for route in ('/api/test-webhook', '/api/test-discord-webhook'):
            response = self.client.post(route, json={'webhook_url': url, 'payload': {'a': 1}})
            self.assertEqual(response.status_code, 500)
            self.assertIn('localhost', response.get_json()['error'])
        self.assertEqual(self.server.got, [])

    def test_the_saved_webhooks_are_checked_too(self):
        from fireshare import cli, live_announce
        url = f'http://127.0.0.1:{self.server.port}/'
        self.assertEqual(cli.send_generic_webhook(url, custom_payload={'a': 1})['status'], 'error')
        self.assertEqual(cli.send_discord_webhook(url, 'https://x')['status'], 'error')
        for frame in (None, b'jpeg'):
            with self.assertRaises(requests.exceptions.InvalidURL):
                live_announce.post(url, {'content': 'live'}, frame)
        self.assertEqual(self.server.got, [])


if __name__ == '__main__':
    unittest.main()
