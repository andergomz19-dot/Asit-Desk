"""End-to-end WSGI security checks with actual password and factor verification."""
import io,json,os,re,sys,tempfile,time
from pathlib import Path
from urllib.parse import urlencode
from cryptography.fernet import Fernet
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.pop("DATABASE_URL",None)
        os.environ.pop("RAILWAY_ENVIRONMENT_ID",None)
        # Only an explicitly selected throwaway CI database is allowed.
        if os.getenv("ASIT_TEST_POSTGRES")=="1":
            os.environ["DATABASE_URL"]="postgresql://asit_test:asit_test@127.0.0.1:5432/asit_test"
        os.environ.update(SQLITE_PATH=tmp+"/desk.sqlite",ADMIN_RFC="DEMO000101AAA",ADMIN_INITIAL_PASSWORD="SoloPrueba12345",ASIT_SECURITY_KEY=Fernet.generate_key().decode())
        import desk
        sec=desk.security
        desk.initialize()
        db=desk.DB()
        from user_names import normalize, normalize_existing
        assert normalize("  JOSÉ   MARÍA DE LA CRUZ  ")=="José María de la Cruz"
        assert normalize("ANA SOFÍA GÓMEZ-RAMÍREZ")=="Ana Sofía Gómez-Ramírez"
        assert normalize("luis del río")=="Luis del Río"
        assert normalize("María McDonald")=="María McDonald"
        original=dict(db.one("SELECT id,rfc,name,password,role FROM users WHERE id=1"))
        db.run("UPDATE users SET name=? WHERE id=1","JOSÉ DE LA CRUZ")
        assert normalize_existing(db)["corregidos"]==1
        actual=dict(db.one("SELECT id,rfc,name,password,role FROM users WHERE id=1"))
        assert actual==dict(original,name="José de la Cruz")
        assert normalize_existing(db)["corregidos"]==0
        assert db.one("SELECT id FROM security_events WHERE kind=? AND outcome='correcto'","normalizacion_nombre: usuario #1")
        db.run("UPDATE users SET name=? WHERE id=1",original["name"])
        db.run("UPDATE users SET first_login=0 WHERE id=1")
        db.run("INSERT INTO sessions VALUES(?,?,?,?)",desk.digest("legacy"),1,"csrf",int(time.time())+7200)
        db.conn.commit()
        cookie="legacy";csrf="csrf"
        def req(path,data=None,status=200,api=False,method=None,token=None,peer="192.0.2.1",mode="navigate"):
            nonlocal cookie,csrf
            method=method or ("POST" if data is not None else "GET")
            body=(json.dumps(data or {}).encode() if api else urlencode(dict(data or {},csrf=token if token is not None else csrf)).encode()) if method!="GET" else b""
            env=dict(PATH_INFO=path,QUERY_STRING="",REQUEST_METHOD=method,CONTENT_LENGTH=str(len(body)),HTTP_COOKIE="desk="+cookie,HTTP_X_CSRFTOKEN=token if token is not None else csrf,CONTENT_TYPE="application/json" if api else "application/x-www-form-urlencoded",REMOTE_ADDR=peer,HTTP_X_FORWARDED_FOR="203.0.113.99",HTTP_SEC_FETCH_MODE=mode)
            env["wsgi.url_scheme"]="https"
            env["wsgi.input"]=io.BytesIO(body);result=[]
            raw=b"".join(desk.application(env,lambda s,h:result.append((int(s.split()[0]),dict(h)))))
            code,headers=result[0]
            assert code==status,(path,code,status,raw[:500])
            if "Set-Cookie" in headers:
                cookie=headers["Set-Cookie"].split(";")[0].split("=",1)[1]
            match=re.search(rb'name="csrf" value="([^"]+)"',raw)
            if match:csrf=match[1].decode()
            return raw,headers
        # Real WSGI static delivery, unauthenticated, no mocked browser route.
        css,headers=req("/static/iconos-individuales.css")
        assert headers["Content-Type"].startswith("text/css")
        names={"configuracion","incidencias","personalizar-menu","plantillas","programador","reportes","usuarios"}
        urls=set(re.findall(rb'url\("(/static/asit-icono-v3-[a-z-]+\.webp)"\)',css))
        assert urls=={("/static/asit-icono-v3-"+name+".webp").encode() for name in names},urls
        for url in sorted(urls):
            raw,headers=req(url.decode())
            assert headers["Content-Type"]=="image/webp" and raw[:4]==b"RIFF" and raw[8:12]==b"WEBP",url
            assert raw==(desk.ROOT/url.decode().lstrip("/")).read_bytes(),url
        print("7 iconos individuales servidos por WSGI: OK")
        req("/api/admin/usuarios",status=401)
        _,headers=req("/login")
        assert "HttpOnly" in headers["Set-Cookie"] and "Secure" in headers["Set-Cookie"] and "SameSite=Lax" in headers["Set-Cookie"]
        assert headers["Strict-Transport-Security"]=="max-age=31536000"
        assert "object-src 'none'" in headers["Content-Security-Policy"]
        # Production default: even an administrator logs in with password only.
        assert not sec.mfa_required(db,db.one("SELECT * FROM users WHERE id=1"))
        req("/login",dict(rfc="DEMO000101AAA",password="SoloPrueba12345"),status=303)
        assert db.one("SELECT uid FROM sessions WHERE token=?",desk.digest(cookie))["uid"]==1
        assert db.one("SELECT mfa FROM security_sessions WHERE token=?",desk.digest(cookie))["mfa"]==0
        req("/api/admin/usuarios")
        req("/seguridad")  # Load the newly issued session CSRF token.
        req("/salir",{},status=303)
        sec.set_mfa_policy(db,1,"enabled","Administrador")
        db.conn.commit()
        req("/login")
        req("/login",dict(rfc="DEMO000101AAA",password="SoloPrueba12345"),status=303)
        assert db.one("SELECT uid FROM sessions WHERE token=?",desk.digest(cookie))["uid"] is None
        req("/api/admin/usuarios",status=401)
        raw,_=req("/mfa")
        pending=db.one("SELECT * FROM security_pending WHERE token=?",desk.digest(cookie))
        seed=sec.unseal(pending["seed"])
        assert seed.encode() in raw and seed not in pending["seed"]
        req("/mfa",dict(code="000000"),token="bad",status=403)
        code=sec.totp(seed,int(time.time())//30)
        wrong="000000" if code!="000000" else "000001"
        while sec.matching_step(seed,wrong,int(time.time())) is not None:
            wrong=str((int(wrong)+1)%1000000).zfill(6)
        req("/mfa",dict(code=wrong))
        assert db.one("SELECT attempts FROM security_pending WHERE token=?",desk.digest(cookie))["attempts"]==1
        raw,_=req("/mfa",dict(code=code))
        assert b"Autenticaci" in raw
        recovery=re.findall(rb"[0-9a-f]{8}(?:-[0-9a-f]{8}){3}",raw)
        assert len(recovery)==8
        assert db.one("SELECT COUNT(*) AS n FROM security_recovery")["n"]==8
        assert all(desk.security.recovery_hash(x.decode())!=x.decode() for x in recovery)
        assert db.one("SELECT mfa FROM security_sessions WHERE token=?",desk.digest(cookie))["mfa"]==1
        req("/api/admin/usuarios")
        req("/seguridad")
        # Replayed TOTP is refused, even with a new password challenge.
        req("/salir",{},status=303)
        req("/login")
        req("/login",dict(rfc="DEMO000101AAA",password="SoloPrueba12345"),status=303)
        req("/mfa")
        req("/mfa",dict(code=code))
        assert db.one("SELECT attempts FROM security_pending WHERE token=?",desk.digest(cookie))["attempts"]==1
        req("/mfa",dict(code=recovery[0].decode()),status=303)
        assert db.one("SELECT COUNT(*) AS n FROM security_recovery")["n"]==7
        req("/seguridad")
        # Passive background requests do not extend administrative idle time.
        key=desk.digest(cookie)
        db.run("UPDATE security_sessions SET seen=? WHERE token=?",int(time.time())-890,key);db.conn.commit()
        req("/notificaciones/contador",mode="cors")
        assert db.one("SELECT seen FROM security_sessions WHERE token=?",key)["seen"]<=int(time.time())-889
        db.run("UPDATE security_sessions SET seen=? WHERE token=?",int(time.time())-901,key);db.conn.commit()
        req("/api/admin/usuarios",status=401)
        req("/login")
        req("/login",dict(rfc="DEMO000101AAA",password="SoloPrueba12345"),status=303)
        req("/mfa")
        req("/mfa",dict(code=recovery[0].decode()))
        assert db.one("SELECT attempts FROM security_pending WHERE token=?",desk.digest(cookie))["attempts"]==1
        req("/mfa",dict(code=recovery[1].decode()),status=303)
        req("/clave")
        req("/control-de-acceso/clave")
        req("/clave",dict(current="SoloPrueba12345",password="password12345678",confirm="password12345678"))
        req("/clave",dict(current="SoloPrueba12345",password="Una frase única y muy larga",confirm="Una frase única y muy larga"),status=303)
        assert db.one("SELECT password FROM users WHERE id=1")["password"].startswith("$argon2id$")
        req("/seguridad")
        # Reconfigure factor using a remaining recovery code. Previous seed stays
        # valid until the new TOTP is proven; other sessions and old codes then expire.
        old_cipher=db.one("SELECT seed FROM security_mfa WHERE uid=1")["seed"]
        req("/seguridad",dict(action="replace_mfa",password="Una frase única y muy larga",code=recovery[2].decode()),status=303)
        req("/mfa")
        pending=db.one("SELECT * FROM security_pending WHERE token=?",desk.digest(cookie))
        new_seed=sec.unseal(pending["seed"])
        assert new_seed!=seed
        assert db.one("SELECT seed FROM security_mfa WHERE uid=1")["seed"]==old_cipher
        raw,_=req("/mfa",dict(code=sec.totp(new_seed,int(time.time())//30)))
        new_codes=re.findall(rb"[0-9a-f]{8}(?:-[0-9a-f]{8}){3}",raw)
        assert len(new_codes)==8
        assert db.one("SELECT seed FROM security_mfa WHERE uid=1")["seed"]!=old_cipher
        assert not db.one("SELECT code_hash FROM security_recovery WHERE uid=1 AND code_hash=?",sec.recovery_hash(recovery[3].decode()))
        req("/seguridad")
        assert all(desk.iam_catalogs.effective(db,1,"Administrador").values())
        # Per-account policy requires administrator reauthentication and revokes sessions.
        admin_data=dict(nombre_completo="Administración",rfc="DEMO000101AAA",email="",rol="Administrador",departamento_id=None,proyectos_ids=[],permisos={},estatus_cuenta="activo",mfa_policy="disabled")
        req("/api/admin/usuarios/1",admin_data,api=True,method="PUT",status=403)
        assert sec.mfa_policy(db,1)=="enabled"
        admin_data.update(mfa_admin_password="Una frase única y muy larga",mfa_admin_code=new_codes[0].decode())
        raw,_=req("/api/admin/usuarios/1",admin_data,api=True,method="PUT")
        assert json.loads(raw)["relogin"] and sec.mfa_policy(db,1)=="disabled"
        assert not db.one("SELECT uid FROM security_mfa WHERE uid=1")
        req("/api/admin/usuarios",status=401)
        req("/login")
        req("/login",dict(rfc="DEMO000101AAA",password="Una frase única y muy larga"),status=303)
        req("/seguridad")
        assert db.one("SELECT mfa FROM security_sessions WHERE token=?",desk.digest(cookie))["mfa"]==0
        admin_data.update(mfa_policy="enabled",mfa_admin_code="")
        req("/api/admin/usuarios/1",admin_data,api=True,method="PUT")
        req("/api/admin/usuarios",status=401)
        req("/login")
        req("/login",dict(rfc="DEMO000101AAA",password="Una frase única y muy larga"),status=303)
        req("/mfa")
        pending=db.one("SELECT * FROM security_pending WHERE token=?",desk.digest(cookie))
        req("/mfa",dict(code=sec.totp(sec.unseal(pending["seed"]),int(time.time())//30)))
        assert db.one("SELECT mfa FROM security_sessions WHERE token=?",desk.digest(cookie))["mfa"]==1
        # Absolute lifetime is enforced independently of last activity.
        db.run("UPDATE security_sessions SET created=?,seen=? WHERE token=?",int(time.time())-28801,int(time.time()),desk.digest(cookie));db.conn.commit()
        req("/api/admin/usuarios",status=401)
        # Non-administrators need no factor; their idle threshold is 30 minutes.
        regular=db.one("INSERT INTO users(rfc,name,department,role,password,first_login) VALUES('TEST000101ABC','Prueba','Sistemas','Usuario',?,0) RETURNING id",desk.iam.hash_password("Una frase para el técnico"))["id"]
        db.conn.commit()
        req("/login")
        req("/login",dict(rfc="TEST000101ABC",password="Una frase para el técnico"),status=303)
        assert db.one("SELECT uid FROM sessions WHERE token=?",desk.digest(cookie))["uid"]==regular
        assert db.one("SELECT mfa FROM security_sessions WHERE token=?",desk.digest(cookie))["mfa"]==0
        req("/seguridad",status=403)
        db.run("UPDATE security_sessions SET seen=? WHERE token=?",int(time.time())-1801,desk.digest(cookie));db.conn.commit()
        req("/api/admin/usuarios",status=401)
        sec.set_mfa_policy(db,regular,"enabled","Usuario")
        db.conn.commit()
        req("/login")
        req("/login",dict(rfc="TEST000101ABC",password="Una frase para el técnico"),status=303)
        req("/mfa")
        pending=db.one("SELECT * FROM security_pending WHERE token=?",desk.digest(cookie))
        req("/mfa",dict(code=sec.totp(sec.unseal(pending["seed"]),int(time.time())//30)))
        assert db.one("SELECT mfa FROM security_sessions WHERE token=?",desk.digest(cookie))["mfa"]==1
        req("/api/admin/usuarios",status=403)
        req("/")  # Load the authenticated page and its CSRF token.
        req("/salir",{},status=303)
        # Unknown usernames are limited and forwarded spoofed source is ignored.
        db.run("DELETE FROM security_limits");db.conn.commit()
        req("/login")
        for _ in range(10):req("/login",dict(rfc="NOEXISTE",password="incorrecta"))
        req("/login",dict(rfc="NOEXISTE",password="incorrecta"),status=429)
        db.run("DELETE FROM security_limits");db.conn.commit()
        for _ in range(5):req("/login",dict(rfc="DEMO000101AAA",password="incorrecta"))
        assert db.one("SELECT locked_until FROM users WHERE id=1")["locked_until"]>int(time.time())
        req("/login",dict(rfc="DEMO000101AAA",password="Una frase única y muy larga"))
        assert not db.one("SELECT uid FROM sessions WHERE token=?",desk.digest(cookie))["uid"]
        assert db.one("SELECT id FROM security_events WHERE kind='inicio_sesion' AND outcome='limitado'")
        assert db.one("SELECT id FROM security_events WHERE kind='acceso_denegado'")
        assert not db.one("SELECT id FROM security_events WHERE source='203.0.113.99'")
        # Real anonymous report, contact metadata and private-code lookup.
        cookie="";csrf=""
        req("/reportar")
        raw,_=req("/reportar",dict(cliente="general",name="Cliente prueba",title="Reporte público CI",impact="Descripción",contact_email="cliente@example.test",contact_phone="5550101010",reference="NUR-1"))
        code=re.search(rb'id="pp-code" readonly value="([^"]+)"',raw).group(1).decode()
        item=db.one("SELECT id,impact FROM issues WHERE title=?","Reporte público CI")
        assert item and "cliente@example.test" in item["impact"] and "NUR-1" in item["impact"]
        assert db.one("SELECT email FROM users WHERE rfc='ASIT:PUBLICO'")["email"] in (None,"")
        cookie="";csrf=""
        req("/consultar")
        req("/consultar",dict(code="invalid"),status=404)
        req("/consultar",dict(code=code),status=303)
        assert db.one("SELECT issue FROM public_access WHERE session_token=?",desk.digest(cookie))["issue"]==item["id"]
        req("/seguimiento")
        db.conn.close()
        print("Security: optional per-account MFA, encrypted enrollment, replay, recovery, idle, CSRF, password policy, rate limit, audit and headers verified")
if __name__=="__main__":main()
