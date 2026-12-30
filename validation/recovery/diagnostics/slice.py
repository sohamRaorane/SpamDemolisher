import json
from collections import deque
from more_itertools import SequenceView

cases = []
for key, value in [('string', 'abcdef'), ('range', range(6))]:
    result = error = None
    try:
        sliced = SequenceView(value)[1:3]
        items = list(sliced)
        if isinstance(sliced, str) and len(sliced) > 2:
            items = ["<overlong string>"]
        result = [type(sliced).__name__, items]
    except Exception as exc:
        error = type(exc).__name__
    cases.append(dict(case_id=key, input=[key, 1, 3], result=result,
                      exception_type=error, visible_state={}))
print(json.dumps(dict(schema_version=1, cases=cases), sort_keys=True))
