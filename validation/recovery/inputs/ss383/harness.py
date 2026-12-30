import json
import soupsieve as sv
from bs4 import BeautifulSoup

inputs = ['<div id="a"><p><span></span></p></div>', 'div:has(> p:has(> span))']
result = error = None
try:
    doc = BeautifulSoup(inputs[0], 'html5lib')
    custom = sv.CustomSelectors({':--nested': inputs[1]}, flags=sv.NOSTRICT)
    tags = sv.select(':--nested', doc, custom=custom)
    result = [tag.get('id') for tag in tags]
except Exception as exc:
    error = type(exc).__name__

case = dict(case_id='custom', input=inputs, result=result, exception_type=error, visible_state={})
print(json.dumps(dict(schema_version=1, cases=[case]), sort_keys=True))
