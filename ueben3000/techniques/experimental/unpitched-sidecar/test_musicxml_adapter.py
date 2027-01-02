import unittest,copy,xml.etree.ElementTree as ET
from musicxml_fixture import fixture,bridge,contract
from musicxml_technique_adapter import *

class AdapterTest(unittest.TestCase):
 def fresh(self):return fixture()
 def source_mutate(self,path_change):
    raw,r,l,c,t,p,z=self.fresh();root=ET.fromstring(raw);path_change(root);raw=ET.tostring(root,encoding='utf-8',xml_declaration=True,short_empty_elements=True)
    source=bytes_sha(raw)
    # Simulate externally persisted source lock change; do NOT invent a fresh
    # independent event agreement. Tests of structural parsing still run.
    for x in r:x['source_sha']=source
    l=AdapterLocks(source,tuple(digest(x) for x in r),l.expected_canonical_sha)
    return raw,r,l
 def review_mutate(self,fn):
    raw,r,l,*_=self.fresh();fn(r);return raw,r,AdapterLocks(l.source_sha,tuple(digest(x) for x in r),l.expected_canonical_sha)
 def held(self,args,code,frag=None):
    got=verify_and_adapt(*args);self.assertEqual(got['status'],'held_no_canonical',got);self.assertIsNone(got['canonical']);self.assertFalse(got['publication_allowed']);self.assertEqual(got['holds'][0]['code'],code,got)
    if frag:self.assertIn(frag,got['holds'][0]['fragment']);self.assertTrue(goodsha(got['holds'][0]['fragment_sha']))
 def test_valid_bridge(self):
    raw,r,l,c,t,p,z=self.fresh();got=verify_and_adapt(raw,r,l);self.assertEqual(got['status'],'verified_synthetic_only');self.assertEqual(got['canonical'],c)
    s=bridge(got,r,c,t,p,z,raw);self.assertEqual(len(s['full_event_ledger']),12);self.assertEqual(len(s['normal_note_event_ids']),3);self.assertEqual(len(s['true_rests']),4);self.assertEqual(s['holds'],['shout-placeholder-test']);self.assertFalse(s['publication_allowed'])
    xml_ids=[n.get('id') for n in ET.fromstring(raw).findall('.//note')];self.assertEqual(xml_ids,[e['event_id'] for e in s['full_event_ledger']]);self.assertEqual(s['phrases'][0]['event_ids'],['L-S-1-2','L-S-1-3','L-S-2-0','L-S-2-1'])
    evidence={e['event_id']:e for e in got['source_evidence']};self.assertEqual(evidence['L-S-1-2']['display_unpitched'],{'step':'C','octave':4});self.assertEqual(evidence['L-S-1-2']['notehead'],'x');self.assertEqual(evidence['L-B-2-0']['direct_mark']['technique'],'speech_shout')
 def test_rest_inside_scope_stays_rest(self):
    raw,r,l,c,*_=fixture(scope_rest=True);got=verify_and_adapt(raw,r,l);self.assertEqual(got['status'],'verified_synthetic_only',got);e=next(x for x in got['canonical']['events'] if x['event_id']=='L-S-2-0');self.assertEqual(e['kind'],'rest');self.assertIsNone(e['technique']);self.assertIsNone(e['marking'])
 def test_source_digest(self):
    raw,r,l,*_=self.fresh();self.held((raw+b' ',r,l),'source_lock')
 def test_review_digest(self):
    raw,r,l,*_=self.fresh();r[0]['reviewer']='other';self.held((raw,r,l),'review_lock')
 def test_review_disagreement(self):
    self.held(self.review_mutate(lambda r:r[0]['source_events'][2].update(lyric='different')),'review_disagreement')
 def test_duplicate_identity(self):
    raw,r,l,*_=self.fresh();r[1]['reviewer']=r[0]['reviewer'];self.held((raw,r,l),'review_lock')
 def test_untyped_note_cannot_be_inferred(self):
    def change(root):
        n=root.find(".//note[@id='L-S-1-2']");n.remove(n.find('unpitched'))
    self.held(self.source_mutate(change),'ambiguous_kind','<notehead>x</notehead>')
 def test_dynamics_not_whisper(self):
    def change(root):
        w=root.find(".//direction[@id='S-whisper-start']/direction-type");w.remove(w.find('words'));ET.SubElement(ET.SubElement(w,'dynamics'),'pp')
    self.held(self.source_mutate(change),'unsupported_markup','<dynamics>')
 def test_unknown_technique_held(self):
    self.held(self.source_mutate(lambda root:setattr(root.find(".//direction[@id='S-whisper-start']/direction-type/words"),'text','speaking softly')),'unsupported_direction','speaking softly')
 def test_no_scope_inference(self):
    self.held(self.review_mutate(lambda r:[x.update(scope_reviews=[]) for x in r]),'unresolved_direction','<direction')
 def test_no_direct_mark_inference(self):
    def change(root):
        n=root.find(".//note[@id='L-B-2-0']");n.remove(n.find('notations'))
    raw,r,l=self.source_mutate(change);root=ET.fromstring(raw);n=root.find(".//note[@id='L-B-2-0']");start=root.find(".//direction[@id='S-whisper-start']");end=root.find(".//direction[@id='S-whisper-end']")
    for rr in r:
        sh=scope_hash(l.source_sha,rr['scope_reviews'][0],{'sha':fragment_sha(start)},{'sha':fragment_sha(end)})
        for e in rr['source_events']:
            if e['technique']=='speech_whisper':e['marking']['scope_evidence_sha']=sh
            elif e['event_id']=='L-B-2-0':e['crop_sha']=fragment_sha(n)
    self.held((raw,r,AdapterLocks(l.source_sha,tuple(digest(x) for x in r),l.expected_canonical_sha)),'unresolved_unpitched','<unpitched>')
 def test_scope_omits_event(self):
    self.held(self.review_mutate(lambda r:[x['scope_reviews'][0]['event_ids'].pop(1) for x in r]),'scope_coverage')
 def test_scope_wrong_part(self):
    self.held(self.review_mutate(lambda r:[x['scope_reviews'][0].update(part='B') for x in r]),'scope_review')
 def test_scope_wrong_end_marker(self):
    self.held(self.review_mutate(lambda r:[x['scope_reviews'][0].update(end_marker='S-whisper-start') for x in r]),'scope_review')
 def test_direct_and_scoped_conflict(self):
    # Add a direct mark to the already-scoped event and refresh just the
    # synthetic fragment receipt so explicit conflict—not hash mismatch—is tested.
    def change(root):
        n=root.find(".//note[@id='L-S-1-2']");ET.SubElement(ET.SubElement(n,'notations'),'other-notation',{'type':'single'}).text='whisper'
    raw,r,l=self.source_mutate(change);n=ET.fromstring(raw).find(".//note[@id='L-S-1-2']")
    for rr in r:next(e for e in rr['source_events'] if e['event_id']=='L-S-1-2')['crop_sha']=fragment_sha(n)
    self.held((raw,r,AdapterLocks(l.source_sha,tuple(digest(x) for x in r),l.expected_canonical_sha)),'unresolved_unpitched','other-notation')
 def test_unsupported_note_attribute_not_silent(self):
    self.held(self.source_mutate(lambda root:root.find(".//note[@id='L-S-1-2']").set('print-object','no')),'unsupported_attribute','print-object=')
 def test_unknown_notation_held(self):
    def change(root):
        n=root.find(".//note[@id='L-S-1-2']");ET.SubElement(ET.SubElement(n,'notations'),'fermata')
    self.held(self.source_mutate(change),'unsupported_markup','<fermata')
 def test_chord_backup_not_silently_merged(self):
    def change(root):
        n=root.find(".//note[@id='L-S-1-2']");ET.SubElement(n,'chord')
    self.held(self.source_mutate(change),'unsupported_markup','<chord')
 def test_unknown_type_duration(self):
    self.held(self.source_mutate(lambda root:setattr(root.find(".//note[@id='L-S-1-2']/type"),'text','half')),'duration_type','<type>half</type>')
 def test_missing_bar(self):
    def change(root):
        p=root.find("part[@id='P1']");p.remove(p.find("measure[@number='2']"))
    self.held(self.source_mutate(change),'crossbar_scope')
 def test_duplicate_note_ids(self):
    self.held(self.source_mutate(lambda root:root.find(".//note[@id='L-S-1-2']").set('id','L-S-1-1')),'event_id','id="L-S-1-1"')
 def test_wrong_voice(self):
    self.held(self.source_mutate(lambda root:setattr(root.find(".//note[@id='L-S-1-2']/voice"),'text','2')),'lane_scope','<voice>2</voice>')
 def test_xml_unpitched_display_does_not_become_pitch(self):
    # Changing the display step changes source evidence, not kind or MIDI.
    raw,r,l=self.source_mutate(lambda root:setattr(root.find(".//note[@id='L-S-1-2']/unpitched/display-step"),'text','D'))
    self.held((raw,r,l),'review_event_mismatch')
 def test_review_pitched_null_mismatch(self):
    self.held(self.review_mutate(lambda r:[x['source_events'][0].update(kind='unpitched',pitch=None) for x in r]),'review_event_mismatch')
 def test_review_technique_does_not_override_source(self):
    self.held(self.review_mutate(lambda r:[x['source_events'][2].update(technique='speech_shout') for x in r]),'review_marking_mismatch')
 def test_broken_tie(self):
    def change(root):ET.SubElement(root.find(".//note[@id='L-S-1-0']"),'tie',{'type':'start'})
    self.held(self.source_mutate(change),'broken_tie','<note')
 def test_real_score_not_accepted(self):
    self.held(self.review_mutate(lambda r:[x.update(synthetic_fixture=False) for x in r]),'review_scope')
 def test_unsafe_entity(self):
    raw,r,l,*_=self.fresh();raw=b'<!DOCTYPE score-partwise [<!ENTITY x "a">]>'+raw;sha=bytes_sha(raw)
    for x in r:x['source_sha']=sha
    self.held((raw,r,AdapterLocks(sha,tuple(digest(x) for x in r),l.expected_canonical_sha)),'unsafe_xml')
 def test_canonical_lock(self):
    raw,r,l,*_=self.fresh();new='a'*64
    for x in r:x['expected_canonical_sha']=new
    self.held((raw,r,AdapterLocks(l.source_sha,tuple(digest(x) for x in r),new)),'canonical_lock')

if __name__=='__main__':unittest.main()
