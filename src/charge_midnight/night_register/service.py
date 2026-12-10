from ..charge_schedule.contracts import token, whole
from ..charge_statement import service as statements
from ..night_storage import service as night
from . import views


def review(db,body):
    return statements.review(db,views.name(body),token(body['session']))


def receipt(db,body):
    program=views.name(body)
    if 'session' in body:
        session=token(body['session'])
        if body.get('reading_keys') is True:
            return statements.reading_ids(db,program,session)
        if 'evidence' in body:
            return statements.statement_at(db,program,session,whole(body['evidence']))
        if body.get('schedule') is True:
            return statements.eligible_after(db,program,session)
        return statements.invoice_detail(db,program,session)
    if 'receipt' in body:
        return statements.by_receipt(db,program,token(body['receipt']))
    return statements.portfolio(db,program)


def history(db,body):
    program=views.name(body)
    if 'ordinal' in body:
        return night.evidence_detail(db,program,whole(body['ordinal'],1))
    if body.get('authorizations') is True:
        return {'sessions':night.reference_index(db,program,body.get('meter'))}
    return {'records':night.catalogue(db,program,body.get('kind'))}


def holds(db,body):
    name=views.name(body)
    if 'now' in body:
        return statements.settlement_queue(db,name,whole(body['now']))
    return statements.index(db,name)


def issue(db,body):
    return statements.issue(db,views.name(body),body)


class Desk:
    edits={'register':views.register,'upload':views.upload,'anchors':views.anchors,'authorize':views.authorize,'issue':issue}
    queries={'audit':views.audit,'clock':views.inspect_clock,'sequence':views.pulse_trace,'usage-detail':views.usage_detail,
             'schedule':views.calendar,'review':review,'hold-board':holds,
             'receipt':receipt,'evidence':history}
    routes=tuple(sorted(edits.keys()|queries.keys()))

    def __init__(self,path):
        self.storage=night.Storage(path)

    def operate(self,operation,body):
        if type(body) is not dict:
            raise ValueError('operation payload must be a JSON object')
        handle=self.edits.get(operation) or self.queries.get(operation)
        if handle is None:
            raise ValueError('unknown operation')
        with self.storage.session('write' if operation in self.edits else 'read') as db:
            return handle(db,body)


def roster():
    return {'program':'B12','period':[0,100],'allowance_wh':100,'meters':[
        {'meter':'A','origin':'meter-firmware','pulse_wh':5,'availability':[[30,90]]}]}


def sample_pulses():
    return {'program':'B12','capture':'overnight','pulses':[
        {'meter':'A','epoch':'boot1','seq':index,'local_second':value,'revision':1}
        for index,value in enumerate([48,52,56,60],1)]}


def sample_anchors():
    return {'program':'B12','label':'synchronization','anchors':[
        {'meter':'A','epoch':'boot1','source':source,'local_second':local,'utc_second':local-2,'session':'charge-12'}
        for source,local in [('clock-west',44),('clock-east',60)]]}


def sample_session(wh=15):
    return {'program':'B12','session':'charge-12','meter':'A','source':'central-gate','period':[40,60],
            'expected_wh':wh,'expires':86}


def sample_order(evidence=2):
    return {'program':'B12','session':'charge-12','receipt':'night-12','evidence':evidence,'now':65}


def demo(desk):
    desk.operate('register',roster())
    desk.operate('upload',sample_pulses())
    desk.operate('anchors',sample_anchors())
    desk.operate('authorize',sample_session())
    review=desk.operate('review',{'program':'B12','session':'charge-12'})
    evidence=desk.operate('clock',{'program':'B12','meter':'A'})
    result=desk.operate('issue',sample_order())
    return {'recorded_wh':review['report']['metered_wh'],'clock_evidence':evidence,'receipt':result}
