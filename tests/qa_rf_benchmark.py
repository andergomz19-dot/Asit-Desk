"""Acceptance benchmark with the exact synthetic messages previously sent through Gmail.

Run: python tests/qa_rf_benchmark.py
This intentionally fails when any expected area/client or known category is wrong.
No live mailbox, external API, production database, or personal information.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    cases=json.loads(Path(__file__).with_name("qa_rf_cases.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        for key in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","OPENAI_API_KEY"):
            os.environ.pop(key,None)
        os.environ.update(SQLITE_PATH=tmp+"/qa.sqlite",ADMIN_RFC="DEMO000101AAA",
                          ADMIN_INITIAL_PASSWORD="SoloPrueba12345",ASIT_TRIAGE_AI_ENABLED="0")
        import desk
        desk.initialize()
        db=desk.DB()
        uid=db.one("SELECT id FROM users WHERE role='Administrador' ORDER BY id LIMIT 1")["id"]
        # Use configured seed catalog and exactly one project per client.
        for client in sorted({case["expected"]["client"] for case in cases}):
            projects=[p["id"] for p in db.rows("""SELECT p.id,p.name,pc.client FROM projects p
                LEFT JOIN project_clients pc ON pc.project=p.id
                WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=p.id)
                AND NOT EXISTS(SELECT 1 FROM intake_projects q WHERE q.project=p.id)""")
                if (p["client"] or desk.project_client(p["name"]))==client]
            if not projects:
                pid=db.one("INSERT INTO projects(name,description,owner) VALUES(?,'QA aislada',?) RETURNING id","QA "+client,uid)["id"]
                db.run("INSERT INTO project_clients(project,client) VALUES(?,?)",pid,client)
            elif len(projects)>1:
                raise RuntimeError("El entorno base de QA tiene proyectos duplicados")
        db.conn.commit()
        correct=0
        client_ok=area_ok=kind_ok=kind_total=review_ok=review_total=0
        for case in cases:
            ident="benchmark-"+case["case"]
            desk.maildesk.receive(db,dict(id=ident,conversationId=ident,subject=case["subject"],
                body=dict(content=case["body"]),**{"from":{"emailAddress":{"address":"benchmark@example.test"}}}))
            row=db.one("""SELECT i.id,i.assignee,ic.client,c.area,c.kind,k.name AS kind_name
                FROM outlook_threads t JOIN issues i ON i.id=t.issue
                LEFT JOIN issue_clients ic ON ic.issue=i.id
                LEFT JOIN issue_class c ON c.issue=i.id
                LEFT JOIN classification_catalog k ON k.code=c.kind WHERE t.message=?""",ident)
            expected=case["expected"]
            client_match=row["client"]==expected["client"]
            area_match=(row["area"] or None)==expected["area"]
            kind_match=expected["kind"] is None or row["kind_name"]==expected["kind"]
            review_match=expected["area"] is not None or (not row["area"] and not row["kind"] and row["assignee"] is None)
            client_ok+=client_match
            area_ok+=area_match
            if expected["kind"] is not None:
                kind_total+=1
                kind_ok+=kind_match
            if expected["area"] is None:
                review_total+=1
                review_ok+=review_match
            ok=client_match and area_match and kind_match and review_match
            correct+=ok
            history=db.one("""SELECT e.body FROM events e JOIN internal_events p ON p.event=e.id
                WHERE e.issue=? AND (e.body LIKE ? OR e.body LIKE ?) ORDER BY e.id DESC LIMIT 1""",
                row["id"],"Clasificación automática%","Canalización automática%")
            print(json.dumps(dict(case=case["case"],production_folio=case["folio"],ok=ok,expected=expected,
                actual=dict(client=row["client"],area=row["area"] or None,kind=row["kind_name"],assigned=row["assignee"] is not None),
                diagnostic=history["body"] if history else "sin diagnóstico"),ensure_ascii=False),flush=True)
        print("QA_RF_RESULT",json.dumps(dict(total=len(cases),correct=correct,client_correct=client_ok,area_correct=area_ok,
                    known_kind_correct=kind_ok,known_kind_total=kind_total,review_correct=review_ok,review_total=review_total)),flush=True)
        db.conn.close()
        if correct!=len(cases):
            raise SystemExit(1)
if __name__=="__main__":
    main()
