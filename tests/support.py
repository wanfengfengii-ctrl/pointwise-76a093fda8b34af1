import socket
import tempfile
import threading
import unittest
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from desk.web import WorkroomHandler, create_server, initialize_workroom, load_demo
from proof.intake import connect


class NativePage(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.forms = {}
        self.elements = {}
        self.form = None
        self.feed(html)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if 'id' in attrs:
            self.elements[attrs['id']] = attrs
        if tag == 'form':
            self.form = (attrs.get('method', 'get'), attrs['action'], {})
            self.forms[attrs['id']] = self.form
        elif tag == 'input' and self.form is not None and 'name' in attrs:
            self.form[2][attrs['name']] = attrs.get('value', '')

    def handle_endtag(self, tag):
        if tag == 'form':
            self.form = None

    def record_id(self, element):
        return int(self.elements[element]['data-id'])


class ReplyControlledHandler(WorkroomHandler):
    def log_message(self, format, *args):
        pass

    def _send(self, status, content, content_type='text/html; charset=utf-8'):
        if self.path == '/orders/submit' and status == 200 and self.server.drop_cut_reply.is_set():
            self.server.drop_cut_reply.clear()
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        super()._send(status, content, content_type)


class BrowserCase(unittest.TestCase):
    paper = 'BLOCK-01'

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='workroom-regression-')
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / 'workroom.sqlite3'
        self.opener = build_opener(ProxyHandler({}))
        self.server = None
        self.addCleanup(self.stop_server)
        with self.db() as db:
            initialize_workroom(db)
        self.start_server()

    def db(self):
        return closing(connect(self.database))

    def start_server(self):
        self.server = create_server(self.database, handler=ReplyControlledHandler)
        self.server.drop_cut_reply = threading.Event()
        self.address = f'http://127.0.0.1:{self.server.server_port}'
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()

    def stop_server(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=3)
            self.assertFalse(self.thread.is_alive(), '环回服务未退出')
            self.server = None

    def restart(self):
        self.stop_server()
        with self.db() as db:
            initialize_workroom(db)
        self.start_server()

    def request(self, path, fields=None):
        payload = None if fields is None else urlencode(fields).encode('ascii')
        request = Request(self.address + path, data=payload)
        try:
            response = self.opener.open(request, timeout=4)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read().decode('utf-8')

    def browser_form(self, document, form_id):
        method, action, fields = NativePage(document).forms[form_id]
        self.assertEqual(method, 'post')
        return action, fields.copy()

    def submit(self, document, form_id, **fields):
        action, values = self.browser_form(document, form_id)
        values.update(fields)
        return self.request(action, values)

    def count(self, table):
        with self.db() as db:
            return db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def seed(self):
        with self.db() as db:
            return load_demo(db)

    def open_proof(self):
        self.seed()
        status, body = self.request('/draft?paper=' + self.paper)
        self.assertEqual(status, 200)
        status, body = self.submit(body, 'freeze-proof')
        self.assertEqual(status, 201, body)
        proof_id = NativePage(body).record_id('proof-record')
        status, body = self.request(f'/proof?id={proof_id}')
        self.assertEqual(status, 200, body)
        root = NativePage(body).record_id('bench-root')
        return proof_id, root, body

    def issue(self, page, piece_id, axis='x', mm=4):
        status, confirmation = self.submit(page, f'issue-{piece_id}', axis=axis, mm=mm)
        self.assertEqual(status, 201, confirmation)
        return NativePage(confirmation).record_id('order-record'), confirmation

    def onsite(self, page, piece_id, axis, mm):
        status, result = self.submit(page, f'onsite-{piece_id}', axis=axis, mm=mm)
        self.assertEqual(status, 201, result)
        return NativePage(result).record_id('cut-receipt'), result

    def pickup(self, result, piece_id):
        status, page = self.submit(result, f'pickup-{piece_id}')
        self.assertEqual(status, 201, page)
        return NativePage(page).record_id('pickup-record'), page
