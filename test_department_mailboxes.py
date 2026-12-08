"""Regression checks for isolated department mailboxes; no live Graph calls."""
import sqlite3
import unittest
from unittest.mock import patch
import outlook
import maildesk
import smart_triage
import ai_triage
import os
import json
import routing_policy
from unittest.mock import Mock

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
    def test_requester_display_name_never_uses_email(self):
        self.assertEqual(maildesk.display_requester_name("  María   Pérez  "), "María Pérez")
        self.assertEqual(maildesk.display_requester_name("persona@example.test"), "")
        self.assertEqual(maildesk.display_requester_name(None), "")

    def test_requester_names_for_portal_mail_and_legacy(self):
        db=self.db
        db.run("CREATE TABLE users(id INTEGER PRIMARY KEY,rfc TEXT,name TEXT,email TEXT)")
        db.run("CREATE TABLE issues(id INTEGER PRIMARY KEY,reporter INTEGER REFERENCES users(id))")
        db.run("CREATE TABLE mail_threads(issue INTEGER PRIMARY KEY,address TEXT)")
        db.run("CREATE TABLE public_reports(issue INTEGER PRIMARY KEY,requester TEXT)")
        db.run("CREATE TABLE mail_requester_names(issue INTEGER PRIMARY KEY,name TEXT)")
        db.run("INSERT INTO users VALUES(1,'TEST','Ana López','ana@example.test'),(2,'ASIT:CORREO','Correo de soporte',''),(3,'ASIT:PUBLICO','Portal público','')")
        db.run("INSERT INTO issues VALUES(1,1),(2,2),(3,2),(4,2),(5,3)")
        db.run("INSERT INTO mail_threads VALUES(2,'sender@example.test'),(3,'ANA@example.test'),(4,'unknown@example.test')")
        db.run("INSERT INTO mail_requester_names VALUES(2,'María Pérez')")
        db.run("INSERT INTO public_reports VALUES(5,'Juan García')")
        issues=db.rows("SELECT i.id,u.rfc AS reporter_rfc,u.name AS reported FROM issues i JOIN users u ON u.id=i.reporter")
        self.assertEqual(maildesk.requester_names(db,issues),{
            1:"Ana López",2:"María Pérez",3:"Ana López",4:"Nombre no disponible",5:"Juan García"})

    def test_bi_forward_detection(self):
        def msg(address,subject="Consulta",headers=(),body=""):
            return dict(subject=subject,body=dict(content=body),internetMessageHeaders=[dict(name=k,value=v) for k,v in headers],**{"from":{"emailAddress":{"address":address}}})
        self.assertTrue(maildesk.bi_forwarded(msg("incidencias.bi@amhi.mx","RV: Consulta")))
        self.assertTrue(maildesk.bi_forwarded(msg("cliente@example.test",headers=[("X-MS-Exchange-Inbox-Rules-Loop","INCIDENCIAS.BI@AMHI.MX")])))
        self.assertFalse(maildesk.bi_forwarded(msg("cliente@example.test","RV: Consulta",body="incidencias.bi@amhi.mx")))
        self.assertFalse(maildesk.bi_forwarded(msg("cliente@example.test",headers=[("X-MS-Exchange-Inbox-Rules-Loop","fake-incidencias.bi@amhi.mx")])))
        self.assertTrue(maildesk.bi_forwarded(msg("incidencias.bi@amhi.mx","Consulta")))
        self.assertTrue(maildesk.bi_forwarded(msg("cliente@example.test",headers=[("X-MS-Exchange-ForwardingLoop","incidencias.bi@amhi.mx;53bb1ab7-edea-4e35-8c3f-e395807764bf")])))
        self.assertFalse(maildesk.bi_forwarded(msg("cliente@example.test",headers=[("X-MS-Exchange-ForwardingLoop","ForwardingHandled;53bb1ab7-edea-4e35-8c3f-e395807764bf")])))
        self.assertTrue(maildesk.bi_forwarded(dict(msg("cliente@example.test"),toRecipients=[{"emailAddress":{"address":"incidencias.bi@amhi.mx"}}])))
        self.assertTrue(maildesk.bi_forwarded(dict(msg("cliente@example.test"),sender={"emailAddress":{"address":"incidencias.bi@amhi.mx"}})))
        self.assertFalse(maildesk.bi_forwarded(msg("incidencias.bi@amhi.mx","RV: Consulta"),"otro@example.test"))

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



