"""HTTP requests operate the same mounted workrooms as CLI commands."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from urllib.parse import urlsplit
from glazewash.authorization import Permits
from glazewash.delivery import Shop
from glazewash.loss import LossDesk
from glazewash.press import Table
from glazewash.store import Rejected,wire


ROUTES = ('GET /healthz','GET /routes','GET /paper/{form}','GET /permit/{form}','GET /audit/{form}',
          'GET /meter/{form}/{window}','GET /receipt/{form}/{ref}','POST /print','POST /shim')


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def respond(self,status,obj):
        content = (wire(obj)+'\n').encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length',str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        route,*args = urlsplit(self.path).path.strip('/').split('/')
        home = self.server.room
        table = Table(home)
        maps = {('healthz',0):lambda:{'status':'ok'},('routes',0):lambda:{'routes':ROUTES},
                ('paper',1):table.view,('permit',1):Permits(home).scope,('audit',1):LossDesk(home).audit,
                ('meter',2):table.actual,('receipt',2):Shop(home).receipt}
        request = maps.get((route,len(args)))
        if request is None:
            self.respond(404,{'error':'unknown press route'})
            return
        try:
            self.respond(200,request(*args))
        except Rejected as fault:
            self.respond(422,{'error':str(fault)})

    def do_POST(self):
        action = urlsplit(self.path).path.lstrip('/')
        if action not in ('print','shim'):
            self.respond(404,{'error':'unknown press route'})
            return
        try:
            size = int(self.headers.get('Content-Length',''))
            if not 0<size<=32768:
                raise Rejected('invalid request body length')
            result = Shop(self.server.room).execute(action,json.loads(self.rfile.read(size)))
        except (ValueError,UnicodeError) as fault:
            self.respond(422,{'error':str(fault)})
            return
        self.respond(200,result)


def server(room,listen,port):
    service = ThreadingHTTPServer((listen,port),Handler)
    service.room = room
    return service


def serve(room,listen,port):
    with server(room,listen,port) as service:
        print(wire({'port':service.server_port}),flush=True)
        service.serve_forever(poll_interval=.01)
