"""SLA lookup parity and bounded query checks without external systems."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import sla_catalog as sla
class DB:
    def __init__(self):self.calls=[]
    def rows(self,sql,*args):
        assert "WHERE issue IN (" in sql and len(args)<=400
        self.calls.append(args)
        return [dict(issue=i,area_assigned_at=100,sla_due_at=200,sla_completed_at=None,yellow_percent=35,kind="test") for i in args if i%2==0]
def main():
    db=DB()
    assert sla.snapshots(db,[])=={} and db.calls==[]
    issues=[dict(id=i,area="Sistemas",state="Nueva") for i in range(1,1002)]
    by_id=sla.snapshots(db,[i["id"] for i in issues]+[2])
    assert len(db.calls)==3 and sum(map(len,db.calls))==1001
    assert set(by_id)==set(range(2,1002,2))
    result=sla.clocks(db,issues,150,by_id)
    assert len(db.calls)==3 and len(result)==1001
    assert result[2]==sla.view_clock(by_id[2],"Sistemas","Nueva",150)
    assert result[1]==sla.view_clock({},"Sistemas","Nueva",150)
    assert sla.clocks(db,issues,150)==result
    assert len(db.calls)==6
    print("SLA_BATCH_OK")
if __name__=="__main__":main()
