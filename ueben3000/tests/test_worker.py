import json
from pathlib import Path
import sys
import tempfile
import unittest
import hashlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import job_format
import worker


def legacy_fixture():
    return {'schema_version': 1, 'source_sha256': hashlib.sha256(b'synthetic').hexdigest(),
            'title': 'Synthetic fixture', 'score_verified': True, 'render_permission_confirmed': True,
            'reviewed_by': 'test', 'sample_rate': 44100, 'hop_size': 512, 'frames_total': 20,
            'parts': [{'part': 'S', 'phrases': [{'start_frame': 1, 'phonemes': ['SP','en/aa'],
              'durations': [2,8], 'f0_runs': [[2,0],[8,220]], 'language_ids': [0,1]}]}]}


def fixture():
    return {'schema_version':2,'synthesis_profile':job_format.PROFILE,
            'source_sha256':hashlib.sha256(b'synthetic native').hexdigest(),
            'title':'Synthetic fixture','score_verified':True,'render_permission_confirmed':True,
            'reviewed_by':'test','sample_rate':44100,'hop_size':512,'frames_total':86,
            'bar_frames':[0,86],'parts':[{'part':'S','syllables':[{'phonemes':['l','aa'],
            'nucleus':1,'language':'en','notes':[{'start_frame':0,'end_frame':86,'midi':57}]}]}]}


class Validation(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(len(job_format.job_id(fixture())), 64)

    def test_review_gate(self):
        for field in ('score_verified', 'render_permission_confirmed'):
            job = fixture(); job[field] = False
            with self.assertRaises(ValueError):
                job_format.validate(job)

    def test_wrong_pitch_length(self):
        job = legacy_fixture(); job['parts'][0]['phrases'][0]['f0_runs'][-1][0] = 7
        with self.assertRaises(ValueError):
            job_format.validate(job)

    def test_overlapping(self):
        job = fixture(); job['parts'][0]['syllables'] *= 2
        with self.assertRaises(ValueError):
            job_format.validate(job)

    def test_bad_values(self):
        job = fixture(); job['parts'][0]['syllables'][0]['notes'][0]['midi'] = float('nan')
        with self.assertRaises(ValueError):
            job_format.validate(job)

    def test_voice_whitelist(self):
        job = fixture(); job['parts'][0]['part'] = '../../escape'
        with self.assertRaises(ValueError):
            job_format.validate(job)


class Queue(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.db = worker.connect(self.root)

    def tearDown(self):
        self.db.close(); self.folder.cleanup()

    def test_idempotent(self):
        ident, added = worker.enqueue(self.db, fixture())
        self.assertTrue(added)
        self.assertEqual(worker.enqueue(self.db, fixture()), (ident, False))
        self.assertEqual(worker.claim(self.db)['id'], ident)
        self.assertIsNone(worker.claim(self.db))
        worker.finish(self.db, ident, 'Failed', error='test')
        worker.change_state(self.db, ident, 'Failed', 'Queued')
        self.assertEqual(worker.claim(self.db)['attempt'], 1)

    def test_legacy_rejected(self):
        job_format.validate(legacy_fixture())
        with self.assertRaisesRegex(ValueError,'Legacy fixed-pitch'):
            worker.enqueue(self.db,legacy_fixture())

    def test_lock_before_interruption_recovery(self):
        ident,_=worker.enqueue(self.db,fixture())
        worker.claim(self.db)
        runtime=worker.install_scripts(self.root)
        with worker.exclusive(runtime/'queue.lock'):
            with self.assertRaises(BlockingIOError):worker.run(self.root,self.db,1)
        self.assertEqual(self.db.execute("SELECT state FROM jobs WHERE id=?",(ident,)).fetchone()['state'],'Rendering')

    def test_duplicate_source_before_review(self):
        worker.enqueue(self.db, fixture())
        changed = fixture(); changed['title'] = 'another revision'
        with self.assertRaises(ValueError):
            worker.enqueue(self.db, changed)

    def test_reopen_persistent(self):
        ident, _ = worker.enqueue(self.db, fixture())
        self.db.close(); self.db = worker.connect(self.root)
        self.assertEqual(worker.claim(self.db)['id'], ident)

    def test_no_approval_before_review(self):
        ident, _ = worker.enqueue(self.db, fixture())
        with self.assertRaises(ValueError):
            worker.change_state(self.db, ident, 'Needs review', 'Approved')

    def test_worker_lock(self):
        with worker.exclusive(self.root / 'worker.lock'):
            with self.assertRaises(BlockingIOError):
                with worker.exclusive(self.root / 'worker.lock'):
                    pass

    def test_runtime_source_integrity(self):
        runtime = worker.install_scripts(self.root)
        (runtime / 'renderer.py').write_text('changed')
        with self.assertRaises(RuntimeError):
            worker.install_scripts(self.root)


if __name__ == '__main__':
    unittest.main()
