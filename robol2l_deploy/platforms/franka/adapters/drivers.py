"""Choose one robot library at process startup; no live backend switching."""
import math
from robol2l_deploy.common.errors import ApiError, ErrorCode

BACKENDS = ('panda_py', 'franky')


from robol2l_deploy.common.speed import resolve_speed_factor


def make_driver(backend, address, *, motion=None):
    settings=motion or {}
    if backend == 'panda_py':
        from robol2l_deploy.platforms.franka.adapters.panda import PandaDriver
        driver=PandaDriver(address)
    elif backend == 'franky':
        from robol2l_deploy.platforms.franka.adapters.franky import FrankyDriver
        driver=FrankyDriver(address)
    else:raise ValueError('unknown_robot_backend: '+str(backend))
    maximum=float(settings.get('max_speed_factor',1.))
    if not math.isfinite(maximum) or not 0<maximum<=1:raise ValueError('invalid_max_speed_factor')
    driver.speed_factor=resolve_speed_factor(settings.get('default_speed_factor',.05),maximum=maximum)
    driver.max_speed_factor=maximum
    return driver
