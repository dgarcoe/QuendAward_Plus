from unittest import TestCase

from .adif import records
from .logbook.importing import import_block


def contact(**extra):
    fields = dict(call='EA1TEST', band='20m', mode='SSB', qso_date='20260628', time_on='1447')
    fields.update(extra)
    return ''.join(f'<{k}:{len(v)}>{v}' for k, v in fields.items()) + '<eor>'


class AdifLimitsTests(TestCase):
    def test_decode_after_reading_lengths_before_limiting(self):
        text = contact(qth='&#1043;' * 20, name='Jos&eacute; &amp; Ana', notes='&#xF1; &copycat;')
        row, = records(text)
        self.assertEqual(row['qth'], 'Г' * 20)
        self.assertEqual(row['name'], 'José & Ana')
        self.assertEqual(row['comment'], 'ñ &copycat;')

    def test_optional_fields(self):
        row, = records(contact(name='á' * 121, qth='x' * 140, comment='y' * 256,
                               rst_sent='5' * 11, rst_rcvd='59', gridsquare='A' * 21))
        self.assertEqual(row['name'], 'á' * 120)
        self.assertEqual(row['qth'], 'x' * 120)
        self.assertEqual(row['comment'], 'y' * 255)
        self.assertEqual((row['rst_sent'], row['rst_rcvd'], row['gridsquare']), ('', '59', ''))

    def test_invalid_identity_does_not_abort_batch(self):
        payload = (contact(call='A'*21) + contact(band='x'*11) + contact(submode='Y'*21)
                   + contact(call='EA1TEST')).encode()
        for limit in (None, 500):
            progress = import_block(payload, 0, len, limit=limit)
            self.assertEqual((progress.inserted, progress.invalid), (1, 3))
