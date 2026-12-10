import json

from ..night_storage import service as night
from ..usage_ledger.service import compare
from .contracts import Order, assessment
from .settlement import witnessed_settlement


def read(db,name,session):
    row = db.execute('SELECT document FROM statement WHERE program=? AND session=?',(name,session)).fetchone()
    return json.loads(row['document']) if row else None


def held(db,name,session):
    row = db.execute('SELECT reason,evidence FROM review_hold WHERE program=? AND session=?',(name,session)).fetchone()
    return dict(row) if row else None


def review(db,name,session):
    program, evidence = night.load(db,name)
    reference, original = night.authorization(db,name,session)
    audit = compare(program,night.pulses(db,name,evidence),reference)
    settle = witnessed_settlement(program,night.pulses(db,name,evidence),
                                  night.anchors(db,name,evidence),reference)
    view = {key: settle[key] for key in ('state','expected_wh','recorded_wh','attributed_wh',
                                         'reasons','ranges','sequence_gaps')}
    return {'program':name,'reference':reference.export(),'authorization_evidence':original,'evidence':evidence,
            'report':audit,'settlement':view,'hold':held(db,name,session),'issued':read(db,name,session)}


def issue(db,name,payload):
    order = Order.read(payload)
    prior = read(db,name,order.session)
    if prior:
        if prior['order'] != order.explain():
            raise ValueError('session already has an issued receipt')
        return prior
    program, evidence = night.load(db,name)
    reference,_ = night.authorization(db,name,order.session)
    settle = witnessed_settlement(program,night.pulses(db,name,evidence),
                                  night.anchors(db,name,evidence),reference)
    result = assessment(program,order,reference,evidence,settle)
    details = {'reasons':settle['reasons'],'ranges':settle['ranges']}
    if result.state != 'authorized':
        if result.state in ('mismatch','review','insufficient_evidence'):
            db.execute('INSERT INTO review_hold VALUES(?,?,?,?) ON CONFLICT(program,session) '
                       'DO UPDATE SET reason=excluded.reason,evidence=excluded.evidence',
                       (name,order.session,result.state,evidence))
        return {'order':order.explain(),**result.export(),**details}
    duplicate = db.execute('SELECT session FROM statement WHERE program=? AND receipt=?',(name,order.receipt)).fetchone()
    if duplicate:
        raise ValueError('receipt ID is already assigned')
    final = {'order':order.explain(),**result.export(),**details,'basis':settle['result']}
    db.execute('INSERT INTO statement VALUES(?,?,?,?,?)',(name,order.session,order.receipt,evidence,night.enc(final)))
    db.execute('DELETE FROM review_hold WHERE program=? AND session=?',(name,order.session))
    return final


def index(db,name):
    _, generation = night.load(db,name)
    rows = db.execute('SELECT * FROM review_hold WHERE program=? ORDER BY session',(name,))
    records = [{'session':row['session'],'reason':row['reason'],'evidence':row['evidence'],
                'fresh':row['evidence']==generation} for row in rows]
    return {'program':name,'evidence':generation,'holds':records}


def by_receipt(db,name,receipt):
    row = db.execute('SELECT document FROM statement WHERE program=? AND receipt=?',(name,receipt)).fetchone()
    if not row:
        raise ValueError('unknown issued charge receipt')
    return json.loads(row['document'])


def portfolio(db,name):
    night.load(db,name)
    rows = db.execute('SELECT * FROM statement WHERE program=? ORDER BY session',(name,))
    bills = [json.loads(row['document']) for row in rows]
    return {'program':name,'receipts':[item['order']['receipt'] for item in bills],
            'settled_wh':sum(item['observed_wh'] for item in bills)}


def statement_at(db,name,session,evidence):
    _,latest=night.load(db,name)
    if not 0<=evidence<=latest:
        raise ValueError('statement query exceeds evidence history')
    reference,started=night.authorization(db,name,session)
    receipt=read(db,name,session)
    current=None
    if receipt and receipt['evidence']<=evidence:
        current=receipt
    return {'session':reference.session,'evidence':evidence,'found_authorization':started<=evidence,
            'state':'issued' if current else 'unissued','receipt':current}


def invoice_detail(db,name,session):
    record=read(db,name,session)
    if record is None:
        return {'session':session,'state':'open','hold':held(db,name,session)}
    period=record['basis']['period']
    total=sum(item['wh'] for item in record['basis']['pulses'])
    epochs=record['basis']['summary']['epochs']
    return {'session':session,'state':'issued','period':period,'epoch_counts':epochs,
            'consistent_wh':total==record['observed_wh'],'receipt':record['order']['receipt'],'energy_wh':total}


def settlement_queue(db,name,clock):
    receipts=portfolio(db,name)['receipts']
    result=[]
    for terms in night.reference_index(db,name):
        session=terms['session']
        if read(db,name,session) is not None:
            continue
        decision=held(db,name,session)
        if clock>=terms['expires']:
            eligible='expired'
        elif clock<terms['period'][1]:
            eligible='collecting'
        elif decision:
            eligible='on_hold'
        else:
            eligible='reviewable'
        result.append({'session':session,'meter':terms['meter'],'eligibility':eligible,'hold':decision})
    return {'program':name,'clock':clock,'closed':len(receipts),'sessions':result}


def eligible_after(db,name,session):
    reference,_=night.authorization(db,name,session)
    return {'session':session,'open_from':reference.period.end,'expires':reference.expires,
            'already_issued':read(db,name,session) is not None,'hold':held(db,name,session)}


def reading_ids(db,name,session):
    statement=read(db,name,session)
    if statement is None:
        raise ValueError('session has no issued statement')
    rows=statement['basis']['pulses']
    return {'session':session,'receipt':statement['order']['receipt'],'evidence':statement['evidence'],
            'reading_keys':[[row['epoch'],row['seq']] for row in rows]}
