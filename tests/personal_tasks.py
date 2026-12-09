"""Task ownership, role boundaries and palette; isolated SQLite."""
import os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def main():
    with tempfile.TemporaryDirectory() as tmp:
        for key in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","ASIT_SUPERUSER_RFC"):os.environ.pop(key,None)
        os.environ.update(SQLITE_PATH=tmp+"/tasks.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345")
        import desk, personal_tasks as pt, iam_catalogs
        from unittest.mock import patch
        desk.initialize();db=desk.DB()
        def user(rfc,name,role,area):
            dep=desk.sla_catalog.department(db,area)
            return db.one("INSERT INTO users(rfc,name,department,department_id,role,password,first_login) VALUES(?,?,?,?,?,'test',0) RETURNING id",rfc,name,area,dep,role)["id"]
        sup=user("TEST000101AAA","Supervisor QA","Supervisor","Sistemas")
        agent=user("TEST000102AAA","Agente QA","Agente","Sistemas")
        other=user("TEST000103AAA","Otro departamento","Agente","Redes Farmacia")
        disabled=user("TEST000104AAA","Suspendido","Agente","Sistemas")
        db.run("UPDATE users SET active=0 WHERE id=?",disabled)
        def payload(**kw):return dict(action="create",title="Tarea QA",description="Descripción",color="red",state="Nueva",tags="qa",due="2026-12-09",**kw)
        def denied(fn):
            try:fn()
            except desk.Notice as exc:assert exc.status==403,exc.status
            else:raise AssertionError("Debe rechazar asignación")
        assert pt.assignable(db,agent,"Agente")=={agent}
        assert pt.assignable(db,sup,"Supervisor")=={sup,agent}
        snap=pt.mutate(db,sup,"Supervisor",payload(),1,desk.Notice)
        task=snap["tasks"][0];assert task["owner"]==sup and task["creator"]==sup
        assert task["color"]=="red"
        pt.mutate(db,sup,"Supervisor",payload(owner=agent),2,desk.Notice)
        assert any(t["owner"]==agent and t["creator"]==sup for t in pt.snapshot(db,sup,"Supervisor")["tasks"])
        denied(lambda:pt.mutate(db,sup,"Supervisor",payload(owner=other),3,desk.Notice))
        denied(lambda:pt.mutate(db,sup,"Supervisor",payload(owner=disabled),3,desk.Notice))
        denied(lambda:pt.mutate(db,agent,"Agente",payload(owner=sup),3,desk.Notice))
        own=pt.mutate(db,agent,"Agente",payload(),4,desk.Notice)
        assert all(t["owner"]==agent for t in own["tasks"])
        flags=iam_catalogs.effective(db,sup,"Supervisor");flags["tasks_assign"]=False
        with patch.object(iam_catalogs,"effective",return_value=flags):
            assert pt.assignable(db,sup,"Supervisor")=={sup}
            denied(lambda:pt.mutate(db,sup,"Supervisor",payload(owner=agent),5,desk.Notice))
        db.conn.close()
        print("PERSONAL_TASKS_OK: default owner, scoped assignments, disabled accounts, revoked permission, color")
if __name__=="__main__":main()
