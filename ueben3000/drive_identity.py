"""One dedicated read-only Google service account; never use owner-wide OAuth.

The owner shares the selected queue folder as Viewer with that identity.
Use Google's maintained credential library only after explicit provisioning.
No token or key is emitted or persisted to the queue.
"""
import json,re
from pipeline import require
TOKEN_URI='https://oauth2.googleapis.com/token'
SCOPE='https://www.googleapis.com/auth/drive.readonly'
def parse_service_account(raw):
    require(isinstance(raw,str) and 0<len(raw)<16384,'Missing dedicated Drive identity')
    d=json.loads(raw)
    require(isinstance(d,dict) and d.get('type')=='service_account' and d.get('token_uri')==TOKEN_URI
            and d.get('universe_domain','googleapis.com')=='googleapis.com'
            and not any(k in d for k in ('subject','subject_token_type','credential_source','service_account_impersonation_url','refresh_token'))
            and isinstance(d.get('client_email'),str) and re.fullmatch(r'[A-Za-z0-9._-]+@[A-Za-z0-9._-]+\.iam\.gserviceaccount\.com',d['client_email'])
            and isinstance(d.get('private_key'),str) and d['private_key'].startswith('-----BEGIN PRIVATE KEY-----\n')
            and isinstance(d.get('private_key_id'),str) and re.fullmatch('[a-f0-9]{20,128}',d['private_key_id']),
            'Only an explicitly provisioned dedicated service-account key is supported')
    return d

class DriveIdentity:
    def __init__(self,raw):
        d=parse_service_account(raw)
        from google.oauth2.service_account import Credentials
        from google.auth.transport.requests import Request
        import requests
        class ExactSession(requests.Session):
            def request(self,method,url,*args,**kwargs):
                require(method.upper()=='POST' and url==TOKEN_URI,'Unexpected OAuth endpoint')
                kwargs['allow_redirects']=False
                require(kwargs.get('verify',True) is not False,'TLS verification required')
                return super().request(method,url,*args,**kwargs)
        self.email=d['client_email'];self.creds=Credentials.from_service_account_info(d,scopes=[SCOPE],always_use_jwt_access=False)
        self.session=ExactSession()
        self.request=Request(session=self.session)
    def token(self):
        if not self.creds.valid:
            try:self.creds.refresh(self.request)
            except Exception:raise RuntimeError('Dedicated Drive identity token failed; reconcile credential/access') from None
        require(isinstance(self.creds.token,str) and bool(self.creds.token),'Missing Google access token')
        return self.creds.token
    def close(self):self.session.close()