# Anonymized reproduction of a first-contact email, keeping its actual wording.
CAT_STOCKOUT_REPORT = """Buen día, equipo de Mesa de Ayuda.

Solicito su apoyo para atender la siguiente incidencia reportada a través de nuestro Centro de Atención a Clientes.

**Cliente:** PEMEX
**Nombre del solicitante:** Persona de prueba
**Teléfono de contacto:** 55 0000 0000
**Correo electrónico:** usuario@example.test
**Fecha y hora de la llamada:** 01/12/2026 – 17:35 h
**NUR o referencia:** 0000000000

**Descripción de la incidencia:**

El cliente reporta que acudió a la farmacia asignada para realizar el surtimiento de su receta médica. Sin embargo, el personal de farmacia le informó que no cuenta con disponibilidad del medicamento de prueba.

El cliente indica que cuenta con una receta vigente y que es la segunda ocasión que acude a la sucursal sin obtener el medicamento.

**Solicitud del cliente:**

Validar la disponibilidad del medicamento, confirmar si existe otra farmacia dentro de la red que pueda realizar el surtimiento y proporcionar una alternativa de atención.

**Agente CAT:** Agente de prueba

**Observaciones adicionales:**
- El cliente cuenta con receta médica vigente.
- No se ha realizado el surtimiento del medicamento.
- El cliente solicita seguimiento vía telefónica.
- Se solicita atención prioritaria debido a la continuidad de su tratamiento.

Quedo pendiente de sus comentarios para proporcionar seguimiento al cliente.

Saludos.

**Centro de Atención a Clientes (CAT)**"""


