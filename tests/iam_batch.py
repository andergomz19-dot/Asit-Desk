"""Parity, revocation, and query-count regression for batched IAM (isolated DB)."""
import os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
class CountDB:
    def __init__(self,db):self.db=db;self.count=0
    def rows(self,*a):self.count+=1;return self.db.rows(*a)
    def one(self,*a):self.count+=1;return self.db.one(*a)
def main():
    with tempfile.TemporaryDirectory() as tmp:
        for key in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","ASIT_SUPERUSER_RFC","ASIT_SECOND_SUPERUSER_NAME"):
            os.environ.pop(key,None)
        from cryptography.fernet import Fernet
        os.environ.update(SQLITE_PATH=tmp+"/iam.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345678",ASIT_SECURITY_KEY=Fernet.generate_key().decode())
        if os.getenv("ASIT_AUDIT_POSTGRES")=="1":
            import psycopg2
            dsn="postgresql://asit_test:asit_test@127.0.0.1:5432/asit_test"
            with psycopg2.connect(dsn) as connection:
                with connection.cursor() as cur:cur.execute("CREATE SCHEMA iam_batch_test")
            os.environ["DATABASE_URL"]=dsn+"?options=-csearch_path%3Diam_batch_test"
        import desk,iam_catalogs as iam,routing_policy as routing
        desk.initialize()
        db=desk.DB()
        area="Sistemas"
        dep=db.one("SELECT id FROM iam_departments WHERE name=?",area)["id"]
        pid=db.one("INSERT INTO projects(name,description,owner) VALUES(?,?,?) RETURNING id","QA IAM","Sintético",1)["id"]
        ids=[(1,"Administrador")]
        for i in range(50):
            role=("Agente","Supervisor","Usuario","Administrador")[i%4]
            uid=db.one("INSERT INTO users(rfc,name,department,department_id,role,password,first_login) VALUES(?,?,?,?,?,'test',0) RETURNING id",f"TSTX001{i:03d}ABC",f"QA {i}",area,dep if i%3 else None,role)["id"]
            ids.append((uid,role))
            db.run("INSERT INTO members VALUES(?,?)",pid,uid)
            if i%5==0:db.run("INSERT INTO user_permissions(uid,permission,enabled) VALUES(?,?,?)",uid,"receive_assignment",0)
        db.conn.commit()
        def parity():
            legacy=CountDB(db);expected={uid:iam.effective(legacy,uid,role) for uid,role in ids}
            batch=CountDB(db);actual=iam.effective_many(batch,ids)
            assert actual==expected
            assert batch.count<legacy.count and batch.count<=8,(batch.count,legacy.count)
            print("IAM_BATCH_QUERY_COUNT",legacy.count,batch.count,flush=True)
        parity()
        before=routing.candidates(db,project=pid)
        assert before and all(x["id"]!=1 for x in before)
        target=before[0]["id"]
        db.run("INSERT INTO user_permissions(uid,permission,enabled) VALUES(?,?,0) ON CONFLICT(uid,permission) DO UPDATE SET enabled=0",target,"receive_assignment")
        db.conn.commit()
        assert target not in {r["id"] for r in routing.candidates(db,project=pid)}
        parity()
        db.run("INSERT INTO iam_department_permissions(department,permission,allowed) VALUES(?,?,0) ON CONFLICT(department,permission) DO UPDATE SET allowed=0",dep,"receive_assignment")
        db.conn.commit()
        assert not routing.candidates(db,project=pid)
        parity()
        # Bind protected owner and verify a legacy admin no longer gets unconditional root.
        os.environ["ASIT_SUPERUSER_RFC"]="DEMO000101AAA"
        desk.superuser.install(db,desk.PG)
        ids[0]=(1,"Superusuario")
        db.conn.commit();parity()
        assert iam.effective_many(db,[(1,"Superusuario")])[1]["admin_global"]
        db.conn.close()
        print("IAM_BATCH_OK: exact parity, live revocation, department ceiling and protected owner")
if __name__=="__main__":main()
