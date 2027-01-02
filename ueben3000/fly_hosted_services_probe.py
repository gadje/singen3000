"""One-off private Fly guest: no score I/O, rendering or model calls."""
import json,os,re
from hosted_service_preflight import member,recovery
def main():
    nonce=os.environ.get('UEBEN_HOSTED_PROBE_NONCE','')
    try:
        if not re.fullmatch(r'[a-f0-9]{40}',nonce):raise ValueError('Missing probe identity')
        data=recovery(os.environ.get('UEBEN_STAGE_SERVICES'))
        data.update(member(os.environ.get('UEBEN_HOSTED_MEMBER_SERVICES')))
        if data.get('member_bundle_present') is not True:raise ValueError('Missing hosted role')
        print('HOSTED_PREFLIGHT_GUEST_VERIFIED '+nonce+' '+json.dumps(data,sort_keys=True,separators=(',',':')),flush=True)
    except (ValueError,RuntimeError,KeyError,TypeError):
        print('HOSTED_PREFLIGHT_GUEST_FAILED '+nonce,flush=True)
        raise SystemExit(1) from None
if __name__=='__main__':main()
