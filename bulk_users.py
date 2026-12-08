"""Importación validada de usuarios. Solo se invoca tras el control IAM y CSRF."""
import base64
import binascii
import csv
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from urllib.parse import parse_qs

from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.workbook.defined_name import DefinedName

HEADERS=("nombre_completo*","rfc*","correo_electronico","departamento*","rol*","clientes_asignados","estatus_cuenta","modo_acceso")
KEYS=tuple(x.rstrip("*") for x in HEADERS)
MAX_BYTES=512*1024
MAX_ROWS=100
EXAMPLE_RFC="EJEM000101AAA"
ROLES={"administrador":"Administrador","supervisor":"Supervisor","coordinador":"Supervisor","supervisor / coordinador":"Supervisor","agente":"Agente","técnico":"Agente","tecnico":"Agente","agente / técnico especialista":"Agente","usuario":"Usuario"}

def catalogs(db):
    return (
        [dict(r) for r in db.rows("SELECT id,name FROM iam_departments WHERE active=1 ORDER BY name")],
        [r["name"] for r in db.rows("SELECT name FROM iam_roles WHERE active=1 ORDER BY name")],
        [dict(r) for r in db.rows("SELECT id,name FROM projects WHERE NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=projects.id) ORDER BY name")]
    )

def csv_bytes(rows):
    out=io.StringIO()
    writer=csv.writer(out)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig")

def sheet_rows(ws,rows):
    for values in rows:
        ws.append(values)
        for cell in ws[ws.max_row]:
            if isinstance(cell.value,str):
                cell.data_type="s"
    for cell in ws[1]:
        cell.font=Font(bold=True,color="FFFFFF")
        cell.fill=PatternFill("solid",fgColor="1B2A4A")
    ws.freeze_panes="A2"
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width=min(65,max(19,max(len(str(c.value or "")) for c in col)+3))

def workbook_bytes(wb):
    out=io.BytesIO()
    wb.save(out)
    return out.getvalue()

def layout(db,env,notice):
    fmt=parse_qs(env.get("QUERY_STRING","")).get("format",["xlsx"])[0]
    if fmt not in ("xlsx","csv"):
        raise notice("Formato no disponible.")
    departments,roles,projects=catalogs(db)
    sample=("EJEMPLO - sustituir esta fila",EXAMPLE_RFC,"",departments[0]["name"] if departments else "Sistemas","Agente",projects[0]["name"] if projects else "","activo","temporal")
    rows=[HEADERS,sample]
    if fmt=="csv":
        raw=csv_bytes(rows);mime="text/csv; charset=utf-8"
    else:
        wb=Workbook();ws=wb.active;ws.title="Carga_Usuarios"
        sheet_rows(ws,rows)
        cat=wb.create_sheet("Catálogos Válidos")
        values=[[x["name"] for x in departments],roles,[x["name"] for x in projects],["activo","temporal","baja"],["temporal"]]
        sheet_rows(cat,[("Departamentos","Roles","Clientes / Proyectos","Estatus","Modo de acceso")]+[tuple(v[i] if i<len(v) else "" for v in values) for i in range(max(map(len,values)))])
        for col,source,dest,vals in zip(("D","E","F","G","H"),("A","B","C","D","E"),("DepartamentosValidos","RolesValidos","ClientesValidos","EstadosValidos","ModosValidos"),values):
            if col=="F" or not vals:
                continue
            wb.defined_names.add(DefinedName(dest,attr_text="'Catálogos Válidos'!$"+source+"$2:$"+source+"$"+str(len(vals)+1)))
            rule=DataValidation(type="list",formula1="="+dest,allow_blank=col=="D",showErrorMessage=True)
            rule.error="Selecciona un valor del catálogo."
            ws.add_data_validation(rule);rule.add(col+"2:"+col+str(MAX_ROWS+2))
        raw=workbook_bytes(wb);mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return 200,[("Content-Type",mime),("Content-Disposition",'attachment; filename="Layout_Carga_Masiva_Usuarios_ASIT_DESK.'+fmt+'"')],raw

