import json
import socket
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'sdk' / 'python'))
from customer_agent_client import APIError, Client
from support_agent.auth import issue_token
from support_agent.cli import build_handler
from support_agent.handoff import HandoffQueue
from test_helpers import test_agent


class HttpSDKTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.queue = HandoffQueue(Path(self.directory.name) / 'queue.db')
        self.secret = 's' * 48
        handler = build_handler(test_agent(), self.secret, self.queue, None)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.client = Client(self.url, lambda: issue_token('C-1', self.secret))

    def test_truncated_and_ambiguous_request_bodies_are_rejected(self):
        token = issue_token('staff', self.secret)
        body = b'{"question":"Please cancel"}'
        for framing in (f'Content-Length: {len(body) + 5}\r\n',
                        f'Content-Length: {len(body)}\r\nContent-Length: {len(body)}\r\n',
                        f'Content-Length: {len(body)}\r\nTransfer-Encoding: chunked\r\n'):
            with socket.create_connection(('127.0.0.1', self.server.server_port)) as connection:
                connection.settimeout(3)
                headers = ('POST /v1/chat HTTP/1.0\r\n'
                           f'Authorization: Bearer {token}\r\n{framing}\r\n')
                connection.sendall(headers.encode() + body)
                connection.shutdown(socket.SHUT_WR)
                response = connection.recv(4096)
                self.assertIn(b'400 Bad Request', response)
        self.assertEqual(self.queue.list_open(), [])

    def test_versioned_api_and_sdk_handoff_stream(self):
        reply = self.client.ask('Please cancel my order')
        self.assertEqual(reply['outcome'], 'handoff')
        self.assertIsNotNone(self.queue.get(reply['ticket_id']))
        events = list(self.client.stream('Please cancel my order'))
        self.assertEqual(events[-1]['event'], 'done')
        self.assertIn('meta', [event['event'] for event in events])
        self.assertTrue(any(event['event'] == 'chunk' for event in events))
        self.assertEqual(self.client.ready()['status'], 'ready')

    def test_missing_and_invalid_identity(self):
        request = Request(self.url + '/v1/chat', data=b'{"question":"status"}',
                          headers={'Content-Type': 'application/json'})
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 401)
        error.exception.close()
        with self.assertRaises(APIError) as error:
            Client(self.url, 'invalid').ask('status')
        self.assertEqual(error.exception.status, 401)
        self.assertTrue(error.exception.request_id)

    def test_openapi_and_disabled_document_administration(self):
        with urlopen(self.url + '/openapi.json') as response:
            schema = json.load(response)
        self.assertIn('/v1/chat', schema['paths'])
        with self.assertRaises(ValueError):
            self.client.list_documents()
        with self.assertRaises(APIError) as error:
            Client(self.url, 'token', admin_key='admin').list_documents()
        self.assertEqual(error.exception.status, 404)

    def test_client_rejects_invalid_transport_and_large_question(self):
        with self.assertRaises(ValueError):
            Client('http://remote.example', 'token')
        with self.assertRaises(ValueError):
            self.client.ask('a' * 9000)
