from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
from src.engine import connect,health,brief,ask_metrics,SPEC,ROOT
import json,datetime,decimal

def encode(v):
    if isinstance(v,decimal.Decimal): return float(v)
    return str(v)

class handler(BaseHTTPRequestHandler):
    def send_json(self,data,status=200):
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(json.dumps(data,default=encode).encode())
    def do_GET(self):
        args={k:v[0] for k,v in parse_qs(urlsplit(self.path).query).items()}
        if args.get('action')=='governance':
            return self.send_json({'spec':SPEC,'evaluation':json.loads((ROOT/'data/evaluation.json').read_text())})
        try:
            for k in ('start','end','day'):
                if k in args:datetime.date.fromisoformat(args[k])
        except ValueError:return self.send_json({},400)
        with connect() as db:
            data=health(db,args)
            data.update(brief(data) if args.get('action')=='brief' else {})
        self.send_json(data)
    def do_POST(self):
        if int(self.headers.get('Content-Length',0))>2048:return self.send_json({},413)
        try:
            question=json.loads(self.rfile.read(int(self.headers['Content-Length'])))['question']
            if not isinstance(question,str) or not 1<=len(question)<=350:raise ValueError()
        except (TypeError,ValueError,KeyError):return self.send_json({},400)
        with connect() as db:self.send_json(ask_metrics(db,question))
