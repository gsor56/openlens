from __future__ import annotations
import json,re,sys
from pathlib import Path
from urllib.error import HTTPError,URLError
from urllib.request import Request,urlopen
sys.path.insert(0,str(Path(__file__).resolve().parent))
from altare_ops import config
values=config(Path(__file__).resolve().parents[2]/'.env')
key=next((value for name,value in values.items() if name.casefold()=='instabox_api_key'),'')
base=values.get('INSTABOX_API_URL','https://api.instabox.sh').rstrip('/').removesuffix('/v1')+'/v1'
if not key: raise SystemExit('InstaBox API key is absent from the private environment.')
def get(path):
 request=Request(base+path,headers={'X-API-Key':key,'Accept':'application/json'})
 try:
  with urlopen(request,timeout=20) as response: return response.status,json.load(response)
 except HTTPError as error: return error.code,{}
 except URLError: return 0,{}
status,data=get('/machines?limit=100')
org_status,orgs=get('/orgs')
template_status,templates=get('/templates')
me_status,me=get('/me')
if status==0: raise SystemExit('InstaBox API is unreachable; no machine was created.')
if status!=200: raise SystemExit(f'InstaBox authentication/list failed: HTTP {status}; response withheld.')
items=data.get('machines',[])
found=[item for item in items if item.get('name')==values.get('INSTABOX_MACHINE_NAME','openlens-home')]
plans=orgs.get('orgs',orgs.get('items',[])) if isinstance(orgs,dict) else []
plan_fields=({key:plans[0].get(key) for key in ('name','plan','planName','tier','allowedSpecs') if plans and key in plans[0]})
template_rows=templates.get('templates',templates.get('items',[])) if isinstance(templates,dict) else []
template=next((item for item in template_rows if item.get('id')=='agent-browser'),{})
print(json.dumps({'machine_list_http':status,'existing_named_machine':bool(found),'matching_machine_state':found[0].get('state') if found else None,'org_plan_http':org_status,'org_plan':plan_fields,'template_http':template_status,'agent_browser':{key:template.get(key) for key in ('id','name','creatable','defaultSpec','free','reason') if key in template},'template_keys':sorted(template),'me_http':me_status,'manual_lifecycle':me.get('manualLifecycle') if isinstance(me,dict) else None,'auto_suspend_requested_seconds':1800,'capacity_check':'not attempted'},indent=2))

