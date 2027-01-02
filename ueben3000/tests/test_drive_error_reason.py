import json,unittest
from drive_source import drive_error_reason
from fly_drive_authorized_probe import diagnostic
class Tests(unittest.TestCase):
 def test_service_disabled_without_project_or_message(self):
  raw=json.dumps({'error':{'message':'private project id, file id and account email','errors':[{'reason':'accessNotConfigured'}],'details':[{'reason':'SERVICE_DISABLED','metadata':{'consumer':'projects/123'}}]}}).encode()
  self.assertEqual(drive_error_reason(raw),'SERVICE_DISABLED')
  self.assertEqual(diagnostic(RuntimeError('Authorized Drive source HTTP 403 METADATA SERVICE_DISABLED')),'DRIVE_HTTP_403_METADATA_SERVICE_DISABLED')
 def test_unknown_reason_never_prints_response_data(self):
  raw=json.dumps({'error':{'details':[{'reason':'private-id-123'}]}}).encode()
  self.assertEqual(drive_error_reason(raw),'UNKNOWN')
  self.assertEqual(drive_error_reason(b'<html>private error</html>'),'UNKNOWN')
 def test_prefer_specific_over_generic(self):
  raw=json.dumps({'error':{'errors':[{'reason':'forbidden'},{'reason':'insufficientPermissions'}]}}).encode()
  self.assertEqual(drive_error_reason(raw),'INSUFFICIENT_SCOPE')
if __name__=='__main__':unittest.main()
