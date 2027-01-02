import copy,unittest
from fractions import Fraction
from pipeline import digest
from performance_timing import apply_timing,required_positions
from job_format import PROFILE,note_grid

class TimedScore(unittest.TestCase):
 def setUp(self):
  self.c={'source_sha':'a'*64,'musicxml_sha':'b'*64}
  self.p={'bpm':60,'bar_starts_q':['0','1','2'],'printed_bars':[1,2],'parts':[{'part':'S','label':'S','notes':[{'q_start':'0','q_duration':'3/4','midi':60},{'q_start':'3/4','q_duration':'1/4','midi':62},{'q_start':'1','q_duration':'1','midi':64}]},{'part':'B','label':'B','notes':[{'q_start':'0','q_duration':'2','midi':48}]}]}
  fr=lambda q:round(Fraction(q)*44100/512)
  self.m={'format':'Singen3000-1','sha256':self.c['source_sha'],'title':'Original technical fixture','composer':'Test','bpm':60,'voices':['S','B'],'starts':[0.,1.,2.],'printedBars':[1,2],'music':[[0.,.75,0,[60]],[0.,2.,1,[48]],[.75,.25,0,[62]],[1.,1.,0,[64]]],'marks':[[1,1],[3,1]]}
  self.j={'schema_version':2,'synthesis_profile':PROFILE,'title':self.m['title'],'source_sha256':self.c['source_sha'],'musicxml_sha256':self.c['musicxml_sha'],'review_sha256':'c'*64,'player_metadata_sha256':digest(self.m),'score_verified':True,'render_permission_confirmed':True,'reviewed_by':'Test','sample_rate':44100,'hop_size':512,'frames_total':fr(2),'bar_frames':[fr(0),fr(1),fr(2)],'parts':[{'part':p['part'],'syllables':[{'phonemes':['aa'],'nucleus':0,'language':'en','notes':[{'start_frame':fr(n['q_start']),'end_frame':fr(Fraction(n['q_start'])+Fraction(n['q_duration'])),'midi':n['midi']}]} for n in p['notes']]} for p in self.p['parts']]}
  self.t={'format':'ueben-reviewed-performance-timing-1','source_sha':self.c['source_sha'],'canonical_sha':digest(self.c),'method':'independent-visual-performance-review','anchors':[['0','0'],['3/4','2/3'],['1','1'],['2','5/2']],'beat_positions':['0','1']}
 def test_explicit_swing_and_ritardando_map_all_stems_and_player(self):
  j,m=apply_timing(self.j,self.m,self.c,self.p,self.t)
  self.assertEqual(m['starts'],[0.,1.,2.5]);self.assertEqual(m['beatTimes'],[0.,1.])
  self.assertAlmostEqual(m['music'][0][1],2/3);self.assertAlmostEqual(m['music'][2][0],2/3)
  self.assertEqual(note_grid(j['parts'][1])[0]['end_frame'],j['frames_total'])
  self.assertEqual(note_grid(j['parts'][0])[1]['start_frame'],note_grid(j['parts'][0])[0]['end_frame'])
  self.assertEqual(j['player_metadata_sha256'],digest(m));self.assertNotEqual(self.j['review_sha256'],j['review_sha256']);self.assertEqual(j['synthesis_profile'],self.j['synthesis_profile']);self.assertEqual(self.j['frames_total'],round(2*44100/512))
 def test_no_missing_or_wrong_source_or_reversed_or_approximate_anchor(self):
  for change in ('missing','source','reversed','float','beat'):
   t=copy.deepcopy(self.t)
   if change=='missing':t['anchors'].pop(1)
   if change=='source':t['source_sha']='f'*64
   if change=='reversed':t['anchors'][1][1]='2'
   if change=='float':t['anchors'][1][1]=.666666
   if change=='beat':t['beat_positions']=['0']
   with self.assertRaises(ValueError):apply_timing(self.j,self.m,self.c,self.p,t)
 def test_timing_cannot_modify_notes_or_unverified_base(self):
  j=copy.deepcopy(self.j);j['parts'][0]['syllables'][0]['notes'][0]['midi']=61
  with self.assertRaises(ValueError):apply_timing(j,self.m,self.c,self.p,self.t)
  self.assertEqual(required_positions(self.p),{Fraction(0),Fraction(3,4),Fraction(1),Fraction(2)})
if __name__=='__main__':unittest.main()
