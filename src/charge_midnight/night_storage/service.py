from hashlib import sha256
import json

from ..charge_schedule.service import plan
from ..pulse_feed.service import decode_saved
from ..time_witness.contracts import Anchor, Reference
from .schema import Storage, exists


def enc(data):
    return json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False)


def load(db,name):
    row = exists(db.execute('SELECT * FROM program WHERE name=?',(name,)).fetchone(),'program')
    return plan(json.loads(row['config'])),row['evidence']


def register(db,program):
    row = db.execute('SELECT * FROM program WHERE name=?',(program.name,)).fetchone()
    encoded = enc(program.export())
    if row:
        if row['config'] != encoded:
            raise ValueError('program configuration differs')
        return {'program':program.name,'evidence':row['evidence'],'created':False}
    db.execute('INSERT INTO program VALUES(?,?,0)',(program.name,encoded))
    return {'program':program.name,'evidence':0,'created':True}


def push(db,name,lane,label,text):
    _,revision = load(db,name)
    digest = sha256(text.encode()).hexdigest()
    prior = db.execute('SELECT * FROM evidence WHERE program=? AND kind=? AND label=?',(name,lane,label)).fetchone()
    if prior:
        if prior['digest'] != digest:
            raise ValueError('evidence label reused for different contents')
        return {'inserted':False,'evidence':prior['ordinal'],'digest':digest}
    db.execute('INSERT INTO evidence VALUES(?,?,?,?,?,?)',(name,revision+1,lane,label,digest,text))
    db.execute('UPDATE program SET evidence=? WHERE name=?',(revision+1,name))
    return {'inserted':True,'evidence':revision+1,'digest':digest}


def documents(db,name,kind,ordinal):
    records = db.execute('SELECT document FROM evidence WHERE program=? AND kind=? AND ordinal<=? ORDER BY ordinal',
                         (name,kind,ordinal))
    return (row['document'] for row in records)


def pulses(db,name,ordinal):
    for doc in documents(db,name,'pulse',ordinal):
        yield from decode_saved(doc)


def anchors(db,name,ordinal):
    for doc in documents(db,name,'anchor',ordinal):
        yield from map(Anchor.read,json.loads(doc))


def authorization(db,name,session):
    entry = exists(db.execute('SELECT * FROM authorization WHERE program=? AND session=?',(name,session)).fetchone(),
                   'authorization')
    return Reference.read(json.loads(entry['document'])),entry['evidence']


def add_reference(db,name,reference):
    program,evidence = load(db,name)
    reference.validate(program)
    doc = enc(reference.export())
    incumbent = db.execute('SELECT * FROM authorization WHERE program=? AND session=?',(name,reference.session)).fetchone()
    if incumbent:
        if incumbent['document'] != doc:
            raise ValueError('session authorization is immutable')
        return {'created':False,'session':reference.session,'evidence':incumbent['evidence']}
    db.execute('INSERT INTO authorization VALUES(?,?,?,?)',(name,reference.session,evidence,doc))
    return {'created':True,'session':reference.session,'evidence':evidence}


def catalogue(db,name,by_kind=None):
    load(db,name)
    items = db.execute('SELECT ordinal,kind,label,digest FROM evidence WHERE program=? ORDER BY ordinal',(name,))
    return [dict(row) for row in items if by_kind is None or row['kind']==by_kind]


def evidence_detail(db,name,ordinal):
    row=exists(db.execute('SELECT * FROM evidence WHERE program=? AND ordinal=?',(name,ordinal)).fetchone(),'evidence')
    return {'evidence':ordinal,'kind':row['kind'],'label':row['label'],'digest':row['digest'],
            'records':json.loads(row['document'])}


def reference_index(db,name,meter=None):
    load(db,name)
    rows=db.execute('SELECT evidence,document FROM authorization WHERE program=? ORDER BY session',(name,))
    results=[]
    for row in rows:
        reference=json.loads(row['document'])
        if meter is None or reference['meter']==meter:
            results.append({**reference,'saved_at_evidence':row['evidence']})
    return results
