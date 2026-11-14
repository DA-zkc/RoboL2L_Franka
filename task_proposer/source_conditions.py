"""Source condition identifiers are a closed set, not a prose instruction list."""
from .contracts import require


def source_condition_issue(task,structures):
    # Compositions use their stage/dependency contract, not a guessed union.
    if task.get('composition'):return None
    source=task['references'][0]['structure_id']
    if source not in structures:return None  # Existing binding validation rejects it.
    expected=set(structures[source]['initial_conditions'])
    actual=set(task['initialization']['required_initial_conditions'])
    if actual==expected:return None
    return dict(code='source_initial_conditions_mismatch',path='/initialization/required_initial_conditions',
                source_structure_id=source,expected=sorted(expected),actual=sorted(actual),
                added=sorted(actual-expected),missing=sorted(expected-actual))


def require_source_conditions(task,structure):
    require(source_condition_issue(task,{structure['structure_id']:structure}) is None,
            'changed source initial conditions')


def bind_condition_schema(schema,structures):
    definition=schema['$defs']['TaskDefinition']
    rules=[]
    for source in structures:
        values=sorted(set(source['initial_conditions']))
        condition=dict(type='array',items={'enum':values} if values else False,
                       minItems=len(values),maxItems=len(values),uniqueItems=True)
        rules.append({'if':{'not':{'required':['composition']},'properties':{
            'references':{'prefixItems':[{'properties':{'structure_id':{'const':source['structure_id']}}}]}}},
            'then':{'properties':{'initialization':{'properties':{'required_initial_conditions':condition}}}}})
    definition.setdefault('allOf',[]).extend(rules)
