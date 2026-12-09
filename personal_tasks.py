"""Personal Kanban. Supervisors may manage active agents in their own department."""
import uuid
import routing_policy
import iam_catalogs
import superuser
import access_policy

STATES=("Nueva","En proceso","Terminada","Detenida")
COLORS=("yellow","blue","green","pink","purple","orange","red","gray")
def install(db,ident):
    db.run("""CREATE TABLE IF NOT EXISTS personal_tasks(
      id TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
      creator INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL,
      description TEXT NOT NULL, color TEXT NOT NULL, state TEXT NOT NULL,
      tags TEXT NOT NULL, due TEXT NOT NULL, created BIGINT NOT NULL, updated BIGINT NOT NULL)""")
    db.run("CREATE INDEX IF NOT EXISTS personal_tasks_owner_idx ON personal_tasks(owner,state,updated)")
def scope(db,uid,role):
    ids={uid}
    flags=iam_catalogs.effective(db,uid,role)
    if superuser.is_root(db,uid):
        return {uid}|{r["id"] for r in db.rows("SELECT id FROM users")}
    if flags.get("tasks_global"):
        return {uid}|{r["id"] for r in db.rows("SELECT id FROM users WHERE active=1 AND password<>'disabled'")}
    if flags.get("tasks_team"):
        area=routing_policy.actor_department(db,uid)
        if area:
            for u in db.rows("SELECT id,role FROM users WHERE active=1 AND password<>'disabled' AND role='Agente'"):
                if routing_policy.actor_department(db,u["id"])==area and iam_catalogs.effective(db,u["id"],u["role"]).get("tasks",False):
                    ids.add(u["id"])
    return ids
def assignable(db,uid,role):
    flags=iam_catalogs.effective(db,uid,role)
    if not flags.get("tasks_assign"):return {uid}
    allowed=scope(db,uid,role)
    return {uid}|{r["id"] for r in db.rows("SELECT id FROM users WHERE active=1 AND password<>'disabled'") if r["id"] in allowed}

def snapshot(db,uid,role):
    ids=sorted(scope(db,uid,role));marks=",".join("?" for _ in ids)
    people=[dict(r) for r in db.rows("SELECT id,name FROM users WHERE id IN ("+marks+") ORDER BY name",*ids)]
    tasks=[dict(r) for r in db.rows("SELECT t.*,u.name AS owner_name FROM personal_tasks t JOIN users u ON u.id=t.owner WHERE t.owner IN ("+marks+") ORDER BY t.updated DESC,t.id",*ids)]
    return dict(uid=uid,people=people,assignable=sorted(assignable(db,uid,role)),tasks=tasks,supervisor=len(ids)>1,permissions=iam_catalogs.effective(db,uid,role))
def mutate(db,uid,role,form,now,notice):
    ids=scope(db,uid,role);action=form.get("action");tid=form.get("id","")
    if not isinstance(tid,str) or len(tid)>36:raise notice("Identificador inválido.")
    existing=db.one("SELECT * FROM personal_tasks WHERE id=?",tid) if tid else None
    if action in ("update","move","delete"):
        if not existing or existing["owner"] not in ids:raise notice("Tarea no disponible.",404)
    flags=iam_catalogs.effective(db,uid,role)
    if action in ("update","move","delete"):
        access_policy.require(flags,"tasks_manage_team" if existing["owner"]!=uid else "tasks_delete" if action=="delete" else "tasks_edit",notice)
    if action=="create":access_policy.require(flags,"tasks_create",notice)
    if action=="delete":
        db.run("DELETE FROM personal_tasks WHERE id=?",tid)
    elif action=="move":
        state=form.get("state")
        if state not in STATES:raise notice("Estado inválido.")
        db.run("UPDATE personal_tasks SET state=?,updated=? WHERE id=?",state,now,tid)
    elif action in ("create","update"):
        def field(key,maxlen,default=""):
            v=form.get(key,default)
            if not isinstance(v,str) or len(v)>maxlen:raise notice("Revisa los campos de la tarea.")
            return v.strip()
        title=field("title",180);description=field("description",3000);tags=field("tags",180);due=field("due",10)
        state=field("state",20);color=field("color",20)
        if not title or state not in STATES or color not in COLORS:raise notice("Completa el nombre y las opciones válidas.")
        if due:
            from datetime import date
            try:date.fromisoformat(due)
            except ValueError:raise notice("Fecha inválida.")
        owner=form.get("owner",uid)
        if type(owner) is not int or owner not in ids:raise notice("No puedes asignar a ese usuario.",403)
        if (action=="create" and owner!=uid) or (action=="update" and owner!=existing["owner"]):
            access_policy.require(flags,"tasks_assign",notice)
            if owner not in assignable(db,uid,role):raise notice("Selecciona un usuario activo y autorizado.",403)
        if action=="create":
            db.run("INSERT INTO personal_tasks(id,owner,creator,title,description,color,state,tags,due,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)",str(uuid.uuid4()),owner,uid,title,description,color,state,tags,due,now,now)
        else:
            db.run("UPDATE personal_tasks SET owner=?,title=?,description=?,color=?,state=?,tags=?,due=?,updated=? WHERE id=?",owner,title,description,color,state,tags,due,now,tid)
    else:raise notice("Acción inválida.")
    return snapshot(db,uid,role)
