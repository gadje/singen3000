import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import score_xml as x
import score_prepare as prep
import job_format


def note(step='D',duration=4,voice='1',tie='',lyric='la'):
    ties=''.join(f'<tie type="{t}"/>' for t in tie.split())
    return f'<note><pitch><step>{step}</step><octave>4</octave></pitch><duration>{duration}</duration>{ties}<voice>{voice}</voice><lyric number="1"><text>{lyric}</text></lyric></note>'


def bar(n,content,attributes=False):
    a='<attributes><divisions>4</divisions><time><beats>2</beats><beat-type>4</beat-type></time></attributes>' if attributes else ''
    return f'<measure number="{n}">{a}{content}</measure>'


def xml(bars):return '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>S</part-name></score-part></part-list><part id="P1">'+''.join(bars)+'</part></score-partwise>'


def mapping(count=1):return {'title':'Synthetic test','composer':'Test fixture','bpm':60,'parts':[{'part_id':'P1','part':'S','staff':'1','voice':'1'}],'ignore_lanes':{},'marks':[[1,.8],[count+1,.8]]}


class Prepare(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.path=self.root/'test.musicxml';self.path.write_text(xml([bar(1,note()+note('E'),True)]))
    def tearDown(self): self.tmp.cleanup()
    def test_linear_score(self):
        s=x.score(self.path,mapping()); self.assertEqual(s['bar_starts_q'],['0','2']);self.assertEqual([n['midi'] for n in s['parts'][0]['notes']],[62,64])
    def test_tied_notes_across_bars(self):
        self.path.write_text(xml([bar(1,note(duration=8,tie='start'),True),bar(2,note(duration=4,tie='stop',lyric='')+note('E'))]))
        s=x.score(self.path,mapping(2));self.assertEqual(s['parts'][0]['notes'][0]['q_duration'],'3');self.assertEqual(len(s['parts'][0]['notes']),2)
    def test_broken_tie(self):
        self.path.write_text(xml([bar(1,note(tie='stop')+note('E'),True)]))
        with self.assertRaises(ValueError): x.score(self.path,mapping())
    def test_unfold_required(self):
        self.path.write_text(xml([bar(1,note()+note('E')+'<barline><repeat direction="backward"/></barline>',True)]))
        with self.assertRaisesRegex(ValueError,'Unfold'): x.score(self.path,mapping())
    def test_wrong_bar_length(self):
        self.path.write_text(xml([bar(1,note(),True)]))
        with self.assertRaisesRegex(ValueError,'duration'): x.score(self.path,mapping())
    def test_explicit_pickup(self):
        self.path.write_text(xml([bar(0,note(),True),bar(1,note()+note('E'))]));m=mapping(2);m['allow_pickup']=True
        self.assertEqual(x.score(self.path,m)['bar_starts_q'],['0','1','3'])
    def test_backup_divisi_requires_mapping(self):
        self.path.write_text(xml([bar(1,note()+note('E')+'<backup><duration>8</duration></backup>'+note('C',voice='2')+note('D',voice='2'),True)]))
        with self.assertRaisesRegex(ValueError,'unselected'): x.score(self.path,mapping())
        m=mapping();m['parts'].append({'part_id':'P1','part':'A','voice':'2'});self.assertEqual(len(x.score(self.path,m)['parts']),2)
    def test_chord_rejected(self):
        second=note('E').replace('<note>','<note><chord/>');self.path.write_text(xml([bar(1,note()+second+note(),True)]))
        with self.assertRaisesRegex(ValueError,'overlapping'):x.score(self.path,mapping())
    def test_no_entities(self):
        with self.assertRaises(ValueError):x.xml_root(b'<!DOCTYPE score-partwise [<!ENTITY leaked SYSTEM "file:///etc/passwd">]><score-partwise/>')
    def test_mxl(self):
        archive=self.root/'test.mxl'
        with zipfile.ZipFile(archive,'w') as z:
            z.writestr('META-INF/container.xml','<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>');z.writestr('score.xml',self.path.read_bytes())
        self.assertEqual(x.score(archive,mapping()),x.score(self.path,mapping()))
    def test_review_and_metadata_binding(self):
        name='Shisakune Symphonic'; inv=({'en/l','en/aa'},{'en':1}); dictionaries={name:{'la':['en/l','en/aa']}}
        with patch.object(prep,'inventory',return_value=inv),patch.object(prep,'dictionaries',return_value=dictionaries):
            d=prep.draft(self.path,self.path,mapping(),self.root)
            with self.assertRaises(ValueError):prep.compile_review(self.path,self.path,d,self.root)
            d.update(score_verified=True,render_permission_confirmed=True,reviewed_by='unit test')
            with self.assertRaisesRegex(ValueError,'confirmed'):prep.compile_review(self.path,self.path,d,self.root)
            for v in d['pronunciations'].values():v['confirmed']=True
            job,meta=prep.compile_review(self.path,self.path,d,self.root)
            self.assertEqual(job['player_metadata_sha256'],prep.data_sha(meta));self.assertEqual(job['frames_total'],172);self.assertEqual(job['bar_frames'],[0,172]);self.assertEqual(job['schema_version'],2);self.assertEqual(job['parts'][0]['syllables'][0]['phonemes'],['l','aa']);self.assertEqual(len(job_format.job_id(job)),64)
            d['score']['parts'][0]['notes'][0]['midi']=99
            with self.assertRaisesRegex(ValueError,'differ'):prep.compile_review(self.path,self.path,d,self.root)
    def test_changed_source(self):
        d={'format':'ueben-reviewed-score-1','source_sha256':'0'*64,'musicxml_sha256':x.digest(self.path)}
        with self.assertRaisesRegex(ValueError,'changed'):prep.compile_review(self.path,self.path,d,self.root)
    def test_no_guessed_syllable(self):
        result=prep.suggestion({'lyric':{'text':'unlisted','syllabic':''}},'Shisakune Symphonic',{'en/aa'},{'en':1},{'Shisakune Symphonic':{}})
        self.assertIsNone(result['phonemes']);self.assertFalse(result['confirmed'])

if __name__=='__main__':unittest.main()
