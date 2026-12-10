from dataclasses import dataclass

from ..charge_schedule.contracts import Range, token, whole


@dataclass(frozen=True)
class Anchor:
    meter: str
    epoch: str
    source: str
    local: int
    utc: int
    session: str

    @classmethod
    def read(cls, raw):
        return cls(token(raw['meter']), token(raw['epoch']), token(raw['source']), whole(raw['local_second']),
                   whole(raw['utc_second']), token(raw['session']))

    @property
    def offset(self):
        return self.local - self.utc

    def export(self):
        return {'meter': self.meter, 'epoch': self.epoch, 'source': self.source, 'local_second': self.local,
                'utc_second': self.utc, 'session': self.session}


@dataclass(frozen=True)
class Reference:
    session: str
    meter: str
    source: str
    period: Range
    expected_wh: int
    expires: int

    @classmethod
    def read(cls, raw):
        window = Range.read(raw['period'])
        return cls(token(raw['session']), token(raw['meter']), token(raw['source']), window,
                   whole(raw['expected_wh']), whole(raw['expires'], window.end))

    def export(self):
        return {'session': self.session, 'meter': self.meter, 'source': self.source, 'period': self.period.export(),
                'expected_wh': self.expected_wh, 'expires': self.expires}

    def validate(self, program):
        unit = program.lookup(self.meter)
        if self.source == unit.origin:
            raise ValueError('reference is controlled by primary meter source')
        if self.period.overlap(program.period) != self.period:
            raise ValueError('reference outside program')
        surviving = [window.overlap(self.period) for window in unit.availability]
        if not any(surviving):
            raise ValueError('no operating availability during session')
