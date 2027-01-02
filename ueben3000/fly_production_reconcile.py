"""Read-only reconciling audit after an ambiguous machine rollback. No start,
config changes, secret writes or source access. No raw env or credentials.
"""
import json
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,need
from fly_hosted_services_provision import metadata
PRIOR={'UEBEN_STAGE_SERVICES','UEBEN_DRIVE_CONFIG','UEBEN_DRIVE_SERVICE_ACCOUNT','UEBEN_HOSTED_MEMBER_SERVICES'}
if __name__=='__main__':
 need(api('GET').get('name')==APP,'Wrong app');ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
 need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources')
 v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
 m=machine();c=m.get('config') or {};secrets=metadata(api('GET','/secrets'));keys=set(secrets)
 observed={'state':m.get('state'),'schedule':c.get('schedule'),'original_image':(m.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'approved_api_key_present':'OPENAI_API_KEY' in keys,'exact_secret_names':keys==PRIOR|{'OPENAI_API_KEY'},'activation_env_present':bool((c.get('env') or {}).get('UEBEN_PRODUCTION_ACTIVATION')),'preview_origin_present':bool((c.get('env') or {}).get('UEBEN_PREVIEW_ORIGIN')),'volume_exact':True,'one_machine':True}
 print('PRODUCTION_ROLLBACK_READBACK:',json.dumps(observed,sort_keys=True),flush=True)
 need(m.get('state')=='stopped' and observed['original_image'] and not observed['schedule'] and not observed['activation_env_present'] and observed['exact_secret_names'] and not verify(m).get('files'),'Original safe stopped state not yet proved')
 print('PRODUCTION_ROLLBACK_RECONCILED: existing stopped original worker, no schedule, one encrypted volume and approved key present.',flush=True)
