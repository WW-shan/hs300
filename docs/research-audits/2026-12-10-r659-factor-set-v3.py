#!/usr/bin/env python3
"""Register research_ep_gated_v1 v3 after R659A execution-budget confirmation."""
from pathlib import Path
import hashlib,json,sys
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'backend'))
from app.factor_research.fingerprints import content_hash
from app.factor_research.models import FactorSetVersion
from app.factor_research.sets import FactorSetStore,_version_hash_payload
DATA=ROOT/'data';SET='research_ep_gated_v1';store=FactorSetStore(DATA)
base=DATA/'factor_research/sets'/SET/'versions/v0002.json';out=DATA/'factor_research/sets'/SET/'versions/v0003.json'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
if out.exists():raise SystemExit(f'immutable v3 exists: {out}')
p=json.loads(base.read_text());before=sha(base);members=[dict(m) for m in p['members']]
for m in members:
 if m['factor_id']=='uf_cash_quality':
  m['rationale']='R657A/R659A research-only cash-quality 高收益候选；R659A train 选择 p15/c3 执行预算，validation 年化超额 -0.95%，full 2x 年化 20.32%、MDD -12.36%，仅 watch。'
  m['evidence_refs']=[*m.get('evidence_refs',[]),{'kind':'execution_budget_result','path':'factor_research/research/r659a_cash_quality_execution_budget_result.json','sha256':'sha256:'+sha(DATA/'factor_research/research/r659a_cash_quality_execution_budget_result.json')}]
scope=dict(p['scope']);scope['strategy_layer_rule']='research_variants: K6 EP primary; K7 cash-quality 0.25 with p15/c3 execution budget; watch only'
payload={**{k:v for k,v in p.items() if k!='content_sha256'},'version':3,'parent_version':2,'created_at':datetime.now(timezone.utc).isoformat(),'change_reason':'R657A/R659A 结果确认 cash-quality 0.25 与 p15/c3 执行预算，登记 research-only watch v3；active_version=null。','members':members,'scope':scope}
payload['content_sha256']=content_hash(_version_hash_payload(payload),'content_sha256');v=FactorSetVersion.model_validate(payload);store._validate_members(v.members,active_head=False)
out.write_text(json.dumps(v.model_dump(mode='json'),ensure_ascii=False,indent=2,sort_keys=True)+'\n');out.with_name(out.name+'.sha256').write_text(f'{sha(out)}  {out.name}\n',encoding='ascii')
store.ledger.append('set_version_created',payload={'set_id':SET,'set_version':3,'catalog_snapshot_id':p['catalog_snapshot_id'],'reason':payload['change_reason'],'input_fingerprints':{'content_sha256':payload['content_sha256']}})
head=store.head(SET);store.set_head(SET,'watch',3,store._head_token(head),'登记 R659A p15/c3 watch 研究执行预算')
assert sha(base)==before
print(json.dumps({'v3':str(out.relative_to(ROOT)),'content_sha256':payload['content_sha256'],'head':store.head(SET).model_dump(mode='json')},ensure_ascii=False,indent=2,default=str))
