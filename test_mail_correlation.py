"""100 synthetic mail-correlation scenarios, no Graph or outbound calls."""
import os
import tempfile
import unittest
from unittest.mock import patch
from cryptography.fernet import Fernet

class Correlation(unittest.TestCase):
    def test_100_scenarios(self):
        with tempfile.TemporaryDirectory() as tmp:
            previous=os.environ.copy()
            try:
                for key in ("DATABASE_URL","RAILWAY_ENVIRONMENT_ID","OPENAI_API_KEY"):
                    os.environ.pop(key,None)
                os.environ.update(SQLITE_PATH=tmp+"/mail.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345",ASIT_SECURITY_KEY=Fernet.generate_key().decode())
                import desk
                import maildesk as md
                import mail_correlation as mc
                from clients import project_client
                desk.initialize()
                db=desk.DB()
                self.addCleanup(db.conn.close)
                def classify(db,subject,body,pid,diagnostic,**kwargs):
                    diagnostic.update(reason="prueba sintética")
                    return project_client(subject),pid,None,None,None
                def count(table):
                    return db.one("SELECT COUNT(*) AS n FROM "+table)["n"]
                def make(tag,subject,address,conversation,body,recipients=(),refs=(),mid=None):
                    return dict(id=tag,conversationId=conversation,subject=subject,body=dict(content=body),
                        internetMessageId=mid or "<"+tag+"@example.test>",
                        internetMessageHeaders=[dict(name="References",value=" ".join(refs))] if refs else [],
                        **{"from":{"emailAddress":{"address":address,"name":address.split("@")[0]}},
                        "toRecipients":[{"emailAddress":{"address":a}} for a in recipients]})
                def send(msg,mailbox=md.MAILBOX,files=()):
                    return md.receive(db,msg,files,(),mailbox)
                completed=0
                with patch.object(md,"classify_mail",side_effect=classify):
                    for mode in range(10):
                        for variant in range(10):
                            with self.subTest(mode=mode,variant=variant):
                                key=f"qa-{mode}-{variant}"
                                subject="BANCOMEXT - CUENTAS PENDIENTES "+key
                                body=("Solicitamos la validación de las cuentas pendientes del banco dos, correspondientes "
                                      "al reporte individual de conciliación financiera número "+key+" y su documentación específica.")
                                original=f"orig-{key}@example.test"
                                other=f"cc-{key}@example.test"
                                stranger=f"unknown-{key}@example.test"
                                conv="conv-"+key
                                first=make(key+"-origin",subject,original,conv,body,(md.MAILBOX,other))
                                iid=send(first)
                                self.assertIsInstance(iid,int)
                                folio=db.one("SELECT folio FROM issue_folios WHERE issue=?",iid)["folio"]
                                total=count("issues")
                                pending=count("mail_correlation_review")
                                reply="RE: "+subject
                                target=md.MAILBOX
                                sender=original
                                msgbody="Adjunto información adicional."
                                conversation=conv
                                refs=()
                                expected="follow"
                                if mode==0:pass
                                elif mode==1:sender=other
                                elif mode==2:
                                    sender=other;target=md.BI_FORWARDER;conversation="external-"+key;refs=(first["internetMessageId"],)
                                elif mode==3:
                                    sender=other;reply="Actualización conciliación "+key;refs=(first["internetMessageId"],);conversation="different-"+key
                                elif mode==4:
                                    sender=other;conversation="changed-"+key;msgbody="Confirmado.\n\n> "+body
                                elif mode==5:
                                    reply=subject;msgbody="Solicitud independiente para otra cuenta.";expected="new"
                                elif mode==6:
                                    sender=stranger;expected="review_link"
                                elif mode==7:
                                    sender=stranger;conversation="unknown-"+key;refs=(first["internetMessageId"],);expected="review_new"
                                elif mode==8:
                                    send(make(key+"-second",subject,original,"second-"+key,body,(md.MAILBOX,other)))
                                    total=count("issues");sender=original;conversation="ambiguous-"+key;msgbody="Confirmado.\n"+body;expected="review_new"
                                elif mode==9:
                                    sender=other;refs=(first["internetMessageId"],);expected="duplicate"
                                msg=make(key+"-reply",reply,sender,conversation,msgbody,(md.MAILBOX,original),refs)
                                if mode==2 or mode==9:
                                    db.run("INSERT INTO issue_class(issue,kind,area) VALUES(?,?,?)",iid,"","Redes Personas Morales")
                                result=send(msg,target,files=(("evidence-"+key+".txt",b"synthetic"),))
                                if expected in ("follow","duplicate"):
                                    self.assertEqual(result,iid)
                                    self.assertEqual(count("issues"),total)
                                    self.assertEqual(count("mail_correlation_review"),pending)
                                    self.assertEqual(db.one("SELECT folio FROM issue_folios WHERE issue=?",iid)["folio"],folio)
                                    self.assertEqual(db.one("SELECT address FROM mail_threads WHERE issue=?",iid)["address"],original)
                                    self.assertTrue(db.one("SELECT id FROM issue_chat WHERE issue=? AND message=?",iid,msgbody))
                                    self.assertTrue(db.one("SELECT id FROM issue_files WHERE issue=? AND filename=?",iid,"evidence-"+key+".txt"))
                                    if sender!=original or target!=md.MAILBOX:
                                        self.assertEqual(db.one("SELECT message FROM outlook_threads WHERE issue=?",iid)["message"],first["id"])
                                    if mode==2 or mode==9:
                                        self.assertEqual(db.one("SELECT area FROM issue_class WHERE issue=?",iid)["area"],"Redes Personas Morales")
                                    if expected=="duplicate":
                                        copy=dict(msg,id=key+"-duplicate")
                                        send(copy,md.BI_FORWARDER)
                                        self.assertEqual(count("issues"),total)
                                        self.assertEqual(db.one("SELECT area FROM issue_class WHERE issue=?",iid)["area"],"Redes Personas Morales")
                                        self.assertEqual(db.one("SELECT COUNT(*) AS n FROM issue_files WHERE issue=? AND filename=?",iid,"evidence-"+key+".txt")["n"],1)
                                elif expected=="new":
                                    self.assertIsInstance(result,int)
                                    self.assertNotEqual(result,iid)
                                    self.assertEqual(count("issues"),total+1)
                                else:
                                    self.assertIsNone(result)
                                    self.assertEqual(count("issues"),total)
                                    self.assertEqual(count("mail_correlation_review"),pending+1)
                                    rows=mc.review_rows(db)
                                    row=next(r for r in rows if r["message"]==md.message_key(target,msg["id"]))
                                    self.assertIn(iid,[c["id"] for c in row["candidates"]])
                                    self.assertEqual(row["files"],["evidence-"+key+".txt"])
                                    resolved=mc.resolve_review(db,row["message"],str(iid) if expected=="review_link" else "new")
                                    self.assertEqual(count("mail_correlation_review"),pending)
                                    self.assertEqual(count("issues"),total+(expected=="review_new"))
                                    self.assertEqual(resolved==iid,expected=="review_link")
                                    self.assertTrue(db.one("SELECT id FROM issue_files WHERE issue=? AND filename=?",resolved,"evidence-"+key+".txt"))
                                db.conn.commit()
                                completed+=1
                    self.assertEqual(completed,100)
                    print("MAIL_CORRELATION_100_OK 100/100; SQLite; simulated mail; no Graph",flush=True)
            finally:
                os.environ.clear();os.environ.update(previous)

if __name__=="__main__":unittest.main(verbosity=2)
