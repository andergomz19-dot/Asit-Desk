"""Regression checks for isolated department mailboxes; no live Graph calls."""
import sqlite3
import unittest
from unittest.mock import patch
import outlook
import maildesk

class DB:
    def __init__(self):
        self.conn=sqlite3.connect(":memory:")
        self.conn.row_factory=sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
    def run(self,sql,*args):
        return self.conn.execute(sql,args)
    def one(self,sql,*args):
        return self.run(sql,*args).fetchone()
    def rows(self,sql,*args):
        return self.run(sql,*args).fetchall()

class Mailboxes(unittest.TestCase):
    def setUp(self):
        self.db=DB()
        self.db.run("CREATE TABLE iam_departments(id INTEGER PRIMARY KEY,name TEXT,active INTEGER,deleted INTEGER)")
        self.db.run("INSERT INTO iam_departments VALUES(1,'Redes',1,0),(2,'Sistemas',1,0)")
        self.db.run("CREATE TABLE outlook_auth(mailbox TEXT PRIMARY KEY,refresh TEXT NOT NULL)")
        self.db.run("CREATE TABLE mail_cursor(mailbox TEXT PRIMARY KEY,url TEXT NOT NULL)")
        self.db.run("CREATE TABLE outlook_states(session TEXT PRIMARY KEY,state TEXT,verifier TEXT,expires INTEGER)")
        outlook.install(self.db)
    def tearDown(self):
        self.db.conn.close()
    def action(self,**form):
        return outlook.route(self.db,"/outlook","POST","session",{}, {},lambda *a,**k:k,lambda p:p,ValueError,lambda *a:None,form)
    def register(self,mailbox="department@example.com",mode="shared"):
        self.action(action="save",mailbox=mailbox,department="1",mode=mode)
    def test_configuration_and_activation(self):
        self.register()
        self.assertEqual(outlook.get_mailbox(self.db,"department@example.com")["area"],"Redes")
        self.assertEqual(len(outlook.active_mailboxes(self.db)),1)
        with self.assertRaises(ValueError):
            self.action(action="enable",mailbox="department@example.com")
        self.db.run("INSERT INTO outlook_auth VALUES(?,?)","department@example.com","fake-token")
        self.action(action="enable",mailbox="department@example.com")
        self.assertEqual(len(outlook.active_mailboxes(self.db)),2)
        self.db.run("UPDATE iam_departments SET active=0 WHERE id=1")
        self.assertEqual(len(outlook.active_mailboxes(self.db)),1)
    def test_general_mailbox_cannot_be_reassigned(self):
        with self.assertRaises(ValueError):
            self.register(outlook.MAILBOX)
    def test_mode_change_rejected(self):
        self.register()
        with self.assertRaises(ValueError):
            self.register(mode="direct")
    def test_keys_and_graph_roots(self):
        self.assertEqual(maildesk.message_key(outlook.MAILBOX,"id"),"id")
        self.assertNotEqual(maildesk.message_key("a@example.com","id"),maildesk.message_key("b@example.com","id"))
        self.assertEqual(outlook.root("a@example.com","direct"),"https://graph.microsoft.com/v1.0/me")
        self.assertEqual(outlook.root("a@example.com","shared"),"https://graph.microsoft.com/v1.0/users/a%40example.com")
    def test_service_addresses_do_not_loop(self):
        self.register()
        self.assertTrue(maildesk.is_service_address(self.db,"DEPARTMENT@example.com"))
        self.assertFalse(maildesk.is_service_address(self.db,"requester@example.com"))
    def test_oauth_target_is_bound_to_state(self):
        self.register()
        with patch.dict("os.environ",{"MS_CLIENT_ID":"test","MS_CLIENT_SECRET":"test"}):
            redirect=self.action(action="connect",mailbox="department@example.com")
        self.assertIn("Mail.Read.Shared",redirect)
        row=self.db.one("SELECT * FROM outlook_state_targets WHERE session=?","session")
        self.assertEqual(row["mailbox"],"department@example.com")
        self.assertEqual(row["state"],self.db.one("SELECT state FROM outlook_states")["state"])
    def test_sync_uses_correct_auth_and_no_fallback(self):
        self.register()
        self.db.run("INSERT INTO outlook_auth VALUES(?,?)",outlook.MAILBOX,"general-token")
        with patch.object(maildesk,"delegated_token") as refresh:
            maildesk.sync(self.db,"department@example.com","shared","Redes")
            refresh.assert_not_called()

if __name__=="__main__":
    unittest.main()
