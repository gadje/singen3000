import unittest
from test_pipeline_intake import Intake
from pipeline_intake import attach_rights,do_rights
from source_register_client import register_for_publication
class Registration(unittest.TestCase):
    def setUp(self):
        self.fixture=Intake();self.fixture.setUp();self.p=self.fixture.p;self.job=self.fixture.source()
    def tearDown(self):self.fixture.tearDown()
    def allow(self,distribution):
        attach_rights(self.p,self.job,self.fixture.rights(distribution=distribution));do_rights(self.p,self.p.claim(stages=['rights']))
    def test_exact_key_survives_lost_ack(self):
        self.allow(True);calls=[]
        class Remote:
            def upload(_,source,key,name,pdf):
                calls.append((source,key,name,pdf))
                if len(calls)==1:raise TimeoutError('lost reply')
        remote=Remote()
        with self.assertRaises(TimeoutError):register_for_publication(self.p,self.job,'original.pdf',remote)
        key=register_for_publication(self.p,self.job,'original.pdf',remote)
        self.assertEqual(calls[0],calls[1]);self.assertEqual(calls[0],(self.fixture.sha,key,'original.pdf',self.fixture.raw))
        self.assertEqual(register_for_publication(self.p,self.job,'original.pdf',remote),key);self.assertEqual(len(calls),2)
        with self.assertRaises(ValueError):register_for_publication(self.p,self.job,'different.pdf',remote)
    def test_no_transfer_without_permission(self):
        with self.assertRaises(ValueError):register_for_publication(self.p,self.job,'original.pdf',None)
        self.allow(False)
        with self.assertRaises(ValueError):register_for_publication(self.p,self.job,'original.pdf',None)
if __name__=='__main__':unittest.main()
