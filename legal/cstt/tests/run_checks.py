from pathlib import Path
import sys,json,copy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine import *

def run():
    kb=load_kb();results=[]
    def check(name,condition):results.append({'name':name,'passed':bool(condition)})
    check('Cấu trúc gốc hợp lệ',not validate_kb(kb))
    bad=copy.deepcopy(kb);bad['concepts'].append(copy.deepcopy(bad['concepts'][0]));check('Phát hiện mã trùng',any('Mã bị trùng' in e for e in validate_kb(bad)))
    bad=copy.deepcopy(kb);bad['rules'][0]['source_refs'][0]['source_id']='MISSING';check('Phát hiện nguồn thiếu',any('Nguồn không tồn tại' in e for e in validate_kb(bad)))
    bad=copy.deepcopy(kb);bad['rules'][0]['condition']['path']='h.not_declared';check('Phát hiện thuộc tính luật chưa khai báo',any('Thuộc tính chưa khai báo' in e for e in validate_kb(bad)))
    bad=copy.deepcopy(kb);bad['rules'][0]['source_refs'][0]['source_id']='L13';check('Chặn trộn luật 2013 vào profile 2024',any('Luật lịch sử' in e for e in validate_kb(bad)))
    bad=copy.deepcopy(kb);bad['hierarchy'].append({'id':'HBAD','child':'K04','parent':'K15','source_refs':[]});check('Phát hiện chu trình phân cấp',any('Chu trình phân cấp' in e for e in validate_kb(bad)))
    c=copy.deepcopy(kb['cases'][0]);c['objects'][2]['attributes']['subject_ref']='S_OTHER_CASE';check('Chặn tham chiếu ngoài ca',any('tham chiếu ngoài ca' in e for e in validate_case(kb,c)))
    c=copy.deepcopy(kb['cases'][0]);c['objects'][2]['attributes']['subject_ref']=c['objects'][1]['id'];check('Chặn tham chiếu sai kiểu',any('tham chiếu sai kiểu' in e for e in validate_case(kb,c)))
    c=copy.deepcopy(kb['cases'][0]);c['objects'][1]['attributes']['registered']='false';check('Không nhận chuỗi thay boolean',any('sai kiểu' in e for e in validate_case(kb,c)))
    c=copy.deepcopy(kb['cases'][0]);c['objects'][1]['attributes']['area_m2']=-1;check('Phát hiện diện tích không hợp lệ',any('sai ràng buộc' in e for e in validate_case(kb,c)))
    c=copy.deepcopy(kb['cases'][3]);c['objects'][2]['attributes']['change_date']='2024-02-30';check('Phát hiện ngày không hợp lệ',any('ngày ISO' in e for e in validate_case(kb,c)))
    c=copy.deepcopy(kb['cases'][0]);objects={o['id']:o for o in c['objects']};binding={'h':c['objects'][2]['id']}
    u={'path':'h.agreement_one_representative','operator':'eq','value':False}
    t={'path':'h.role_for_parcel','operator':'eq','value':'user'}
    f={'path':'h.role_for_parcel','operator':'eq','value':'manager'}
    check('AND sai và chưa biết vẫn sai',evaluate({'all':[f,u]},binding,objects,[],binding['h'])[0]==FALSE)
    check('OR đúng và chưa biết vẫn đúng',evaluate({'any':[t,u]},binding,objects,[],binding['h'])[0]==TRUE)
    check('AND đúng và chưa biết giữ chưa biết',evaluate({'all':[t,u]},binding,objects,[],binding['h'])[0]==UNKNOWN)
    audit=audit_design(kb)
    check('Không trùng cấu trúc và không chu trình phụ thuộc luật trong bộ gốc',not audit['exact_structure_duplicates'] and not audit['has_rule_dependency_cycle'])
    check('Giữ các nhánh khác điều kiện cùng kết luận',any(set(group)=={'R02','R19'} for group in audit['same_effect_groups']))
    bad=copy.deepcopy(kb);contradict=copy.deepcopy(bad['rules'][0]);contradict['id']='R_CONFLICT';contradict['effects'][0]['value']=False;bad['rules'].append(contradict)
    check('Phát hiện hai giá trị trái nhau của cùng kết luận',any(x['predicate']=='registration_obligation' for x in analyse_case(bad,kb['cases'][0])['conflicts']))
    bad=copy.deepcopy(kb);loop=copy.deepcopy(bad['rules'][0]);loop['id']='R_CYCLE';loop['condition']={'fact':'registration_obligation','value':True};bad['rules'].append(loop)
    cycle_result=analyse_case(bad,kb['cases'][0])
    check('Chu trình phụ thuộc thử nghiệm vẫn dừng nhờ đánh dấu kích hoạt',audit_design(bad)['has_rule_dependency_cycle'] and cycle_result['rounds']==2 and sum(t['rule_id']=='R_CYCLE' for t in cycle_result['trace'])==1)
    outcomes=[check_scenario(kb,c) for c in kb['cases']]
    fired=set().union(*(set(x['fired_rules']) for x in outcomes))
    check('Mỗi luật có ít nhất một ca kích hoạt',fired=={r['id'] for r in kb['rules']})
    summary={'technical_checks':len(results),'technical_passed':sum(r['passed'] for r in results),'scenario_checks':len(outcomes),'scenario_passed':sum(r['passed'] for r in outcomes),'covered_rules':len(fired),'total_rules':len(kb['rules']),'technical_results':results,'scenario_results':outcomes,'interpretation':'Kết quả kiểm tra phần mềm trên ca giả định; không phải chứng nhận tính đúng pháp lý toàn miền.'}
    path=Path(__file__).resolve().parents[1]/'validation_results.json';path.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (path.parent/'design_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if not k.endswith('_results')},ensure_ascii=False,indent=2))
    return 0 if summary['technical_passed']==len(results) and summary['scenario_passed']==len(outcomes) else 1

if __name__=='__main__':sys.exit(run())
