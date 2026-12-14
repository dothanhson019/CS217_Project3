"""Bộ đọc và suy diễn minh họa cho profile văn bản gốc L24_ORIGINAL.
Chỉ dùng thư viện chuẩn Python. Không xác định đủ điều kiện cấp GCN toàn diện.
"""
from pathlib import Path
from itertools import product
from datetime import date
import json, unicodedata

DATA=Path(__file__).resolve().parent/'data'
TRUE, FALSE, UNKNOWN='true','false','unknown'

def load_kb(directory=DATA):
    return {p.stem:json.loads(p.read_text(encoding='utf-8')) for p in sorted(Path(directory).glob('*.json'))}

def parents(kb,concept):
    out={concept};pending=[concept]
    while pending:
        c=pending.pop()
        for e in kb['hierarchy']:
            if e['child']==c and e['parent'] not in out:
                out.add(e['parent']);pending.append(e['parent'])
    return out

def object_types(kb,obj):
    return set().union(*(parents(kb,c) for c in obj['concepts']))

def slots_for(kb,types):
    result={}
    for c in kb['concepts']:
        if c['id'] in types:
            for s in c['slots']:
                if s['name'] in result and result[s['name']]!=s:
                    raise ValueError('Facet kế thừa không thống nhất: '+s['name'])
                result[s['name']]=s
    return result

def path_spec(kb,bindings,path):
    pieces=path.split('.')
    if pieces[0] not in bindings:raise ValueError('Biến chưa khai báo '+pieces[0])
    types=parents(kb,bindings[pieces[0]])
    spec=None
    for n,part in enumerate(pieces[1:]):
        specs=slots_for(kb,types)
        if part not in specs:raise ValueError('Thuộc tính chưa khai báo '+path)
        spec=specs[part]
        if n<len(pieces[1:])-1:
            if spec['type']!='reference':raise ValueError('Không thể đi qua thuộc tính không phải reference '+path)
            types=set().union(*(parents(kb,t) for t in spec['target_concepts']))
    if spec is None:raise ValueError('Đường dẫn phải chứa thuộc tính '+path)
    return spec

def source_text(kb,r):
    source=next(s for s in kb['sources'] if s['id']==r['source_id'])
    txt=f"[{source['reference_number']}, Điều {r['article']}"
    if 'paragraph' in r:txt+=f", khoản {r['paragraph']}"
    if 'point' in r:txt+=f", điểm {r['point']}"
    return txt+']'

def walk_conditions(c):
    if 'all' in c or 'any' in c:
        for child in c.get('all',c.get('any',[])):yield from walk_conditions(child)
    else:yield c

