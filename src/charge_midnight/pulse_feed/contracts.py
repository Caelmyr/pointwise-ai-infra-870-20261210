from dataclasses import dataclass
from hashlib import sha256
import json

from ..charge_schedule.contracts import token, whole


@dataclass(frozen=True)
class Pulse:
    meter: str
    epoch: str
    seq: int
    second: int | None
    revision: int
    discarded: bool

    @classmethod
    def decode(cls, raw):
        discarded = raw.get('discarded', False)
        if type(discarded) is not bool:
            raise ValueError('discarded must be Boolean')
        timestamp = None if discarded else whole(raw['local_second'])
        return cls(token(raw['meter']), token(raw['epoch']), whole(raw['seq'], 1), timestamp,
                   whole(raw['revision'], 1), discarded)

    @property
    def key(self):
        return self.meter, self.epoch, self.seq

    def export(self):
        return {'meter': self.meter, 'epoch': self.epoch, 'seq': self.seq,
                'local_second': self.second, 'revision': self.revision, 'discarded': self.discarded}


@dataclass(frozen=True)
class Capture:
    name: str
    rows: tuple[Pulse, ...]

    @classmethod
    def decode(cls, raw):
        if type(raw['pulses']) is not list or not 1 <= len(raw['pulses']) <= 50000:
            raise ValueError('capture requires between 1 and 50000 pulses')
        return cls(token(raw['capture']), tuple(Pulse.decode(row) for row in raw['pulses']))

    def text(self):
        normalized = sorted({json.dumps(row.export(), sort_keys=True, separators=(',', ':')) for row in self.rows})
        return '[' + ','.join(normalized) + ']'

    def digest(self):
        return sha256(self.text().encode()).hexdigest()


@dataclass(frozen=True)
class Selection:
    usable: dict[tuple, Pulse]
    rejected: dict[tuple, str]

    def records(self, meter):
        return sorted((pulse for pulse in self.usable.values() if pulse.meter == meter),
                      key=lambda pulse: (pulse.epoch, pulse.seq))
