"""Shared, server-side routing policy for manual, mail and chat assignment."""
import iam_catalogs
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
        WHERE u.active=1 AND u.password<>'disabled' AND u.role NOT IN ('Administrador','Usuario')
        AND NOT EXISTS(SELECT 1 FROM archived_projects a WHERE a.project=m.project)"""
    if project is not None:
        sql+=" AND m.project=?"
        args.append(project)
    if actor is not None:
        sql+=" AND EXISTS(SELECT 1 FROM members a WHERE a.project=m.project AND a.uid=?)"
        args.append(actor)
    active=active_departments(db)
    permissions={}
    result=[]
    for row in db.rows(sql+" ORDER BY u.name,u.id,m.project",*args):
        uid=row["id"]
        if uid not in permissions:
            permissions[uid]=iam_catalogs.effective(db,uid,row["role"]).get("manage",False)
        area=department_name(row,active)
        if area and permissions[uid]:
            result.append(dict(id=uid,name=row["name"],area=area,project=row["project"]))
    return result

def can_manage_area(db,uid,admin,area):
    if admin:
        return True
    own=actor_department(db,uid)
    return bool(own and area and normalized_area(own)==normalized_area(area))

def area_people(directory,area):
    target=normalized_area(area or "")
    return next((people for name,people in directory["users"].items()
                 if normalized_area(name)==target),[])


def is_classified(area,kind):
    return bool(str(area or "").strip() and str(kind or "").strip())

def initial_classifier(role):
    # The administrator is the protected global exception; supervisors still need
    # their effective classification permission and authorized project/department.
    return role in ("Supervisor","Administrador")

def require_initial_classification(role,area,kind,notice):
    if not initial_classifier(role) and not is_classified(area,kind):
        raise notice("La incidencia está pendiente de clasificación por un supervisor.",403)