def validate_kb(kb):
    errors=[]
    required=['concepts','hierarchy','relations','regulations','rules','procedures','sources','cases','queries','manifest','coverage','comparisons','revision_map']
    for name in required:
        if name not in kb:errors.append('Thiếu nhóm dữ liệu '+name)
    if errors:return errors
    allids={}
    for group in ['concepts','hierarchy','relations','regulations','rules','procedures','sources','cases','queries','comparisons']:
        for rec in kb[group]:
            if rec['id'] in allids:errors.append('Mã bị trùng '+rec['id'])
            allids[rec['id']]=group
    cids={c['id'] for c in kb['concepts']};rids={r['id'] for r in kb['rules']};qids={r['id'] for r in kb['regulations']};sids={s['id'] for s in kb['sources']}
    source_pages={s['id']:s['page_count'] for s in kb['sources']}
    if sids!={'L24','L13','ND102'}:errors.append('Bộ nguồn phải đúng ba nguồn đã đặc tả')
    for edge in kb['hierarchy']:
        if edge['child'] not in cids or edge['parent'] not in cids:errors.append('Phân cấp tham chiếu khái niệm thiếu '+edge['id'])
    graph={c:[] for c in cids}
    for edge in kb['hierarchy']:
        if edge['child'] in graph:graph[edge['child']].append(edge['parent'])
    def visit(c,path):
        if c in path:return True
        return any(visit(p,path|{c}) for p in graph.get(c,[]))
    if any(visit(c,set()) for c in cids):errors.append('Chu trình phân cấp')
    for group in ['concepts','hierarchy','relations','regulations','rules','queries']:
        for rec in kb[group]:
            if rec.get('kind')=='legal' and not rec.get('source_refs'):errors.append('Thiếu nguồn pháp lý '+rec['id'])
            for r in rec.get('source_refs',[]):
                if r['source_id'] not in sids:errors.append('Nguồn không tồn tại '+rec['id']);continue
                if not isinstance(r.get('article'),int) or r['article']<1:errors.append('Số điều không hợp lệ '+rec['id'])
                if 'pdf_page' in r and not 1<=r['pdf_page']<=source_pages[r['source_id']]:errors.append('Trang nguồn ngoài PDF '+rec['id'])
    for relation in kb['relations']:
        if relation['arity']!=2:errors.append('Chữ ký quan hệ không đúng arity '+relation['id'])
        if set(relation['domain']+relation['range'])-cids:errors.append('Kiểu quan hệ không tồn tại '+relation['id'])
    predicates=set()
    for rule in kb['rules']:
        predicates.update(e['predicate'] for e in rule['effects'])
    allowed={'eq','in','lt','ge','known','length_ge'}
    for rule in kb['rules']:
        if rule['profile']!='L24_ORIGINAL':errors.append('Profile luật chưa hỗ trợ '+rule['id'])
        if set(rule['bindings'].values())-cids:errors.append('Kiểu biến chưa tồn tại '+rule['id'])
        if set(rule['regulation_refs'])-qids:errors.append('Quy định tham chiếu thiếu '+rule['id'])
        if not rule['source_refs']:errors.append('Luật thiếu nguồn '+rule['id'])
        if any(r['source_id']=='L13' for r in rule['source_refs']):errors.append('Luật lịch sử bị trộn vào profile 2024 '+rule['id'])
        for cond in walk_conditions(rule['condition']):
            if 'path' in cond:
                try:
                    spec=path_spec(kb,rule['bindings'],cond['path'])
                    if cond['operator'] not in allowed:errors.append('Toán tử chưa hỗ trợ '+rule['id'])
                    if cond['operator'] in {'lt','ge'} and spec['type'] not in {'date','number','integer'}:errors.append('So sánh không đúng kiểu '+rule['id'])
                    if cond['operator']=='length_ge' and spec['type'] not in {'string_list','reference_list'}:errors.append('length_ge không đúng kiểu '+rule['id'])
                except ValueError as exc:errors.append(rule['id']+': '+str(exc))
            elif 'fact' in cond:
                if cond['fact'] not in predicates:errors.append('Sự kiện suy ra không có luật sinh '+rule['id'])
            else:errors.append('Điều kiện không đúng cấu trúc '+rule['id'])
        for e in rule['effects']:
            if e['target_variable'] not in rule['bindings']:errors.append('Biến kết luận thiếu '+rule['id'])
    caseids={c['id'] for c in kb['cases']}
    for q in kb['queries']:
        if set(q['record_refs'])-set(allids):errors.append('Câu hỏi tham chiếu thiếu '+q['id'])
        if q.get('case_id') and q['case_id'] not in caseids:errors.append('Ca câu hỏi thiếu '+q['id'])
    actual={g:len(kb[g]) for g in kb['manifest']['counts']}
    if actual!=kb['manifest']['counts']:errors.append('Thống kê không khớp dữ liệu')
    for case in kb['cases']:errors.extend(validate_case(kb,case))
    return errors

def validate_case(kb,case):
    errors=[];known={c['id'] for c in kb['concepts']};ids=[o['id'] for o in case['objects']]
    if len(ids)!=len(set(ids)):errors.append(case['id']+': mã đối tượng trùng')
    objects={o['id']:o for o in case['objects']}
    if case['profile']!='L24_ORIGINAL':errors.append(case['id']+': profile không hỗ trợ')
    for obj in case['objects']:
        if set(obj['concepts'])-known:errors.append(case['id']+': kiểu đối tượng không tồn tại');continue
        specs=slots_for(kb,object_types(kb,obj))
        for name,value in obj['attributes'].items():
            if name not in specs:errors.append(case['id']+': trường chưa đặc tả '+name);continue
            spec=specs[name];typ=spec['type']
            if value is None:
                if not spec['nullable']:errors.append(case['id']+': null không hợp lệ '+name)
                continue
            ok= {'boolean':lambda:type(value) is bool,'string':lambda:isinstance(value,str),'number':lambda:type(value) in (int,float),'integer':lambda:type(value) is int,'date':lambda:isinstance(value,str),'reference':lambda:isinstance(value,str),'string_list':lambda:isinstance(value,list) and all(isinstance(v,str) for v in value),'reference_list':lambda:isinstance(value,list) and all(isinstance(v,str) for v in value)}[typ]()
            if not ok:errors.append(case['id']+': sai kiểu '+name);continue
            if typ=='date':
                try:
                    if date.fromisoformat(value).isoformat()!=value:raise ValueError()
                except ValueError:errors.append(case['id']+': ngày ISO không hợp lệ '+name)
            if 'enum' in spec and value not in spec['enum']:errors.append(case['id']+': ngoài miền giá trị '+name)
            if 'minimum_exclusive' in spec and value<=spec['minimum_exclusive']:errors.append(case['id']+': sai ràng buộc '+name)
            if typ in {'reference','reference_list'}:
                for target in value if typ=='reference_list' else [value]:
                    if target not in objects:errors.append(case['id']+': tham chiếu ngoài ca '+target)
                    elif not(object_types(kb,objects[target])&set(spec['target_concepts'])):errors.append(case['id']+': tham chiếu sai kiểu '+name)
        if 'K10' in obj['concepts']:
            for key in ['subject_ref','parcel_ref']:
                if not obj['attributes'].get(key):errors.append(case['id']+': hồ sơ thiếu liên kết '+key)
        types=object_types(kb,obj)
        if 'K15' in types and obj['attributes'].get('kind') not in (None,'house'):errors.append(case['id']+': loại nhà ở mâu thuẫn')
        if 'K16' in types and obj['attributes'].get('kind') not in (None,'construction_other'):errors.append(case['id']+': loại công trình mâu thuẫn')
    return errors