def parse(data,notice):
    encoded=data.get("file")
    filename=data.get("filename","")
    if not isinstance(filename,str) or not isinstance(encoded,str) or len(encoded)>MAX_BYTES*4//3+8:
        raise notice("Carga un archivo de hasta 512 KB.")
    try:
        raw=base64.b64decode(encoded,validate=True)
        if len(raw)>MAX_BYTES:
            raise ValueError()
        if filename.lower().endswith(".csv"):
            source=list(csv.reader(io.StringIO(raw.decode("utf-8-sig")),strict=True))
        elif filename.lower().endswith(".xlsx"):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                entries=archive.infolist()
                if len(entries)>200 or sum(z.file_size for z in entries)>20*1024*1024:
                    raise ValueError()
            wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
            try:
                ws=wb["Carga_Usuarios"] if "Carga_Usuarios" in wb.sheetnames else wb.active
                if (ws.max_row or 0)>1000 or (ws.max_column or 0)>50:
                    raise ValueError()
                source=[]
                for row in ws.iter_rows(max_col=8,max_row=ws.max_row or 1):
                    if any(c.data_type=="f" for c in row):
                        raise ValueError()
                    source.append([c.value for c in row])
            finally:
                wb.close()
        else:
            raise ValueError()
    except (ValueError,UnicodeError,binascii.Error,zipfile.BadZipFile,csv.Error,KeyError,TypeError,OSError,InvalidFileException):
        raise notice("Archivo inválido. Usa el layout .xlsx o CSV UTF-8 sin fórmulas en los campos de datos.")
    head=next((i for i,row in enumerate(source[:10]) if tuple(str(x or "").strip() for x in row[:8])==HEADERS),None)
    if head is None:
        raise notice("No se encontraron los ocho encabezados oficiales.")
    rows=[]
    for index,row in enumerate(source[head+1:],head+2):
        cells=[str(x).strip() if x is not None else "" for x in (list(row[:8])+[""]*8)[:8]]
        if not any(cells):
            continue
        if cells[1].upper()==EXAMPLE_RFC and cells[0].startswith("EJEMPLO"):
            continue
        if cells[1].upper()=="MESL910415AB2" and cells[0]=="Laura Patricia Méndez Soto" and cells[2] in ("laura.mendez@asitdesk.mx","laura.mendez@empresa.com"):
            continue
        rows.append(dict(zip(KEYS,cells),row=index))
        if len(rows)>MAX_ROWS:
            raise notice("Importa hasta 100 usuarios por archivo.")
    if not rows:
        raise notice("No hay filas de usuarios para importar.")
    return rows

