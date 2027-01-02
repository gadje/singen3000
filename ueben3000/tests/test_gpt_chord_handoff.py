import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from gpt_notation import SOL, content_hash, InvalidDraft
from gpt_real_benchmark import norm
from gpt_chord_handoff import normalize, reviewed_consensus, assemble
from gpt_score import write_json
from test_gpt_real_benchmark import fixture, spec

def data():
    s=spec();raw=fixture();v=norm(s,raw)
    p={"model":SOL,"raw":raw,"valid":True,"normalized":v}
    scope={"format":"ueben-real-scope-1","source_sha256":s['source_sha256'],"bar_count":1,
           "quarters_per_bar":[2,1],"lanes":{"S":0,"T":-1},"chunks":[{"page":1,"bbox":[0,0,10000,10000],"bars":[1]}],
           "reviewed_scope":True,"permission_confirmed":True}
    result={"format":"ueben-real-benchmark-1","source_sha256":scope['source_sha256'],"scope":scope,
            "score_verified":False,"chunks":[{"spec":s,"passes":[copy.deepcopy(p),copy.deepcopy(p)],"agreed":v}]}
    plan={"format":"ueben-chord-playback-plan-1","source_sha256":scope['source_sha256'],"scope_sha256":content_hash(scope),
          "title":"Technical test","composer":"Test","bpm":90,"meter":[2,4],"marks":[[1,.7],[2,.7]],
          "linear_playback_reviewed":True,"divisi_assignment_reviewed":True,
          "staves":{"S":{"parts":[{"part":"S1","label":"S1"},{"part":"S2","label":"S2"}],"unison":"both"},
                    "T":{"parts":[{"part":"T","label":"T"}],"unison":"single"}}}
    return result,plan,[(1,s,None)]

class TestChordHandoff(TestCase):
    def test_complete_source_bound_draft(self):
        r,p,entries=data()
        with TemporaryDirectory() as d:
            base=Path(d);write_json(base/'result.json',r);write_json(base/'plan.json',p)
            with patch('gpt_chord_handoff.scope_entries',return_value=entries):
                receipt=assemble(base/'source.pdf',base/'result.json',base/'plan.json',base/'out')
            self.assertEqual(receipt['parts'],3)
            self.assertFalse(receipt['score_verified']);self.assertFalse(receipt['render_permission_confirmed'])
            self.assertTrue((base/'out'/'draft.musicxml').exists())
    def test_incomplete_or_altered_consensus_blocked(self):
        r,p,entries=data()
        for mutate in (lambda r:r['chunks'][0].update(agreed=None),
                       lambda r:r['chunks'][0]['passes'].pop(),
                       lambda r:r['chunks'][0]['passes'][1]['raw']['issues'].append({'bar':1,'lane':'S','detail':'unclear'}),
                       lambda r:r['chunks'][0]['spec'].update(crop_sha256='e'*64)):
            v=copy.deepcopy(r);mutate(v)
            with self.assertRaises(InvalidDraft):reviewed_consensus(v,entries)
    def test_rank_crossing_and_missing_divisi_policy_blocked(self):
        r,p,e=data();bars=reviewed_consensus(r,e)
        changed=copy.deepcopy(bars);changed[0]['lanes'][0]['events'][1]['p']=['G4','A4']
        with self.assertRaises(InvalidDraft):normalize(r['scope'],changed,p)
        p['staves']['S']['unison']='single'
        with self.assertRaises(InvalidDraft):normalize(r['scope'],bars,p)
