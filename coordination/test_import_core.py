from unittest import TestCase

from .logbook.importing import Progress, import_block

CONTACT = b'<call:4>ea1a<qso_date:8>20261224<time_on:4>1259<freq:6>14.250<mode:3>SSB'
HEADER = 'Estación<EOH>'.encode()


class ImportTests(TestCase):
    def test_resume_counts_conflicts_and_invalid_rows(self):
        first = HEADER + CONTACT + b'<eor><call:1>X<EOR />'
        payload = first + CONTACT + b'<EOR>'
        rows = []

        def store(items):
            new = [item for item in items if item not in rows]
            rows.extend(new)
            return len(new)

        block = import_block(payload, 0, store, limit=2)
        self.assertEqual(block, Progress(len(first), 2, 1, 0, 1))
        self.assertEqual(
            import_block(payload, block.offset, store), Progress(len(payload), 1, 0, 1, 0)
        )
        self.assertEqual(rows[0]['band'], '20m')
        self.assertNotIn('batch_id', rows[0])

    def test_sync_and_worker_agree(self):
        payload = HEADER + (CONTACT + b'<band:3>40m<submode:3>usb<eor>') * 501
        for limit in (None, 500):
            offset = 0
            rows = []

            def store(items):
                rows.extend(items)
                return len(items)

            while offset < len(payload):
                offset = import_block(payload, offset, store, limit=limit).offset
            self.assertEqual(len(rows), 501)
            self.assertEqual({(r['band'], r['mode']) for r in rows}, {('40m', 'USB')})

    def test_store_failure_propagates(self):
        def fail(items):
            raise OSError

        with self.assertRaises(OSError):
            import_block(CONTACT + b'<eor>', 0, fail)
