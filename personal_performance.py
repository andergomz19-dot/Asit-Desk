"""Personal dashboard aggregates; authenticated scope and Mexico City calendar."""
from datetime import datetime,time,timedelta
from collections import Counter
import bi

PERIODS=("today","7d","month")

def bounds(period,now):
    today=bi.day(now)
    start=today if period=="today" else today-timedelta(days=6) if period=="7d" else today.replace(day=1)
    return start,today,int(datetime.combine(start,time.min,bi.TZ).timestamp())

def aggregate(rows,events,uid,period,now,manage):
    start,today,lo=bounds(period,now)
    def valid(stamp):return stamp is not None and lo<=stamp<=now
    def bucket(stamp):
        d=datetime.fromtimestamp(stamp,bi.TZ)
        return d.hour if period=="today" else (d.date()-start).days
    labels=[f"{h:02d}:00" for h in range(24)] if period=="today" else [(start+timedelta(days=i)).strftime("%d/%m") for i in range((today-start).days+1)]
    resolved=[r for r in rows if r["state"] in bi.TERMINAL and r["resolver"]==uid and valid(r["resolved"])]
    pending=[r for r in rows if r["state"] not in bi.TERMINAL and r["assignee"]==uid]
    visible={r["id"]:r for r in rows}
    first={}
    if manage:
        for e in events:
            r=visible.get(e["issue"])
            if not r or not valid(e["stamp"]):continue
            # A requester following up on their own ticket is not a technician action.
            if e["reporter"]==uid and r["assignee"]!=uid and r["resolver"]!=uid:continue
            if e["body"].strip()=="Incidencia registrada.":continue
            first[e["issue"]]=min(e["stamp"],first.get(e["issue"],e["stamp"]))
    # Explicitly attributed resolutions count as attention even if performed
    # through an authorized supervisor or imported without an authored event.
    for r in resolved:first[r["id"]]=min(r["resolved"],first.get(r["id"],r["resolved"]))
    attended=Counter(bucket(ts) for ts in first.values())
    completions=Counter(bucket(r["resolved"]) for r in resolved)
    risk=Counter(r["tone"] for r in pending)
    # Closed tickets are measurable only when the historical completion and target exist.
    measured=[r for r in resolved if r.get("sla_due_at") is not None and r.get("sla_completed_at") is not None and r.get("area_assigned_at") is not None and r["tone"] in ("green","red")]
    ontime=sum(r["tone"]=="green" for r in measured)
    times=[r["resolved"]-r["created"] for r in resolved if r["created"] is not None and r["resolved"]>=r["created"]]
    return dict(period=period,from_date=start.isoformat(),to_date=today.isoformat(),attended=len(first),pending=len(pending),resolved=len(resolved),
        sla=dict(percent=bi.pct(ontime,len(measured)),met=ontime,late=len(measured)-ontime,unknown=len(resolved)-len(measured)),
        risk=dict(green=risk["green"],yellow=risk["yellow"],red=risk["red"],neutral=risk["neutral"]),
        mttr=dict(seconds=round(sum(times)/len(times)) if times else None,samples=len(times),unknown=len(resolved)-len(times)),
        trend=dict(labels=labels,attended=[attended[i] for i in range(len(labels))],resolved=[completions[i] for i in range(len(labels))]))

def snapshot(db,uid,admin,period,now,manage):
    _,_,lo=bounds(period,now)
    # Reuse the BI resolution dates, attribution, historical fallback and SLA rules.
    rows=bi.records(db,uid,admin,now)
    events=db.rows("""SELECT e.issue,e.stamp,e.body,i.reporter FROM events e
        JOIN issues i ON i.id=e.issue WHERE e.author=? AND e.stamp>=? AND e.stamp<=?
        ORDER BY e.stamp,e.id""",uid,lo,now) if manage else []
    return aggregate(rows,events,uid,period,now,manage)
