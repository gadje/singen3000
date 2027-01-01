import copy,unittest
from pipeline_notation import parent_grid,equivalent_notation
from gpt_real_benchmark import norm
from test_gpt_real_benchmark import spec,fixture
class TypographicComparison(unittest.TestCase):
 def test_only_apostrophe_is_equivalent(self):
  a=fixture();b=copy.deepcopy(a)
  ev=a['bars'][0]['lanes'][0]['events'][0];ev['l']="can't"
  b['bars'][0]['lanes'][0]['events'][0]['l']='can’t'
  pa={'valid':True,'normalized':norm(spec(),a)}
  pb={'valid':True,'normalized':norm(spec(),b)}
  self.assertEqual(len(parent_grid(spec(),[pa,pb])),len(spec()['lanes']))
  self.assertEqual(equivalent_notation(pa['normalized']),equivalent_notation(pb['normalized']))
  b['bars'][0]['lanes'][0]['events'][0]['l']='can'
  pb={'valid':True,'normalized':norm(spec(),b)}
  self.assertEqual(len(parent_grid(spec(),[pa,pb])),len(spec()['lanes'])-1)
