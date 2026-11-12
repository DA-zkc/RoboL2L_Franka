"""Source numeric bounds. Null is an explicit open endpoint, never a value."""
import math
from .contracts import require


def validate_domain(domain):
    size=3 if domain['field'] in ('position_m','rpy_rad') else 1
    lower=domain['lower'];upper=domain['upper']
    require(len(lower)==len(upper)==size,'invalid hard parameter dimensions')
    open_endpoint=any(v is None for v in lower+upper)
    require(not open_endpoint or (domain['field']=='position_m' and bool(domain.get('open_bound_basis'))),'open endpoints require a source-backed position basis')
    require(all(v is None or (type(v) in (int,float) and math.isfinite(v)) for v in lower+upper),'nonfinite hard parameter bound')
    require(all(lo is None or hi is None or lo<=hi for lo,hi in zip(lower,upper)),'invalid hard parameter range')
    return domain


def contains(domain,values):
    validate_domain(domain)
    return len(values)==len(domain['lower']) and all(type(x) in (int,float) and math.isfinite(x) and (lo is None or lo<=x) and (hi is None or x<=hi) for x,lo,hi in zip(values,domain['lower'],domain['upper']))


def intersects(domains):
    for domain in domains:validate_domain(domain)
    return all(max((d['lower'][i] for d in domains if d['lower'][i] is not None),default=-math.inf)<=min((d['upper'][i] for d in domains if d['upper'][i] is not None),default=math.inf) for i in range(len(domains[0]['lower'])))
