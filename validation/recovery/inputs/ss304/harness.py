import json
import soupsieve as sv
from bs4 import BeautifulSoup

inputs = ['<div id="1"><a id="2"></a><b id="3"></b><c id="4"></c></div>', 'div > :has(~ b)']
result = error = None
try:
    doc = BeautifulSoup(inputs[0], 'html5lib')
    tags = sv.select(inputs[1], doc)
    result = [tag.get('id') for tag in tags]
except Exception as exc:
    error = type(exc).__name__

case = dict(case_id='later-sibling', input=inputs, result=result, exception_type=error, visible_state={})
print(json.dumps(dict(schema_version=1, cases=[case]), sort_keys=True))
