import json
import more_itertools as mi

inputs = ['adf', 'abcdefg']
result = error = None
try:
    result = mi.combination_with_replacement_index(*inputs)
except Exception as exc:
    error = type(exc).__name__

case = dict(case_id='combination', input=inputs, result=result, exception_type=error, visible_state={})
print(json.dumps(dict(schema_version=1, cases=[case]), sort_keys=True))
