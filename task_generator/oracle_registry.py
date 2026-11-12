"""One family Oracle protocol and strategy registry, without scene dispatch.

A registry entry is not native support. Executors must be installed explicitly,
produce nonempty measured phases/evidence, and remain subject to the runner's
independent source/physics/profile checks. Nothing here qualifies a family.
"""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
from dataclasses import dataclass,field
import math
from pathlib import Path
from typing import Any,Callable,Mapping

from task_proposer.contracts import FAMILIES,require


@dataclass
class OracleContext:
    config:dict
    profiles:Mapping[str,dict]
    bindings:Mapping[str,Any]
    semantic_parts:Mapping[str,dict]=field(default_factory=dict)
    provenance:Mapping[str,Any]=field(default_factory=dict)
    entry:Any=None
    measurements:Mapping[str,dict]=field(default_factory=dict)
    evidence:Mapping[str,list]=field(default_factory=dict)

    @property
    def family(self):return self.config['definition']['family']


@dataclass(frozen=True)
class OracleSupport:
    supported:bool
    reason:str


@dataclass(frozen=True)
class PhaseObservation:
    name:str
    steps:int
    start_time:float
    end_time:float
    status:str

    def validate(self):
        require(isinstance(self.name,str) and self.name,'nonempty actual phase name required')
        require(self.status in ('pass','fail','unknown'),'invalid phase status')
        require(type(self.steps) is int and self.steps>=0,'actual nonnegative phase count required')
        require(all(type(t) in (int,float) and math.isfinite(t) for t in (self.start_time,self.end_time)) and self.end_time>=self.start_time,'finite ordered native phase times required')
        if self.status=='pass':require(self.steps>0 and self.end_time>self.start_time,'nonempty positive-time measured phase required for pass')
        return self


@dataclass(frozen=True)
class OracleObservation:
    status:str
    reason:str
    phases:list=field(default_factory=list)
    evidence_refs:list=field(default_factory=list)
    facts:dict=field(default_factory=dict)
    scope:str='private_family_oracle_observations_not_environment_qualification'
    qualified:bool=field(default=False,init=False)
    profile_enabled:bool=field(default=False,init=False)

    def validate(self,required_phases=(),required_facts=()):
        require(self.status in ('pass','fail','unknown') and isinstance(self.reason,str) and self.reason,'explicit Oracle status/reason required')
        require(isinstance(self.scope,str) and self.scope,'explicit Oracle observation scope required')
        for phase in self.phases:
            require(isinstance(phase,PhaseObservation),'typed native phase observation required');phase.validate()
        for ref in self.evidence_refs:
            require(isinstance(ref,dict) and isinstance(ref.get('path'),str) and Path(ref['path']).is_absolute() and isinstance(ref.get('sha256'),str) and len(ref['sha256'])==64 and all(c in '0123456789abcdef' for c in ref['sha256']),'exact artifact evidence reference required')
        if self.status=='pass':
            require(self.phases and self.evidence_refs,'nonempty measured phases and evidence required for Oracle pass')
            require(all(phase.status=='pass' for phase in self.phases),'failed/unknown normal phase cannot yield Oracle pass')
            require(set(required_phases)<={phase.name for phase in self.phases},'required manipulation phase missing')
            require(all(self.facts.get(key) is True for key in required_facts),'required measured family fact missing')
        return self


RELATIONS={'F01':'lifted_held','F02':'on_released','F03':'inside_released','F04':'stack_stable','F05':'pushed_to_region'}
FACTS={'F01':('terminal_goal','grasp_contact'),'F02':('terminal_goal','released','support'),'F03':('terminal_goal','released','containment'),'F04':('terminal_goal','released','stable_support'),'F05':('terminal_goal','non_grasp_push','support_process')}


@dataclass(frozen=True)
class StrategyOracleAdapter:
    family_ids:tuple
    strategy:str
    required_phases:tuple
    executor:Callable|None=None
    version:str='unified_oracle_adapter_v1'

    def preflight(self,context):
        if self.executor is None:return OracleSupport(False,'source-grounded '+self.strategy+' executor is not installed')
        if context.family not in self.family_ids:return OracleSupport(False,'family does not belong to this strategy')
        conditions=context.config.get('definition',{}).get('goal',{}).get('conditions',[])
        if not conditions:return OracleSupport(False,'nonempty source-bound goal conditions are required')
        for condition in conditions:
            subject=condition.get('subject','').split('.')[0];target=(condition.get('target') or '').split('.')[0]
            profile=condition_profile(context.profiles,condition) if condition.get('profile_ref') in context.profiles else None
            if condition.get('predicate')!=RELATIONS.get(context.family) or subject not in context.bindings or not profile or not profile.get('source_refs'):
                return OracleSupport(False,'goal predicate/entity/profile source binding missing')
            if target and target not in context.bindings:return OracleSupport(False,'actual target binding missing')
            if context.family in ('F02','F03') and not context.semantic_parts.get(subject,{}).get('grasp_surface'):
                return OracleSupport(False,'locked source grasp_surface semantic part missing')
            if context.family=='F02' and not context.semantic_parts.get(target,{}).get('support_surface'):
                return OracleSupport(False,'locked source support_surface semantic part missing')
            if context.family=='F03' and (not context.semantic_parts.get(target,{}).get('contain_region') or not profile.get('geometry_certificate') or len(profile.get('cavity_lower_m',[]))!=3 or len(profile.get('cavity_upper_m',[]))!=3):
                return OracleSupport(False,'source cavity certificate/contain_region missing; site or outer AABB is insufficient')
        return OracleSupport(True,'executor and source-role preflight available; native measurements still required')

    def measure(self,context,primitives,heartbeat):
        support=self.preflight(context)
        if not support.supported:return OracleObservation('unknown',support.reason)
        measured=self.executor(context,primitives,heartbeat)
        require(isinstance(measured,OracleObservation),'executor must return typed measured Oracle observations')
        return measured.validate(self.required_phases,FACTS[context.family])