class SmartMailTriage(unittest.TestCase):
    def setUp(self):
        self.active={"redes farmacia":"Redes Farmacia","redes personas morales":"Redes Personas Morales",
                     "redes personas físicas":"Redes Personas Físicas","sistemas":"Sistemas"}
        def row(code,name,area,people=()):
            return dict(code=code,name=name,areas=[area],people=list(people),archived=0,project=None,description="")
        self.rows=[row("farm","Falta de medicamento","Redes Farmacia",[7]),
                   row("ean","Cambio de EAN","Redes Farmacia"),
                   row("prices","Diferencia de precios","Redes Personas Morales")]
    def decide(self,subject,body):
        return smart_triage.decide(subject,body,self.rows,self.active,1,1)
    def classify(self,subject,body,people=(),forced_area=None,projects=(),allow_ai=True):
        db=Mock()
        db.rows.return_value=list(projects)
        info={}
        with patch.object(routing_policy,"active_departments",return_value=self.active), \
             patch.object(routing_policy,"candidates",return_value=people), \
             patch.object(maildesk.sla_catalog,"all_records",return_value=self.rows):
            result=maildesk.classify_mail(db,subject,body,1,info,forced_area,allow_ai)
        return result,info
    def test_cat_structured_first_contact(self):
        body="De: agente CAT\nÁrea de origen: Atención a Clientes (CAT)\nNombre: Prueba\nDescripción: reporta que no tienen medicina."
        result,info=self.classify("Seguimiento de llamada",body,[dict(id=7,area="Redes Farmacia")])
        self.assertEqual(result[2]["code"],"farm")
        self.assertEqual(result[3:5],("Redes Farmacia",7))
        self.assertEqual(info["version"],"5.0")
    def test_area_only_without_person(self):
        result,info=self.classify("Soporte","Descripción: no puede iniciar sesión en Callmed",[dict(id=7,area="Sistemas")])
        self.assertEqual(result[2:5],(None,"Sistemas",None))
        self.assertIn("pendiente",info["reason"])
    def test_physical_network_area(self):
        result,_=self.classify("Alta de médico","Solicitud recibida por teléfono")
        self.assertEqual(result[2:5],(None,"Redes Personas Físicas",None))
    def test_two_categories_same_department(self):
        result,_=self.classify("Cambio de EAN","También falta de medicamento")
        self.assertEqual(result[2:5],(None,"Redes Farmacia",None))
    def test_cross_area_conflict(self):
        result,_=self.classify("Falta de medicamento","El sistema no responde")
        self.assertEqual(result[2:5],(None,None,None))
    def test_metadata_not_evidence(self):
        result,_=self.classify("Seguimiento","Nombre del cliente: Falta de medicamento\nÁrea de origen: Redes Farmacia\nDescripción: revisar solicitud")
        self.assertEqual(result[2:5],(None,None,None))
    def test_quoted_history_ignored(self):
        result,_=self.classify("Seguimiento","El sistema no responde\nDe: otro@example.com\nPara: agente@example.com\nAsunto: Falta de medicamento\nFalta de medicamento")
        self.assertEqual(result[2:5],(None,"Sistemas",None))
    def test_cancelled_not_routed(self):
        result,_=self.classify("Falta de medicamento","Ya se solucionó")
        self.assertEqual(result[2:5],(None,None,None))
    def test_explicit_destination_conflict(self):
        result,_=self.classify("Falta de medicamento","Área destino: Sistemas")
        self.assertEqual(result[2:5],(None,None,None))
    def test_no_inactive_destination(self):
        result,_=self.classify("Seguimiento","Área destino: Departamento eliminado")
        self.assertEqual(result[2:5],(None,None,None))
    def test_unique_authorized_person_only(self):
        people=[dict(id=7,area="Sistemas"),dict(id=9,area="Redes Farmacia")]
        result,_=self.classify("Falta de medicamento","No hay medicamento",people)
        self.assertEqual(result[3:5],("Redes Farmacia",None))
    def test_corroborated_evidence(self):
        winner,_=self.decide("Falta de medicamento","No hay medicamento")
        self.assertEqual(winner["origin"],"asunto y contenido")
    def test_department_mailbox_stays_scoped(self):
        result,_=self.classify("Falta de medicamento","No hay medicamento",forced_area="Sistemas")
        self.assertEqual(result[2:5],(None,None,None))
    def test_multiple_clients_not_routed(self):
        result,_=self.classify("PEMEX CNBV","Falta de medicamento")
        self.assertEqual(result[2:5],(None,None,None))
    def test_admin_synonyms(self):
        self.rows.append(dict(code="custom",name="Revisión especializada",areas=["Sistemas"],people=[],archived=0,project=None,description="Sinónimos: bloqueo de pantalla"))
        result,_=self.classify("Bloqueo de pantalla","Incidencia")
        self.assertEqual(result[2]["code"],"custom")
        self.assertEqual(result[3],"Sistemas")


    def test_cat_full_narrative_stockout(self):
        result,info=self.classify("Reporte de incidencia",CAT_STOCKOUT_REPORT)
        self.assertEqual(result[0],"pemex")
        self.assertEqual(result[2]["code"],"farm")
        self.assertEqual(result[3:5],("Redes Farmacia",None))
        self.assertEqual(info["method"],"hecho contextual de desabasto")
        self.assertEqual(info["origin"],"contenido")
    def test_stockout_language_variants(self):
        for body in ("No cuenta con disponibilidad del medicamento",
                     "No cuentan con existencias de los medicamentos",
                     "El medicamento solicitado no está disponible",
                     "Acudió a la sucursal sin poder obtener el medicamento",
                     "No había existencia del medicamento",
                     "La farmacia informó que el medicamento estaba agotado"):
            with self.subTest(body=body):
                result,_=self.classify("Seguimiento",body)
                self.assertEqual(result[2]["code"],"farm")
                self.assertEqual(result[3],"Redes Farmacia")
    def test_availability_request_without_stockout(self):
        for body in ("Validar la disponibilidad del medicamento",
                     "Confirmar si existe otra farmacia para realizar el surtimiento",
                     "Cuenta con disponibilidad del medicamento y receta vigente",
                     "No hay falta de medicamento",
                     "El medicamento ya fue surtido"):
            with self.subTest(body=body):
                result,_=self.classify("Consulta",body)
                self.assertEqual(result[2:5],(None,None,None))
    def test_stockout_metadata_does_not_route(self):
        result,_=self.classify("Consulta","**Nombre del solicitante:** No cuenta con disponibilidad del medicamento\n**NUR o referencia:** Falta de medicamento\n**Fecha y hora de la llamada:** Falta de medicamento\n**Descripción:** Solicita información")
        self.assertEqual(result[2:5],(None,None,None))
    def test_stockout_quoted_history_does_not_route(self):
        result,_=self.classify("Seguimiento","Validar disponibilidad del medicamento\nDe: antiguo@example.test\nNo cuenta con disponibilidad del medicamento")
        self.assertEqual(result[2:5],(None,None,None))
    def test_stockout_and_system_failure_still_conflict(self):
        result,_=self.classify("Reporte","No cuenta con disponibilidad del medicamento. También el sistema no responde.")
        self.assertEqual(result[2:5],(None,None,None))
    def test_stockout_without_active_classification_routes_area_only(self):
        self.rows[0]["archived"]=1
        result,_=self.classify("Reporte","No cuenta con disponibilidad del medicamento")
        self.assertEqual(result[2:5],(None,"Redes Farmacia",None))
    def test_stockout_with_cancelled_request(self):
        result,_=self.classify("Reporte","No cuenta con disponibilidad del medicamento. Solicitud cancelada.")
        self.assertEqual(result[2:5],(None,None,None))
    def test_stockout_does_not_escape_department_mailbox(self):
        result,_=self.classify("Reporte",CAT_STOCKOUT_REPORT,forced_area="Sistemas")
        self.assertEqual(result[2:5],(None,None,None))


    def test_reported_production_subjects(self):
        cases=[
            ("CNBV | Error al consultar autorización en portal | NUR 0000000000","cnbv","Sistemas",None,None),
            ("PEMEX | Receta sin surtir por falta de existencias | NUR 0000000000","pemex","Redes Farmacia","farm","Alta"),
            ("PEMEX | Hospital rechaza carta de autorización | NUR 0000000000","pemex","Redes Personas Morales",None,"Alta"),
            ("CNBV | Dificultad para agendar consulta con especialista | NUR 0000000000","cnbv","Redes Personas Físicas",None,None),
            ("CNBV | Incidencia de atención médica | Prestador no reconoce convenio","cnbv",None,None,None),
        ]
        for subject,client,area,kind,priority in cases:
            with self.subTest(subject=subject):
                result,_=self.classify(subject,"Reporte de primer contacto")
                self.assertEqual(result[0],client)
                self.assertEqual(result[3],area)
                self.assertEqual(result[2]["code"] if result[2] else None,kind)
                self.assertIsNone(result[4])
                self.assertEqual(smart_triage.priority_hint(subject,"",area),priority)
    def test_provider_type_from_body(self):
        subject="CNBV | Prestador no reconoce convenio"
        for body,area in (("Médico independiente sin convenio activo","Redes Personas Físicas"),
                          ("Hospital no reconoce el convenio","Redes Personas Morales")):
            with self.subTest(body=body):
                result,_=self.classify(subject,body)
                self.assertEqual(result[3],area)
    def test_domain_conflict_and_inactive_department(self):
        result,_=self.classify("Hospital rechaza carta de autorización","El portal no funciona")
        self.assertEqual(result[2:5],(None,None,None))
        self.active.pop("redes personas morales")
        result,_=self.classify("Hospital rechaza carta de autorización","Reporte CAT")
        self.assertEqual(result[2:5],(None,None,None))
    def test_domain_mentions_without_problem(self):
        for body in ("Consultar autorización en portal","Hospital acepta carta de autorización",
                     "Médico independiente con convenio activo","El cliente solicita información de hospitales"):
            with self.subTest(body=body):
                result,_=self.classify("Consulta",body)
                self.assertEqual(result[2:5],(None,None,None))
    def test_domain_cancelled_and_quoted(self):
        result,_=self.classify("Hospital rechaza carta de autorización","Solicitud cancelada")
        self.assertEqual(result[2:5],(None,None,None))
        result,_=self.classify("Consulta","Validar datos\nDe: antiguo@example.test\nError al consultar autorización en portal")
        self.assertEqual(result[2:5],(None,None,None))
    def test_domain_forced_mailbox_remains_isolated(self):
        result,_=self.classify("Hospital rechaza carta de autorización","Reporte CAT",forced_area="Sistemas")
        self.assertEqual(result[2:5],(None,None,None))


    def test_simulation_disclaimer_is_not_cancellation(self):
        result,_=self.classify("PEMEX | Receta sin surtir por falta de existencias","Datos ficticios; no corresponde a una solicitud de atención real. No contactar proveedores ni gestionar servicios reales.")
        self.assertEqual(result[2]["code"],"farm")
        self.assertEqual(result[3],"Redes Farmacia")
    def test_real_cancellation_after_simulation_notice(self):
        result,_=self.classify("PEMEX | Receta sin surtir por falta de existencias","Datos ficticios; no corresponde a una solicitud de atención real. Solicitud cancelada.")
        self.assertEqual(result[2:5],(None,None,None))
    def test_ai_disabled_by_default(self):
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"0","OPENAI_API_KEY":"test"}),patch.object(ai_triage,"request_model") as provider:
            self.classify("Consulta","El portal presenta una falla extraña")
            provider.assert_not_called()
    def test_ai_validated_category_and_no_person_without_corroboration(self):
        self.rows.append(dict(code="technical",name="Diagnóstico técnico",areas=["Sistemas"],people=[7],archived=0,project=None,description=""))
        def model(payload):
            option=next(c for c in payload["clasificaciones"] if c["nombre"]=="Diagnóstico técnico")
            return dict(decision="route",certainty="strong",area=option["area"],classification=option["id"])
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"1","OPENAI_API_KEY":"test"}),patch.object(ai_triage,"request_model",side_effect=model):
            result,info=self.classify("Solicitud de apoyo","Al ingresar a una pantalla de consulta aparece una falla",[dict(id=7,area="Sistemas")])
        self.assertEqual(result[2]["code"],"technical")
        self.assertEqual(result[3:5],("Sistemas",None))
        self.assertTrue(info["ai_used"])
    def test_ai_preserves_local_routing_on_timeout(self):
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"1","OPENAI_API_KEY":"test"}),patch.object(ai_triage,"request_model",side_effect=TimeoutError):
            result,info=self.classify("Error al consultar autorización en portal","Reporte CAT")
        self.assertEqual(result[2:5],(None,"Sistemas",None))
        self.assertIn("servicio no disponible",info["reason"])
    def test_ai_cannot_choose_unknown_or_mismatched_catalog(self):
        for response in (dict(decision="route",certainty="strong",area="999",classification=""),dict(decision="route",certainty="strong",area="4",classification="999"),dict(decision="route",certainty="uncertain",area="4",classification=""),dict(decision="route",certainty="strong",area="4",classification="",assignee="7")):
            with self.subTest(response=response),patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"1","OPENAI_API_KEY":"test"}),patch.object(ai_triage,"request_model",return_value=response):
                result,_=self.classify("Solicitud de apoyo","Al ingresar a una pantalla de consulta aparece una falla")
                self.assertEqual(result[2:5],(None,None,None))
    def test_ai_never_overrides_conflict_or_cancelled_or_forced_mailbox(self):
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"1","OPENAI_API_KEY":"test"}),patch.object(ai_triage,"request_model") as provider:
            for subject,body,forced in (("Falta de medicamento","El sistema no responde",None),("Reporte","No cuenta con disponibilidad del medicamento. Solicitud cancelada.",None),("Reporte","Al ingresar a una pantalla aparece una falla","Sistemas")):
                self.classify(subject,body,forced_area=forced)
            provider.assert_not_called()
    def test_ai_minimizes_data_and_uses_opaque_catalog_ids(self):
        def model(payload):
            raw=json.dumps(payload,ensure_ascii=False)
            for secret in ("Ximena","ximena","Paredes","paredes","secret123","1234567890","losartan","example.test","private"):
                self.assertNotIn(secret,raw)
            return dict(decision="review",certainty="uncertain",area="",classification="")
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"1","OPENAI_API_KEY":"test"}),patch.object(ai_triage,"request_model",side_effect=model) as provider:
            self.classify("Solicitud de apoyo 1234567890","Nombre del solicitante: Ximena Paredes\nCorreo electrónico: private@example.test\nAl ingresar a una pantalla de consulta aparece una falla secret123 Losartan")
            provider.assert_called_once()
    def test_ai_transport_requests_strict_schema_and_no_storage(self):
        from unittest.mock import MagicMock
        response=MagicMock()
        response.__enter__.return_value.read.return_value=json.dumps(dict(status="completed",output=[dict(type="message",content=[dict(type="output_text",text=json.dumps(dict(decision="review",certainty="uncertain",area="",classification="")))])])).encode()
        opener=MagicMock()
        opener.open.return_value=response
        with patch.dict(os.environ,{"OPENAI_API_KEY":"test","ASIT_TRIAGE_AI_MODEL":"gpt-4.1-mini"}),patch.object(ai_triage,"build_opener",return_value=opener):
            self.assertEqual(ai_triage.request_model({"asunto":"error"} )["decision"],"review")
        req=opener.open.call_args.args[0]
        payload=json.loads(req.data)
        self.assertFalse(payload["store"])
        self.assertTrue(payload["text"]["format"]["strict"])
        self.assertEqual(opener.open.call_args.kwargs["timeout"],8)
        self.assertEqual(req.full_url,"https://api.openai.com/v1/responses")


    def test_ai_assigns_only_unique_authorized_catalog_person_with_local_area_evidence(self):
        self.rows.append(dict(code="technical",name="Diagnóstico técnico",areas=["Sistemas"],people=[7,9],archived=0,project=None,description=""))
        def model(payload):
            option=next(c for c in payload["clasificaciones"] if c["nombre"]=="Diagnóstico técnico")
            return dict(decision="route",certainty="strong",area=option["area"],classification=option["id"])
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"1","OPENAI_API_KEY":"test"}),patch.object(ai_triage,"request_model",side_effect=model):
            subject="Error al consultar autorización en portal"
            result,_=self.classify(subject,"Reporte CAT",[dict(id=7,area="Sistemas"),dict(id=8,area="Sistemas"),dict(id=9,area="Redes Farmacia")])
            self.assertEqual(result[3:5],("Sistemas",7))
            result,_=self.classify(subject,"Reporte CAT",[dict(id=7,area="Sistemas"),dict(id=9,area="Sistemas")])
            self.assertEqual(result[3:5],("Sistemas",None))


    def test_duplicate_projects_keep_unanimous_global_classification(self):
        projects=[dict(id=2,name="PEMEX A",client="pemex"),dict(id=3,name="PEMEX B",client="pemex")]
        result,info=self.classify("PEMEX | Falta de medicamento","No cuenta con disponibilidad del medicamento",people=[dict(id=7,area="Redes Farmacia")],projects=projects)
        self.assertEqual(result[:2],("pemex",1))
        self.assertEqual(result[2]["code"],"farm")
        self.assertEqual(result[3:5],("Redes Farmacia",None))
        self.assertTrue(info["project_pending"])
    def test_duplicate_projects_allow_area_only(self):
        projects=[dict(id=2,name="CNBV A",client="cnbv"),dict(id=3,name="CNBV B",client="cnbv")]
        result,info=self.classify("CNBV | Error al consultar autorización en portal","Reporte CAT",projects=projects)
        self.assertEqual(result,("cnbv",1,None,"Sistemas",None))
        self.assertIn("proyecto pendiente",info["reason"])
    def test_duplicate_projects_never_choose_scoped_category(self):
        projects=[dict(id=2,name="PEMEX A",client="pemex"),dict(id=3,name="PEMEX B",client="pemex")]
        self.rows.append(dict(self.rows[0],code="farm-local",project=2))
        result,_=self.classify("PEMEX | Falta de medicamento","No hay medicamento",projects=projects)
        self.assertEqual(result,("pemex",1,None,"Redes Farmacia",None))
    def test_duplicate_projects_conflict_cancellation_and_ai(self):
        projects=[dict(id=2,name="PEMEX A",client="pemex"),dict(id=3,name="PEMEX B",client="pemex")]
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"1","OPENAI_API_KEY":"test"}),patch.object(ai_triage,"request_model") as provider:
            for body in ("El sistema no responde","Solicitud cancelada"):
                result,_=self.classify("PEMEX | Falta de medicamento",body,projects=projects)
                self.assertEqual(result,("pemex",1,None,None,None))
            provider.assert_not_called()
    def test_diagnostic_mode_never_sends_data(self):
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"1","OPENAI_API_KEY":"test"}),patch.object(ai_triage,"request_model") as provider:
            result,_=self.classify("Error al consultar autorización en portal","Reporte CAT",allow_ai=False)
            self.assertEqual(result[3],"Sistemas")
            provider.assert_not_called()


    def test_rapidfuzz_reordered_system_terms_without_api(self):
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"0"}):
            result,info=self.classify("Autorización portal error consultar","Reporte CAT")
        self.assertEqual(result[3:5],("Sistemas",None))
        self.assertIn("RapidFuzz",info["reason"])
    def test_rapidfuzz_catalog_reordered_terms(self):
        self.rows.append(dict(code="load-prices",name="Carga de lista de precios",areas=["Redes Personas Morales"],people=[7],archived=0,project=None,description=""))
        with patch.dict(os.environ,{"ASIT_TRIAGE_AI_ENABLED":"0"}):
            result,info=self.classify("Precios lista cargar","Solicitud de apoyo",people=[dict(id=7,area="Redes Personas Morales")])
        self.assertEqual(result[2]["code"],"load-prices")
        self.assertEqual(result[3:5],("Redes Personas Morales",None))
        self.assertIn("RapidFuzz",info["method"])
    def test_rapidfuzz_does_not_accept_short_identifier_mismatch(self):
        import lexical_triage
        self.assertEqual(lexical_triage.match(("liberar","folio","nur"),("liberar","folio","nvr")),0)
    def test_rapidfuzz_no_override_cancelled_request(self):
        result,_=self.classify("Autorización portal error consultar","Solicitud cancelada")
        self.assertEqual(result[2:5],(None,None,None))
    def test_rapidfuzz_no_route_unknown_provider(self):
        result,_=self.classify("Prestador no reconoce convenio","Tipo de prestador desconocido")
        self.assertEqual(result[2:5],(None,None,None))


    def test_historical_closed_issue_does_not_conflict(self):
        result,_=self.classify("Error en el portal","El sistema no responde. Una falta de medicamento corresponde a un antecedente ya atendido.")
        self.assertEqual(result[3],"Sistemas")
    def test_historical_unresolved_issue_still_conflicts(self):
        result,_=self.classify("Error en el portal","El sistema no responde. El antecedente de falta de medicamento sigue pendiente de resolver.")
        self.assertEqual(result[2:5],(None,None,None))
    def test_scoped_exclusion_not_global_cancellation(self):
        result,_=self.classify("Consulta con especialista","El convenio individual quedó inactivo.\nSolicitud del cliente:\nRegularizar el convenio individual del prestador.\nNo se solicita modificar el convenio de la clínica.")
        self.assertEqual(result[3],"Redes Personas Físicas")
    def test_scoped_exclusion_without_positive_request_still_abstains(self):
        result,_=self.classify("Falta de medicamento","No se solicita modificar el pedido.")
        self.assertEqual(result[2:5],(None,None,None))
    def test_past_stockout_state_is_supported(self):
        result,_=self.classify("Seguimiento","La farmacia informó que el medicamento solicitado estaba agotado.")
        self.assertEqual(result[2]["code"],"farm")
    def test_explicit_cancellation_not_erased_by_positive_request(self):
        result,_=self.classify("Falta de medicamento","Solicitud del cliente:\nRevisar disponibilidad.\nNo se solicita modificar el pedido. Solicitud cancelada.")
        self.assertEqual(result[2:5],(None,None,None))


    def test_exact_keyword_subject_or_body(self):
        self.rows[0]["description"]="Palabras clave: desabasto; existencias"
        for subject,body in (("DESABASTO","Solicitud"),("Seguimiento","Se reporta desabasto")):
            with self.subTest(subject=subject,body=body):
                result,info=self.classify(subject,body,allow_ai=False)
                self.assertEqual(result[2]["code"],"farm")
                self.assertEqual(result[3],"Redes Farmacia")
                self.assertIn("palabra clave",info["method"])
    def test_exact_identifier_and_department_name(self):
        result,_=self.classify("EAN","",allow_ai=False)
        self.assertEqual(result[2]["code"],"ean")
        self.assertEqual(result[3],"Redes Farmacia")
        self.rows=[]
        result,_=self.classify("USO DE LA PLATAFORMA REDES PERSONAS MORALES","",allow_ai=False)
        self.assertEqual(result[3],"Redes Personas Morales")
        self.active["redes lista de precios"]="Redes Lista de Precios"
        result,_=self.classify("Seguimiento","Área solicitada: Lista de precios",allow_ai=False)
        self.assertEqual(result[3],"Redes Lista de Precios")
    def test_single_keyword_conflict_generic_metadata_and_cancellation(self):
        self.rows[0]["description"]="Palabras clave: desabasto; error"
        self.rows[2]["description"]="Palabras clave: desabasto"
        for subject,body in (("Desabasto",""),("Error",""),("Consulta","Nombre del solicitante: desabasto"),("Desabasto","Solicitud cancelada")):
            with self.subTest(subject=subject,body=body):
                result,_=self.classify(subject,body,allow_ai=False)
                self.assertEqual(result[2:5],(None,None,None))
    def test_single_catalog_label_and_no_partial_word(self):
        self.rows.append(dict(code="trans",name="Transcripciones",areas=["Redes Farmacia"],people=[],archived=0,project=None,description=""))
        result,_=self.classify("Seguimiento","Transcripciones",allow_ai=False)
        self.assertEqual(result[2]["code"],"trans")
        result,_=self.classify("NEAN","",allow_ai=False)
        self.assertEqual(result[2:5],(None,None,None))

    def test_department_first_without_any_catalog(self):
        self.rows=[]
        for subject,body,area in (
            ("Seguimiento","Gestionar la liberación del NUR retenido.","Redes Farmacia"),
            ("Seguimiento","Actualizar los datos del médico independiente.","Redes Personas Físicas"),
            ("Seguimiento","Validar el estado de cuenta del prestador institucional.","Redes Personas Morales"),
            ("Seguimiento","El sistema no responde.","Sistemas")):
            with self.subTest(area=area):
                result,_=self.classify(subject,body)
                self.assertEqual(result[2:5],(None,area,None))
    def test_department_first_without_catalog_rejects_conflicts(self):
        self.rows=[]
        result,_=self.classify("Cambio de EAN","El hospital rechaza carta de autorización.")
        self.assertEqual(result[2:5],(None,None,None))
    def test_department_first_excludes_specific_unrequested_authorization(self):
        self.rows=[]
        result,_=self.classify("Seguimiento","No se solicita una nueva autorización ni sustituir el medicamento.\nSolicitud del cliente:\nGestionar la liberación del NUR retenido.")
        self.assertEqual(result[2:5],(None,"Redes Farmacia",None))
    def test_department_first_inactive_area_not_assigned(self):
        self.rows=[]
        self.active.pop("redes farmacia")
        result,_=self.classify("Cambio de EAN","Reporte CAT")
        self.assertEqual(result[2:5],(None,None,None))