def resolve(path,binding,objects):
    pieces=path.split('.');current=objects[binding[pieces[0]]]
    for i,key in enumerate(pieces[1:]):
        attrs=current.get('attributes',{})
        if key not in attrs or attrs[key] is None:return None
        val=attrs[key]
        if i==len(pieces)-2:return val
        if isinstance(val,str) and val in objects:current=objects[val]
        else:return None
    return None

def evaluate(cond,binding,objects,facts,context):
    if 'all' in cond or 'any' in cond:
        key='all' if 'all' in cond else 'any'
        rs=[evaluate(c,binding,objects,facts,context) for c in cond[key]]
        statuses=[r[0] for r in rs]
        if key=='all' and FALSE in statuses:return FALSE,set()
        if key=='any' and TRUE in statuses:return TRUE,set()
        if UNKNOWN in statuses:return UNKNOWN,set().union(*(r[1] for r in rs if r[0]==UNKNOWN))
        return (TRUE if key=='all' else FALSE),set()
    if 'fact' in cond:
        found=[f for f in facts if f['context']==context and f['predicate']==cond['fact']]
        if any(f['value']==cond['value'] for f in found):return TRUE,set()
        # Không có sự kiện suy ra không đồng nghĩa sự kiện sai.
        return UNKNOWN,set()
    val=resolve(cond['path'],binding,objects)
    if val is None:return UNKNOWN,{cond['path']}
    op=cond['operator'];expected=cond['value']
    if op=='eq':ok=(type(val)==type(expected) and val==expected)
    elif op=='in':ok=val in expected
    elif op=='lt':ok=val<expected
    elif op=='ge':ok=val>=expected
    elif op=='known':ok=True
    elif op=='length_ge':ok=len(val)>=expected
    else:raise ValueError('Toán tử không hỗ trợ '+op)
    return (TRUE if ok else FALSE),set()

def fact_key(f):return f['context'],f['predicate'],json.dumps(f['value'],ensure_ascii=False,sort_keys=True)

def audit_design(kb):
    """Kiểm tra trùng cấu trúc và đồ thị phụ thuộc; không chứng minh mọi tương đương logic."""
    def canonical(cond):
        if 'all' in cond or 'any' in cond:
            key='all' if 'all' in cond else 'any'
            return {key:sorted((canonical(c) for c in cond[key]),key=lambda x:json.dumps(x,sort_keys=True))}
        return cond
    signatures={};same_effects={};producers={}
    for rule in kb['rules']:
        effects=sorted(rule['effects'],key=lambda x:json.dumps(x,sort_keys=True))
        signature=json.dumps([rule['profile'],rule['bindings'],canonical(rule['condition']),effects],sort_keys=True)
        signatures.setdefault(signature,[]).append(rule['id'])
        same_effects.setdefault(json.dumps(effects,sort_keys=True),[]).append(rule['id'])
        for e in effects:producers.setdefault(e['predicate'],set()).add(rule['id'])
    edges=set()
    for rule in kb['rules']:
        for cond in walk_conditions(rule['condition']):
            if 'fact' in cond:
                edges.update((source,rule['id']) for source in producers.get(cond['fact'],set()))
    graph={r['id']:set() for r in kb['rules']}
    for source,target in edges:graph[source].add(target)
    def cycle(node,path):
        if node in path:return True
        return any(cycle(n,path|{node}) for n in graph[node])
    return {'exact_structure_duplicates':[v for v in signatures.values() if len(v)>1],
            'same_effect_groups':[v for v in same_effects.values() if len(v)>1],
            'rule_dependency_edges':[{'from':s,'to':t} for s,t in sorted(edges)],
            'has_rule_dependency_cycle':any(cycle(n,set()) for n in graph),
            'interpretation':'Nhóm cùng kết luận chưa phải luật thừa. So sánh cấu trúc chưa bao quát mọi tương đương logic; giữ nguồn và điều kiện của từng luật.'}

