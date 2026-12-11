"""Shared, server-side routing policy for manual, mail and chat assignment."""
import iam_catalogs
from incident_merge import ACTIVE
from sla_catalog import normalized_area

def active_departments(db):
    result={}
    for row in db.rows("SELECT name FROM iam_departments WHERE active=1 AND deleted=0 ORDER BY id"):
        result.setdefault(normalized_area(row["name"]),row["name"])
    return result

def department_name(row, active):
    if row is None:
        return None
    if row["department_id"]:
        if not row["department_active"] or row["department_deleted"]:
            return None
        value=row["configured_department"]
    else:
        value=row["department"]
    return active.get(normalized_area(value or ""))

def actor_department(db,uid):
    row=db.one("""SELECT u.department,u.department_id,d.name AS configured_department,
        d.active AS department_active,d.deleted AS department_deleted
        FROM users u LEFT JOIN iam_departments d ON d.id=u.department_id WHERE u.id=?""",uid)
    return department_name(row,active_departments(db))

def candidates(db,project=None,actor=None):
    """Only active operational accounts with effective management and project membership."""
    args=[]
    sql="""SELECT u.id,u.name,u.role,u.department,u.department_id,d.name AS configured_department,
        d.active AS department_active,d.deleted AS department_deleted,m.project
        FROM members m JOIN users u ON u.id=m.uid JOIN iam_roles r ON r.name=u.role AND r.active=1
        LEFT JOIN iam_departments d ON d.id=u.department_id
        WHERE u.active=1 AND u.password<>'disabled' AND u.role NOT IN ('Administrador','Superusuario','Usuario')
        AND NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=m.project)"""
    if project is not None:
        sql+=" AND m.project=?"
        args.append(project)
    if actor is not None:
        sql+=" AND EXISTS(SELECT 1 FROM members a WHERE a.project=m.project AND a.uid=?)"
        args.append(actor)
    active=active_departments(db)
    rows=db.rows(sql+" ORDER BY u.name,u.id,m.project",*args)
    eligible=[(row,department_name(row,active)) for row in rows]
    permissions=iam_catalogs.effective_many(db,((row["id"],row["role"]) for row,area in eligible if area))
    result=[]
    for row,area in eligible:
        uid=row["id"]
        if area and permissions[uid].get("receive_assignment",False):
            result.append(dict(id=uid,name=row["name"],area=area,project=row["project"]))
    return result

def actor_role(db,uid):
    row=db.one("SELECT role FROM users WHERE id=?",uid)
    return row["role"] if row else ""

def global_operations(db,uid,admin=False):
    role=actor_role(db,uid)
    return bool(admin or role=="Supervisor" or (role and iam_catalogs.effective(db,uid,role).get("admin_global",False)))

def issue_scope(db,uid,admin=False,archived=False):
    """SQL predicate for alias i. Agents cannot bypass department via grants."""
    active="" if archived else ACTIVE+" AND "
    if global_operations(db,uid,admin):
        return active+"1=1",()
    membership=active+"EXISTS(SELECT 1 FROM members sm WHERE sm.project=i.project AND sm.uid=?)"
    if actor_role(db,uid)!="Agente":
        return membership,(uid,)
    own=actor_department(db,uid)
    if not own:
        return "1=0",()
    aliases=(own,"CAT","Atención a Clientes (CAT)") if normalized_area(own)=="cat" else (own,)
    match=" OR ".join("LOWER(TRIM(sc.area))=LOWER(?)" for _ in aliases)
    return membership+" AND EXISTS(SELECT 1 FROM issue_class sc WHERE sc.issue=i.id AND ("+match+"))",(uid,*aliases)

def can_view_issue(db,uid,admin,iid,archived=False):
    predicate,args=issue_scope(db,uid,admin,archived)
    return bool(db.one("SELECT i.id FROM issues i WHERE i.id=? AND "+predicate,iid,*args))

def authorized_areas(db,uid,admin):
    """Explicit directional delegation; project membership and operation permissions remain required."""
    active=active_departments(db)
    if global_operations(db,uid,admin):return active
    own=actor_department(db,uid)
    if not own:return {}
    result={normalized_area(own):own}
    if actor_role(db,uid)=="Agente":return result
    source=iam_catalogs.department_for_user(db,uid)
    actor=db.one("SELECT role FROM users WHERE id=?",uid)
    if not source or not actor or not iam_catalogs.effective(db,uid,actor["role"]).get("cross_area",False):return result
    for row in db.rows("""SELECT d.name FROM iam_department_delegations x
        JOIN iam_departments d ON d.id=x.target
        JOIN iam_departments s ON s.id=x.source
        WHERE x.source=? AND s.active=1 AND s.deleted=0 AND d.active=1 AND d.deleted=0""",source["id"]):
        key=normalized_area(row["name"])
        if key in active:result[key]=active[key]
    return result

def can_manage_area(db,uid,admin,area):
    if global_operations(db,uid,admin):return True
    return bool(area and normalized_area(area) in authorized_areas(db,uid,False))

def area_people(directory,area):
    target=normalized_area(area or "")
    return next((people for name,people in directory["users"].items()
                 if normalized_area(name)==target),[])


def is_classified(area,kind):
    return bool(str(area or "").strip() and str(kind or "").strip())

def initial_classifier(permissions):
    return bool(permissions.get("initial_classify",False))

def require_initial_classification(permissions,area,kind,notice):
    if not initial_classifier(permissions) and not is_classified(area,kind):
        raise notice("La incidencia está pendiente de clasificación por un supervisor o usuario autorizado.",403)