class SupportSignature(unittest.TestCase):
    # Tiny PNG fixture, not the organization artwork.
    IMAGE = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAACklEQVR4nGNgAAIAAAUAAYoz4ygAAAAASUVORK5CYII="

    def setUp(self):
        import support_mail_signature as branding
        self.branding = branding
        self.db = DB()
        self.addCleanup(self.db.conn.close)
        self.env = patch.dict(os.environ, {"ASIT_HELPDESK_SIGNATURE_PNG": self.IMAGE})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.branding.signature_image.cache_clear()
        self.addCleanup(self.branding.signature_image.cache_clear)
        db = self.db
        for statement in (
            "CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT)",
            "CREATE TABLE issues(id INTEGER PRIMARY KEY,reporter INTEGER,title TEXT)",
            "CREATE TABLE issue_folios(issue INTEGER,folio TEXT)",
            "CREATE TABLE issue_files(id INTEGER PRIMARY KEY,filename TEXT,content BLOB)",
            "CREATE TABLE outlook_auth(mailbox TEXT PRIMARY KEY,refresh TEXT)",
            "CREATE TABLE outlook_threads(issue INTEGER PRIMARY KEY,conversation TEXT,message TEXT)",
            "CREATE TABLE outbox_delivery(outgoing INTEGER PRIMARY KEY REFERENCES mail_out(id) ON DELETE CASCADE,status TEXT,retry_at INTEGER)",
            "CREATE TABLE outbox_files(outgoing INTEGER REFERENCES mail_out(id) ON DELETE CASCADE,file INTEGER)",
            "CREATE TABLE area_mailboxes(mailbox TEXT)",
        ):
            db.run(statement)
        maildesk.install(db,"INTEGER PRIMARY KEY")
        db.run("INSERT INTO outlook_auth VALUES(?, 'test')",maildesk.MAILBOX)
        db.run("INSERT INTO users VALUES(1,'cliente@example.test')")
        db.run("INSERT INTO issues VALUES(1,1,'Folio de prueba')")
        db.run("INSERT INTO issue_folios VALUES(1,'FOLIO-00001')")
        db.run("INSERT INTO issue_files VALUES(1,'prueba.txt',?)",b"archivo")
        db.conn.commit()

    def deliver(self, mailbox=maildesk.MAILBOX, mode="direct"):
        from contextlib import ExitStack
        with ExitStack() as st:
            st.enter_context(patch.object(maildesk,"delegated_token",return_value={"access_token":"test"}))
            graph = st.enter_context(patch.object(maildesk,"graph",return_value={"value":[],"@odata.deltaLink":"synthetic"}))
            st.enter_context(patch.object(maildesk,"recover_attachments"))
            st.enter_context(patch.object(maildesk,"recover_inline_history"))
            st.enter_context(patch("notifications.collect_email"))
            st.enter_context(patch("notifications.deliver_email"))
            maildesk.sync(self.db,mailbox,mode)
            return [(c.args[0],c.args[2]["message"]) for c in graph.call_args_list if len(c.args)>2]

    def assert_signed(self, message):
        self.assertEqual(message["body"]["contentType"], "HTML")
        body=message["body"]["content"]
        self.assertEqual(body.count("Mesa de Ayuda · AMHI"), 1)
        self.assertIn('href="mailto:mesadeayuda@amhi.mx"',body)
        self.assertIn('href="https://asit-desk-production.up.railway.app/reportar"',body)
        self.assertIn("cid:"+self.branding.CID,body)
        self.assertNotIn(self.branding.MARKER,body)
        a = [f for f in message["attachments"] if f.get("isInline")]
        self.assertEqual(len(a),1)
        self.assertEqual(a[0]["contentBytes"],self.IMAGE)
        self.assertEqual(a[0]["contentId"],self.branding.CID)

    def test_general_thread_and_copy_keep_routing_and_attachments(self):
        self.db.run("INSERT INTO outlook_threads VALUES(1,?,'thread message')",maildesk.MAILBOX+":example")
        maildesk.queue_update(self.db,1,"Nueva","En atención",body="Prueba",body_html="<p><b>Prueba</b></p>",
                              file_ids=(1,),cc_email="copia@example.test",support_reply=True)
        messages = self.deliver()
        self.assertEqual(len(messages),2)
        self.assertTrue(messages[0][0].endswith("/messages/thread%20message/reply"))
        self.assertTrue(messages[1][0].endswith("/sendMail"))
        self.assertIn("copia@example.test",str(messages[1][1]["toRecipients"]))
        for _,message in messages:
            self.assert_signed(message)
            self.assertIn("<b>Prueba</b>",message["body"]["content"])
            self.assertIn("prueba.txt",[a["name"] for a in message["attachments"]])

    def test_public_portal_plain_reply_escapes_text_and_no_mail_on_status_only(self):
        maildesk.queue_update(self.db,1,"Nueva","En atención",support_reply=True)
        maildesk.queue_update(self.db,1,"En atención","En atención",body="Validado <equipo>.",support_reply=True)
        messages=self.deliver()
        self.assertEqual(len(messages),2)
        self.assertEqual(messages[0][1]["body"]["contentType"],"Text")
        self.assertNotIn("attachments",messages[0][1])
        self.assertTrue(messages[1][0].endswith("/sendMail"))
        self.assert_signed(messages[1][1])
        self.assertIn("Validado &lt;equipo&gt;.",messages[1][1]["body"]["content"])

    def test_department_does_not_inherit_general_mailbox_brand(self):
        target="departamento@example.test"
        self.db.run("INSERT INTO outlook_auth VALUES(?,'test')",target)
        self.db.run("INSERT INTO outlook_threads VALUES(1,?,'department-thread')",target+":example")
        maildesk.queue_update(self.db,1,"Nueva","En atención",body="Respuesta correcta.",support_reply=True)
        _,message=self.deliver(target, "shared")[0]
        self.assertEqual(message["from"]["emailAddress"]["address"],target)
        self.assertEqual(message["body"]["contentType"],"Text")
        self.assertNotIn("attachments",message)
        self.assertNotIn("mesadeayuda",message["body"]["content"])

    def test_degraded_asset_preserves_links(self):
        with patch.dict(os.environ,{"ASIT_HELPDESK_SIGNATURE_PNG":"invalid"}):
            self.branding.signature_image.cache_clear()
            body,attachment=self.branding.content("Respuesta",self.branding.MARKER,True)
            self.assertIsNone(attachment)
            self.assertNotIn("cid:",body["content"])
            self.assertIn(self.branding.PORTAL,body["content"])
            self.assertIn("mailto:"+self.branding.ADDRESS,body["content"])


if __name__=="__main__":
    unittest.main()
