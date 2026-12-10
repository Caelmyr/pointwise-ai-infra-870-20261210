from dataclasses import dataclass

from ..charge_schedule.contracts import token, whole


@dataclass(frozen=True)
class Order:
    session: str
    receipt: str
    evidence: int
    now: int

    @classmethod
    def read(cls,item):
        return cls(token(item['session']),token(item['receipt']),whole(item['evidence']),whole(item['now']))

    def explain(self):
        return {'session':self.session,'receipt':self.receipt,'evidence':self.evidence,'now':self.now}


@dataclass(frozen=True)
class Assessment:
    state: str
    evidence: int
    expected_wh: int
    observed_wh: int | None

    def export(self):
        return {'state':self.state, 'evidence':self.evidence, 'expected_wh':self.expected_wh,
                'observed_wh':self.observed_wh}


def assessment(program, order, reference, evidence, settle):
    amount = settle['attributed_wh']
    if order.evidence != evidence:
        state = 'stale_evidence'
    elif not reference.period.end <= order.now < reference.expires:
        state = 'outside_receipt_window'
    elif settle['state'] != 'matched':
        state = settle['state']
    elif amount > program.allowance_wh:
        state = 'exceeds_allowance'
    else:
        state = 'authorized'
    return Assessment(state,evidence,reference.expected_wh,amount)
