import json
import more_itertools as mi

inputs = [[0, 1, 2], 1, 1]
result = error = None
try:
    s = mi.seekable(inputs[0])
    s.seek(inputs[1])
    s.relative_seek(inputs[2])
    result = list(s)
except Exception as exc:
    error = type(exc).__name__

case = dict(case_id='seek', input=inputs, result=result, exception_type=error, visible_state={})
print(json.dumps(dict(schema_version=1, cases=[case]), sort_keys=True))