def analyse_case(kb,case):
    errs=validate_case(kb,case)
    if errs:raise ValueError('; '.join(errs))
    objects={o['id']:o for o in case['objects']};facts=[];seen={};fired=set();trace=[];rounds=0
    while True:
        rounds+=1;changed=False
        for rule in kb['rules']:
            if rule['profile']!=case['profile']:continue
            names=list(rule['bindings'])
            candidates=[[o['id'] for o in case['objects'] if c in object_types(kb,o)] for c in rule['bindings'].values()]
            for values in product(*candidates):
                binding=dict(zip(names,values));context=binding['h'];key=(rule['id'],tuple(values))
                if key in fired:continue
                status,_=evaluate(rule['condition'],binding,objects,facts,context)
                if status!=TRUE:continue
                fired.add(key)
                inputs=[{'path':x['path'],'value':resolve(x['path'],binding,objects)} if 'path' in x else {'fact':x['fact'],'value':x['value']} for x in walk_conditions(rule['condition'])]
                trace.append({'rule_id':rule['id'],'context':context,'binding':binding,'inputs':inputs,'source_refs':rule['source_refs']})
                for e in rule['effects']:
                    f={'context':binding[e['target_variable']],'predicate':e['predicate'],'value':e['value'],'justifications':[{'rule_id':rule['id'],'binding':binding,'source_refs':rule['source_refs']}]}
                    fk=fact_key(f)
                    if fk in seen:seen[fk]['justifications'].extend(f['justifications'])
                    else:seen[fk]=f;facts.append(f);changed=True
        if not changed:break
    unknown=[];evaluations=[]
    for rule in kb['rules']:
        for o in case['objects']:
            if 'K10' not in object_types(kb,o):continue
            binding={'h':o['id']};status,missing=evaluate(rule['condition'],binding,objects,facts,o['id'])
            evaluations.append({'rule_id':rule['id'],'context':o['id'],'status':status})
            if status==UNKNOWN and rule['id'] in case.get('focus_rules',[]) and missing:unknown.append({'rule_id':rule['id'],'context':o['id'],'missing_fields':sorted(missing)})
    multiple={'exclusion_ground'};by={};conflicts=[]
    for f in facts:
        if f['predicate'] in multiple:continue
        k=(f['context'],f['predicate']);by.setdefault(k,set()).add(json.dumps(f['value'],ensure_ascii=False))
    for (ctx,pred),values in by.items():
        if len(values)>1:conflicts.append({'context':ctx,'predicate':pred,'values':sorted(values)})
    return {'case_id':case['id'],'profile':case['profile'],'rounds':rounds,'facts':facts,'trace':trace,'unknown':unknown,'evaluations':evaluations,'conflicts':conflicts,'scope_note':kb['manifest']['scope']}

def check_scenario(kb,case):
    result=analyse_case(kb,case);keys={fact_key(f) for f in result['facts']};errors=[]
    for exp in case.get('expected',[]):
        if fact_key(exp) not in keys:errors.append('Thiếu kết luận '+str(exp))
    for bad in case.get('forbidden',[]):
        if fact_key(bad) in keys:errors.append('Sinh kết luận không được phép '+str(bad))
    for rid in case.get('expected_unknown_rules',[]):
        if not any(e['rule_id']==rid and e['status']==UNKNOWN for e in result['evaluations']):errors.append('Không giữ chưa biết cho '+rid)
    if result['conflicts']:errors.append('Có kết luận xung đột')
    if any(f['predicate']=='certificate_eligible' for f in result['facts']):errors.append('Vượt phạm vi kết luận cấp giấy')
    return {'case_id':case['id'],'passed':not errors,'errors':errors,'fired_rules':sorted({t['rule_id'] for t in result['trace']})}

def normalize(s):
    s=unicodedata.normalize('NFD',s.casefold()).replace('đ','d')
    return ''.join(c for c in s if unicodedata.category(c)!='Mn')

def search(kb,text):
    terms=set(normalize(text).split());out=[]
    for q in kb['queries']:
        words=set(normalize(q['question']).replace('?','').split());score=len(terms&words)
        if score:out.append({'id':q['id'],'question':q['question'],'score':score})
    return sorted(out,key=lambda r:(-r['score'],r['id']))[:5]