class OracleRegistry:
    def __init__(self):self._families={}

    def register(self,adapter):
        require(isinstance(adapter,StrategyOracleAdapter) and adapter.family_ids and adapter.strategy and adapter.version,'explicit Oracle adapter protocol required')
        require(len(set(adapter.family_ids))==len(adapter.family_ids) and set(adapter.family_ids)<=FAMILIES,'invalid Oracle adapter family IDs')
        require(not set(adapter.family_ids)&set(self._families),'duplicate Oracle family registration')
        for family in adapter.family_ids:self._families[family]=adapter
        return adapter

    def resolve(self,family):
        return self._families.get(family,StrategyOracleAdapter((family,),'unsupported_source_strategy',()))

    def plan(self,context):
        """Freeze necessary checks for every condition; no expert rollout gate."""
        from .oracle_checks import CheckSpec, CHECKERS, MissingChecker
        kinds={'F01':('grasp','key_poses','local_path','object_sweep'),
               'F02':('grasp','support','key_poses','local_path','object_sweep','short_stability'),
               'F03':('grasp','cavity','key_poses','local_path','object_sweep'),
               'F04':('grasp','support','key_poses','local_path','object_sweep','short_stability'),
               'F05':('push','key_poses','local_path','object_sweep','push_process'),
               'F06':('grasp','fit','key_poses','local_path','object_sweep'),
               'F07':('grasp','thread','key_poses','local_path','object_sweep'),
               'F08':('grasp','hang','key_poses','local_path','object_sweep','short_stability'),
               'F09':('joint','key_poses','mechanism_sweep'),
               'F10':('joint','key_poses','mechanism_sweep'),
               'F11a':('joint','key_poses','mechanism_sweep'),
               'F11b':('joint','key_poses','mechanism_sweep')}
        from runtime_plugins.tg_generated_env.composition import condition_family
        conditions=context.config['definition']['goal']['conditions'];require(conditions,'nonempty goal required')
        ids=[c['id'] for c in conditions];require(len(set(ids))==len(ids),'duplicate goal condition')
        profile=context.config.get('verification_profile','unbound:verification')
        plan=[]
        for c in conditions:
            require(c['profile_ref'] in context.profiles,'missing source goal profile')
            p=condition_profile(context.profiles,c)
            family=condition_family(c,context.profiles)
            require(family in kinds,'unrecognized source mechanism or predicate')
            require(context.family=='Mix' or family==context.family,'goal family mismatch')
            for kind in kinds[family]:
                if kind not in CHECKERS:raise MissingChecker('global required checker implementation missing: '+kind)
                plan.append(CheckSpec('oracle.'+c['id']+'.'+kind,kind,c['id'],profile))
        # The same kind is present for one or many goals. Adding another
        # instance therefore does not change the calibrated check-kind schema;
        # exact condition coverage and shared-stage evidence still expand.
        if 'shared_scene' not in CHECKERS:raise MissingChecker('global required checker implementation missing: shared_scene')
        plan.append(CheckSpec('oracle.shared_scene','shared_scene',None,profile))
        return tuple(plan)

    def measure(self,context,primitives,heartbeat):
        require(callable(heartbeat),'Oracle heartbeat callback required');heartbeat()
        return self.resolve(context.family).measure(context,primitives,heartbeat)


def create_registry(executors=None):
    """One shared executor per strategy; unavailable strategies stay unknown."""
    executors={} if executors is None else executors
    registry=OracleRegistry()
    registry.register(StrategyOracleAdapter(('F01',),'pick_lift',('approach','grasp','lift','hold'),executors.get('pick_lift')))
    registry.register(StrategyOracleAdapter(('F02','F03','F04'),'pick_carry_release',('approach','grasp','carry','release','retreat','hold'),executors.get('pick_carry_release')))
    registry.register(StrategyOracleAdapter(('F05',),'planar_push',('approach','push','disengage','hold'),executors.get('planar_push')))
    return registry
