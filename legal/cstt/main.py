import argparse,json,sys
from engine import load_kb,validate_kb,analyse_case,source_text,search,audit_design

def main():
    parser=argparse.ArgumentParser(description='CSTT đất đai của Nhóm 2 — bản gốc 2024')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('validate');sub.add_parser('audit');d=sub.add_parser('demo');d.add_argument('case_id',nargs='?',default='C03')
    q=sub.add_parser('query');q.add_argument('query_id')
    s=sub.add_parser('search');s.add_argument('text')
    args=parser.parse_args();kb=load_kb();errors=validate_kb(kb)
    if errors:
        print(json.dumps({'valid':False,'errors':errors},ensure_ascii=False,indent=2));return 1
    if args.command=='validate':
        print(json.dumps({'valid':True,'counts':kb['manifest']['counts']},ensure_ascii=False,indent=2));return 0
    if args.command=='audit':
        print(json.dumps(audit_design(kb),ensure_ascii=False,indent=2));return 0
    if args.command=='demo':
        case=next((c for c in kb['cases'] if c['id']==args.case_id),None)
        if not case:parser.error('Không có mã ca '+args.case_id)
        print(json.dumps(analyse_case(kb,case),ensure_ascii=False,indent=2));return 0
    if args.command=='query':
        query=next((q for q in kb['queries'] if q['id']==args.query_id),None)
        if not query:parser.error('Không có mã câu hỏi '+args.query_id)
        out={'question':query['question'],'answer':query['answer'],'sources':[source_text(kb,r) for r in query['source_refs']]}
        if query.get('case_id'):
            case=next(c for c in kb['cases'] if c['id']==query['case_id']);out['illustration']=analyse_case(kb,case)
        print(json.dumps(out,ensure_ascii=False,indent=2));return 0
    print(json.dumps(search(kb,args.text),ensure_ascii=False,indent=2));return 0

if __name__=='__main__':sys.exit(main())
