import json
import soupsieve
from bs4 import BeautifulSoup

probes = [
    ('inverse', '<div id="a"></div><div id="b" class="x"></div>', 'div[class!="x"]'),
]
cases = []
for key, markup, selector in probes:
    doc = BeautifulSoup(markup, 'html5lib')
    if key == 'namespace':
        doc = doc.svg.extract()
    result = error = None
    try:
        result = [tag.get('id') for tag in soupsieve.select(
            selector, doc, namespaces={'svg': 'http://www.w3.org/2000/svg'})]
    except Exception as exc:
        error = type(exc).__name__
    cases.append(dict(case_id=key, input=[markup, selector], result=result,
                      exception_type=error, visible_state={}))
print(json.dumps(dict(schema_version=1, cases=cases), sort_keys=True))
