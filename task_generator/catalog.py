"""Canonical source structures. Dataset aliases do not add operation families."""
import re

BASE = {
    'Lift':('robosuite/Lift','F01'),
    'Stack':('robosuite/Stack','F04'),
    'PickPlace':('robosuite/PickPlace','F03'),
    'PickPlaceSingle':('robosuite/PickPlaceSingle','F03'),
    'PickPlaceCan':('robosuite/PickPlaceCan','F03'),
    'PickPlaceMilk':('robosuite/PickPlaceMilk','F03'),
    'PickPlaceBread':('robosuite/PickPlaceBread','F03'),
    'PickPlaceCereal':('robosuite/PickPlaceCereal','F03'),
    'NutAssembly':('robosuite/NutAssembly','F06'),
    'NutAssemblySquare':('robosuite/NutAssemblySquare','F06'),
    'NutAssemblyRound':('robosuite/NutAssemblyRound','F06'),
    'ToolHang':('robosuite/ToolHang','Mix'),
}
MIMICGEN = {
    'Stack':BASE['Stack'], 'Square':BASE['NutAssemblySquare'],
    'NutAssembly':BASE['NutAssembly'], 'PickPlace':BASE['PickPlace'],
    'StackThree':('mimicgen/StackThree','F04'),
    'Threading':('mimicgen/Threading','F07'),
    'ThreePieceAssembly':('mimicgen/ThreePieceAssembly','F06'),
    'Coffee':('mimicgen/Coffee','Mix'),
    'CoffeePreparation':('mimicgen/CoffeePreparation','Mix'),
    'HammerCleanup':('task-zoo/HammerPlace','Mix'),
    'MugCleanup':('mimicgen/MugCleanup','Mix'),
    'Kitchen':('task-zoo/Kitchen','Mix'),
}


def canonical_reference(source, task_name, *, robot='Panda', gripper='PandaGripper', use_latch=True):
    """Return source identity/variant, never a claim of runnable compatibility."""
    if robot != 'Panda' or gripper not in ('PandaGripper','default'):
        raise ValueError('only fixed single Panda with its ordinary gripper is supported')
    if type(use_latch) is not bool:
        raise ValueError('use_latch must be explicit boolean')
    original=task_name
    variant='source_default'
    if source == 'mimicgen':
        match=re.fullmatch(r'(.+)_([DO]\d+)',task_name)
        if match:
            task_name,variant=match.groups()
        record=MIMICGEN.get(task_name)
    elif source == 'robomimic':
        task_name={'lift':'Lift','Can':'PickPlaceCan','can':'PickPlaceCan',
                   'Square':'NutAssemblySquare','square':'NutAssemblySquare',
                   'Tool Hang':'ToolHang','tool_hang':'ToolHang','toolhang':'ToolHang'}.get(task_name,task_name)
        if task_name not in ('Lift','PickPlaceCan','NutAssemblySquare','ToolHang'):
            raise ValueError('not a selected standard robomimic Panda dataset task')
        record=BASE.get(task_name)
    elif source == 'robosuite':
        record=BASE.get(task_name)
    elif source == 'd4rl':
        record=('d4rl/Kitchen','Mix') if task_name in ('kitchen-complete-v0','kitchen-partial-v0','kitchen-mixed-v0') else None
        variant=task_name
    else:
        raise ValueError('unsupported reference source')
    if source in ('robosuite','robomimic') and task_name == 'Door':
        record=('robosuite/DoorWithLatch','Mix') if use_latch else ('robosuite/DoorWithoutLatch','F10')
        variant='use_latch='+str(use_latch).lower()
    if record is None:
        raise ValueError(f'unknown or excluded source task: {source}/{original}')
    return {'structure_id':record[0],'family':record[1],'variant':variant,
            'source':source,'source_task':original,'capability_status':'reference_only'}
