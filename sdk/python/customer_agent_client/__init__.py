"""Dependency-free client for a company's deployed Customer Agent service."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class APIError(Exception):
    def __init__(self, message: str, *, status: int | None = None,
                 request_id: str | None = None, retry_after: str | None = None):
        super().__init__(message)
        self.status, self.request_id, self.retry_after = status, request_id, retry_after


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


class Client:
    """Use HTTPS and a user access token, or a callback that supplies fresh tokens.

    Calls are synchronous. Requests are never automatically retried because chat
    and document upload can create durable records. Stream generators must be
    exhausted or explicitly closed by their caller.
    """
    def __init__(self, base_url: str, token: str | Callable[[], str], *,
                 timeout: float = 60, admin_key: str | None = None):
        parsed = urlsplit(base_url)
        local = parsed.hostname in ('localhost', '127.0.0.1', '::1')
        if (not parsed.hostname or parsed.username or parsed.password or parsed.query or
                parsed.fragment or (parsed.scheme != 'https' and
                                    not (local and parsed.scheme == 'http'))):
            raise ValueError('Use an HTTPS base URL, or HTTP on loopback for development')
        if timeout <= 0:
            raise ValueError('timeout must be positive')
        self.base_url = base_url.rstrip('/')
        self.token, self.timeout, self.admin_key = token, timeout, admin_key

    def _open(self, method, path, data=None, headers=None, *, admin=False):
        request_headers = {'Accept': 'application/json'}
        if admin:
            if not self.admin_key:
                raise ValueError('admin_key is required for document administration')
            request_headers['X-Admin-Key'] = self.admin_key
        else:
            token = self.token() if callable(self.token) else self.token
            if not isinstance(token, str) or not token:
                raise ValueError('A user access token is required')
            request_headers['Authorization'] = f'Bearer {token}'
        request_headers.update(headers or {})
        request = Request(self.base_url + '/v1' + path, data=data,
                          headers=request_headers, method=method)
        try:
            return build_opener(_NoRedirect()).open(request, timeout=self.timeout)
        except HTTPError as exc:
            # Error bodies can contain infrastructure details. Expose stable metadata only.
            error = APIError(f'API returned HTTP {exc.code}', status=exc.code,
                             request_id=exc.headers.get('X-Request-ID'),
                             retry_after=exc.headers.get('Retry-After'))
            exc.close()
            raise error from None
        except (URLError, OSError, HTTPException):
            raise APIError('API connection failed or timed out') from None

    @staticmethod
    def _decode(response):
        try:
            raw = response.read(4 * 1024 * 1024 + 1)
        except (OSError, HTTPException):
            raise APIError('API response could not be read') from None
        if len(raw) > 4 * 1024 * 1024:
            raise APIError('API response exceeds the client size limit')
        try:
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError()
            return result
        except (ValueError, UnicodeDecodeError):
            raise APIError('API returned invalid JSON') from None

    @staticmethod
    def _question(question, order_id):
        if not isinstance(question, str) or not question.strip():
            raise ValueError('question must be a nonblank string')
        if order_id is not None and (not isinstance(order_id, str) or len(order_id) > 64):
            raise ValueError('order_id must be a string of at most 64 characters')
        body = json.dumps({'question': question, 'order_id': order_id}).encode()
        if len(body) > 8192:
            raise ValueError('Request exceeds 8192 bytes')
        return body

    def ask(self, question: str, *, order_id: str | None = None) -> dict:
        with self._open('POST', '/chat', self._question(question, order_id),
                        {'Content-Type': 'application/json'}) as response:
            return self._decode(response)

    def stream(self, question: str, *, order_id: str | None = None) -> Iterator[dict]:
        with self._open('POST', '/chat/stream', self._question(question, order_id),
                        {'Content-Type': 'application/json', 'Accept': 'text/event-stream'}) as response:
            event, data, size = 'message', [], 0
            while True:
                try:
                    raw = response.readline(1024 * 1024 + 1)
                except (OSError, HTTPException):
                    raise APIError('Stream connection failed') from None
                if not raw:
                    raise APIError('Stream ended before completion')
                size += len(raw)
                if size > 1024 * 1024:
                    raise APIError('Stream event exceeds the client size limit')
                try:
                    line = raw.decode('utf-8').rstrip('\r\n')
                    if line.startswith('event:'):
                        event = line[6:].strip()
                    elif line.startswith('data:'):
                        data.append(line[5:].lstrip())
                    elif not line:
                        if data:
                            payload = json.loads('\n'.join(data))
                            if event == 'error':
                                raise APIError('Agent stream failed',
                                               request_id=response.headers.get('X-Request-ID'))
                            yield {'event': event, 'data': payload}
                            if event == 'done':
                                return
                        event, data, size = 'message', [], 0
                except (ValueError, UnicodeDecodeError):
                    raise APIError('Invalid stream event') from None

    def ready(self) -> dict:
        with self._open('GET', '/ready') as response:
            return self._decode(response)

    def list_documents(self) -> dict:
        with self._open('GET', '/admin/documents', admin=True) as response:
            return self._decode(response)

    def upload_document(self, name: str, content: bytes) -> dict:
        if not isinstance(content, bytes) or not 0 < len(content) <= 5 * 1024 * 1024:
            raise ValueError('Document must contain 1 byte to 5 MB')
        with self._open('POST', '/admin/documents', content,
                        {'Content-Type': 'application/octet-stream',
                         'X-Document-Name': quote(name, safe='')}, admin=True) as response:
            return self._decode(response)

    def delete_document(self, document_id: str) -> dict:
        with self._open('DELETE', '/admin/documents/' + quote(document_id, safe=''),
                        admin=True) as response:
            return self._decode(response)


__all__ = ['Client', 'APIError']
