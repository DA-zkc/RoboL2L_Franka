"""Goal history is sampled explicitly; querying success never advances events."""
import copy
import math
from task_proposer.contracts import require, _goal


class GoalTracker:
    def __init__(self,goal):
        _goal(goal);self.goal=copy.deepcopy(goal);self.reset()

    def reset(self):
        self.values={c['id']:False for c in self.goal['conditions']}
        self.achieved={};self.frame=0;self.process_ok=None

    def observe(self,values,*,process_valid=None):
        require(set(values)==set(self.values) and all(type(v) is bool for v in values.values()),
                'goal sample requires all boolean condition values')
        require(process_valid is None or type(process_valid) is bool,'invalid process sample')
        self.frame+=1
        # Registered process monitors own irreversible violations. A valid
        # process can still be incomplete initially (e.g. no push contact yet).
        self.process_ok=process_valid
        if self.goal['mode']=='ordered_events':
            previous=set(self.achieved)
            for name,value in values.items():
                rising=value and not self.values[name]
                prerequisites={a for a,b in self.goal['order_edges'] if b==name}
                if rising and name not in previous and prerequisites<=previous:self.achieved[name]=self.frame
        else:
            for name,value in values.items():
                if value and name not in self.achieved:self.achieved[name]=self.frame
        self.values=dict(values)

    def query(self):
        mode=self.goal['mode']
        achieved=sorted(name for name,value in self.values.items() if value) if mode=='simultaneous_terminal' else sorted(self.achieved)
        edges=sorted([a,b] for a,b in self.goal['order_edges'] if a in self.achieved and b in self.achieved and self.achieved[a]<self.achieved[b])
        complete=len(achieved)==len(self.values)
        if self.goal['process_constraints']:complete=complete and self.process_ok is True
        return dict(success=complete,condition_values=dict(self.values),achieved_ids=achieved,
                    satisfied_edges=edges,checker_profile=self.goal['checker_profile'])


class PushMonitor:
    """A calibrated planar-pushing process cannot be satisfied by pick-and-place."""
    def __init__(self,*,support_height_m,max_lift_m):
        require(all(type(v) in (int,float) and math.isfinite(v) for v in (support_height_m,max_lift_m))
                and max_lift_m>=0,'finite calibrated pushing limits required')
        self.support_height_m=support_height_m;self.max_lift_m=max_lift_m;self.reset()

    def reset(self):self.seen=False;self.violated=False;self.contact_seen=False

    def observe(self,*,bottom_height_m,grasped,contact_push=False):
        require(type(grasped) is bool and type(bottom_height_m) in (int,float) and math.isfinite(bottom_height_m),
                'pushing requires measured finite height and grasp state')
        require(type(contact_push) is bool,'pushing contact must be measured boolean')
        self.seen=True
        self.contact_seen=self.contact_seen or (contact_push and not grasped)
        self.violated=self.violated or grasped or bottom_height_m-self.support_height_m>self.max_lift_m

    @property
    def valid(self):return self.seen and self.contact_seen and not self.violated
