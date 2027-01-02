import copy,unittest
from pipeline_notation import parent_grid,parent_cells
def fixture():
 spec={'format':'ueben-transcription-chunk-1','source_sha256':'a'*64,'crop_sha256':'b'*64,'page':1,'bars':[{'bar':i,'quarters_numerator':4,'quarters_denominator':1} for i in [1,2]],'lanes':['S','A','T','B'],'source_reviewed_for_transcription':True,'render_permission_confirmed':True}
 raw={'bars':[{'bar':i,'lanes':[{'lane':l,'events':[{'p':['C4'],'n':4,'d':1,'l':'la','sy':'single','ts':[],'te':[],'u':False}]} for l in spec['lanes']]} for i in [1,2]],'issues':[]}
 return spec,raw
def result(raw):return {'raw':raw,'normalized':None,'valid':False}
class TestParentCells(unittest.TestCase):
 def test_bounded_issue_recovers_unaffected_cells(self):
  s,r=fixture();a=copy.deepcopy(r);b=copy.deepcopy(r)
  a['issues']=[{'bar':2,'lane':'B','detail':'cue ambiguity'}]
  b['issues']=[{'bar':2,'lane':'B','detail':'cue ambiguity'}]
  a['bars'][1]['lanes'][3]['events'][0]['u']=True
  self.assertEqual(len(parent_grid(s,[result(a),result(b)])),7)
  self.assertNotIn((2,'B'),parent_grid(s,[result(a),result(b)]))
 def test_bar_wide_issue_blocks_whole_bar(self):
  s,r=fixture();a=copy.deepcopy(r);a['issues']=[{'bar':2,'lane':None,'detail':'meter ambiguity'}]
  self.assertEqual(set(parent_grid(s,[result(a),result(r)])),{(1,l) for l in s['lanes']})
 def test_unscoped_or_malformed_issue_blocks_every_cell(self):
  s,r=fixture()
  for issue in [{'bar':0,'lane':None,'detail':'unknown scope'},{'bar':2,'lane':'Z','detail':'unknown lane'},'unstructured issue']:
   a=copy.deepcopy(r);a['issues']=[issue];self.assertEqual(parent_cells(s,result(a)),{})
 def test_missing_lane_or_invalid_measure_does_not_get_approved(self):
  s,r=fixture();a=copy.deepcopy(r);a['bars'][1]['lanes'].pop();self.assertEqual(parent_cells(s,result(a)),{})
  a=copy.deepcopy(r);a['bars'][1]['lanes'][2]['events'][0]['n']=3
  self.assertNotIn((2,'T'),parent_grid(s,[result(a),result(r)]));self.assertEqual(len(parent_grid(s,[result(a),result(r)])),7)
 def test_unequal_cells_and_uncertain_events_block(self):
  s,r=fixture();a=copy.deepcopy(r);a['bars'][1]['lanes'][1]['events'][0]['p']=['D4'];a['bars'][0]['lanes'][0]['events'][0]['u']=True
  self.assertEqual(len(parent_grid(s,[result(a),result(r)])),6)
if __name__=='__main__':unittest.main()