def preview(db,rows,actor,notice):
    import iam
    departments,roles,projects=catalogs(db)
    deps={x["name"].casefold():x for x in departments}
    all_deps={r["normalized"]:r["active"] for r in db.rows("SELECT normalized,active FROM iam_departments")}
    by_name={x["name"].casefold():x for x in projects}
    by_rfc={r["rfc"]:dict(r) for r in db.rows("SELECT id,rfc,role,department_id,active,password FROM users")}
    counts=Counter(x["rfc"].upper() for x in rows)
    result=[]
    for item in rows:
        row=dict(item)
        row["rfc"]=row["rfc"].upper()
        import user_names
        row["nombre_completo"]=user_names.normalize(row["nombre_completo"])
        role=next((r for r in roles if r.casefold()==row["rol"].casefold()),ROLES.get(row["rol"].casefold(),""))
        dep=row["departamento"].casefold()
        clients=[x.strip() for x in row["clientes_asignados"].split(",") if x.strip()]
        status=row["estatus_cuenta"].lower() or "activo"
        mode=row["modo_acceso"].lower() or "temporal"
        errors=[];warnings=[]
        existing=by_rfc.get(row["rfc"])
        if not 0<len(row["nombre_completo"])<=200:
            errors.append("Nombre obligatorio (máximo 200).")
        if not iam.RFC.fullmatch(row["rfc"]):
            errors.append("RFC inválido.")
        if counts[row["rfc"]]>1:
            errors.append("RFC repetido en el archivo.")
        email=row["correo_electronico"]
        if email and (len(email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email)):
            errors.append("Correo inválido.")
        if role=="Administrador" and not dep:
            pass
        elif not 0<len(row["departamento"])<=100:
            errors.append("Departamento obligatorio.")
        elif dep not in deps:
            if dep in all_deps:
                errors.append("Departamento desactivado.")
            else:
                warnings.append("Se creará el departamento.")
        if role not in roles or role=="Superusuario":
            errors.append("Rol no disponible o protegido.")
        if existing and existing["role"]=="Superusuario":errors.append("Cuenta Superusuario protegida.")
        if any(x.casefold() not in by_name for x in clients):
            errors.append("Uno o más clientes no existen.")
        if status not in ("activo","temporal","baja"):
            errors.append("Estatus inválido.")
        if mode!="temporal":
            errors.append("El layout solo admite acceso temporal; usa el directorio para contraseñas manuales.")
        if existing:
            warnings.append("RFC existente: se omite o actualiza perfil de acceso, sin restablecer contraseña.")
            if existing["password"]=="disabled":
                errors.append("Cuenta interna reservada.")
            if existing["id"]==actor:
                errors.append("Tu propia cuenta no se modifica por importación masiva.")
        if role=="Administrador":
            warnings.append("Acceso global de administrador.")
        row.update(role=role,department_id=deps.get(dep,{}).get("id"),project_ids=sorted({by_name[x.casefold()]["id"] for x in clients if x.casefold() in by_name}),status=status,existing_id=existing["id"] if existing else None,errors=errors,warnings=warnings)
        result.append(row)
    summary=dict(total=len(result),ready=sum(not r["errors"] and not r["existing_id"] for r in result),warnings=sum(not r["errors"] and bool(r["warnings"]) for r in result),errors=sum(bool(r["errors"]) for r in result))
    fingerprint=hashlib.sha256(json.dumps(result,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return dict(rows=result,summary=summary,fingerprint=fingerprint)

def report(rows):
    # Todas las celdas de texto se guardan como texto; CSV neutraliza fórmulas.
    header=("nombre_completo","rfc","departamento","rol","clave_temporal")
    def safe(x):
        return "'"+x if isinstance(x,str) and x.startswith(("=","+","-","@","\t","\r")) else x
    wb=Workbook();ws=wb.active;ws.title="Accesos iniciales";sheet_rows(ws,[header,*rows])
    return dict(csv=base64.b64encode(csv_bytes([header,*[tuple(safe(x) for x in r) for r in rows]])).decode(),xlsx=base64.b64encode(workbook_bytes(wb)).decode())

def commit(db,env,data,actor,now,notice):
    import iam
    policy=data.get("duplicate_policy")
    if policy not in ("skip","update"):
        raise notice("Selecciona una política de duplicados.")
    validated=preview(db,parse(data,notice),actor,notice)
    if data.get("fingerprint")!=validated["fingerprint"]:
        raise notice("El archivo o los catálogos cambiaron. Previsualiza nuevamente.",409)
    rows=[r for r in validated["rows"] if not r["errors"] and (not r["existing_id"] or policy=="update")]
    if any(r["role"]=="Administrador" for r in rows) and data.get("confirm_admin") is not True:
        raise notice("Confirma expresamente los accesos globales de administrador.")
    created=updated=0;initial=[]
    for r in rows:
        dep={"id":None,"name":"","active":1} if r["role"]=="Administrador" and not r["departamento"] else iam.department(db,r["departamento"])
        if not dep["active"]:
            raise notice("El departamento dejó de estar activo.",409)
        if r["existing_id"]:
            old=iam.target(db,r["existing_id"],False,notice)
            iam.protect(db,old,actor,r["role"],bool(old["active"]),notice)
            db.run("UPDATE users SET department=?,department_id=?,role=? WHERE id=?",dep["name"],dep["id"],r["role"],old["id"])
            iam.assign(db,old["id"],set(r["project_ids"]))
            if old["role"]!=r["role"]:
                db.run("DELETE FROM sessions WHERE uid=?",old["id"])
            updated+=1
        else:
            hashed,first,raw=iam.credentials({"modo_password":"temporal"},notice)
            active=int(r["status"]!="baja")
            row=db.one("""INSERT INTO users(rfc,name,email,department,department_id,role,password,first_login,active,deactivated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(rfc) DO NOTHING RETURNING id""",r["rfc"],r["nombre_completo"],r["correo_electronico"],dep["name"],dep["id"],r["role"],hashed,first,active,None if active else now)
            if not row:
                raise notice("Un RFC cambió durante la carga. No se guardó el lote.",409)
            iam.assign(db,row["id"],set(r["project_ids"]))
            initial.append((r["nombre_completo"],r["rfc"],dep["name"],r["role"],raw))
            created+=1
    env["desk.action"]="Importación masiva: "+str(created)+" altas, "+str(updated)+" actualizaciones"
    return iam.reply(dict(ok=True,created=created,updated=updated,skipped=len(validated["rows"])-created-updated,reports=report(initial) if initial else {}))
