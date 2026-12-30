import json
import soupsieve as sv
from bs4 import BeautifulSoup

inputs = ['<p id="a" data-x="v"></p><p id="b"></p>', 'p[data-x="v"]']
result = error = None
try:
    doc = BeautifulSoup(inputs[0], 'html5lib')
    tags = sv.select(inputs[1], doc)
    result = [tag.get('id') for tag in tags]
except Exception as exc:
    error = type(exc).__name__

case = dict(case_id='attribute', input=inputs, result=result, exception_type=error, visible_state={})
print(json.dumps(dict(schema_version=1, cases=[case]), sort_keys=True))
