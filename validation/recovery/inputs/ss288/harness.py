import json
import soupsieve as sv
from bs4 import BeautifulSoup

inputs = [3, 'example']
result = error = None
try:
    sv.ct.Namespaces({inputs[0]: inputs[1]})
except Exception as exc:
    error = type(exc).__name__

case = dict(case_id='namespace-key', input=inputs, result=result, exception_type=error, visible_state={})
print(json.dumps(dict(schema_version=1, cases=[case]), sort_keys=True))
