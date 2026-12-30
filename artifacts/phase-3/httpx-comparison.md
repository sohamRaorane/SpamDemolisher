# SpecOracle behavior comparison

**Status:** NO DIFFERENCE OBSERVED
**Base:** `e347fb5e93b91f7cf63a575f595f33db8d90fe20`
**Head:** `2710ee095137b83f1c81cd9d25d1b05e8f14f479`
**Image ID:** `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`
**Harness SHA-256:** `sha256:2482f61026b67676a476b8965cb09bba1b83448ae64301475220e47931e099cb`
**Seed:** 4002

## Execution

### Base

- Run 1: `PASS`, 31 cases, output `sha256:322b500d1f40c04614d95dbfeb2409f2da0e55cd41fa3aa3c71abd38fb3da894`
  - Import `httpx` from `httpx/__init__.py`
- Run 2: `PASS`, 31 cases, output `sha256:322b500d1f40c04614d95dbfeb2409f2da0e55cd41fa3aa3c71abd38fb3da894`
  - Import `httpx` from `httpx/__init__.py`

### Head

- Run 1: `PASS`, 31 cases, output `sha256:9fe70c0203c7b5f0157a35bd436355019b283fc4dafcef1192cb93a4ac16b8ce`
  - Import `httpx` from `httpx/__init__.py`
- Run 2: `PASS`, 31 cases, output `sha256:9fe70c0203c7b5f0157a35bd436355019b283fc4dafcef1192cb93a4ac16b8ce`
  - Import `httpx` from `httpx/__init__.py`

## Effective sandbox limits

- Timeout: 60.0 seconds
- CPUs: 0.5
- Memory: `2g`
- PIDs: 64
- Temporary filesystem: `64m`

## Case observations

- `aiter-bytes-chunk-size`

  <pre><code>base: {&quot;case_id&quot;:&quot;aiter-bytes-chunk-size&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;aiter-bytes&quot;,&quot;body_hex&quot;:&quot;616263646566&quot;,&quot;chunk_size&quot;:3,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;616263&quot;,&quot;646566&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;aiter-bytes-chunk-size&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;aiter-bytes&quot;,&quot;body_hex&quot;:&quot;616263646566&quot;,&quot;chunk_size&quot;:3,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;616263&quot;,&quot;646566&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `aiter-lines-newlines`

  <pre><code>base: {&quot;case_id&quot;:&quot;aiter-lines-newlines&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;aiter-lines&quot;,&quot;body_hex&quot;:&quot;6f6e650d0a74776f0b7468726565e280a8&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;one&quot;,&quot;two&quot;,&quot;three&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;aiter-lines-newlines&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;aiter-lines&quot;,&quot;body_hex&quot;:&quot;6f6e650d0a74776f0b7468726565e280a8&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;one&quot;,&quot;two&quot;,&quot;three&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `aiter-text-chunk-size`

  <pre><code>base: {&quot;case_id&quot;:&quot;aiter-text-chunk-size&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;aiter-text&quot;,&quot;body_hex&quot;:&quot;61e38388e38386&quot;,&quot;chunk_size&quot;:2,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;aト&quot;,&quot;テ&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;aiter-text-chunk-size&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;aiter-text&quot;,&quot;body_hex&quot;:&quot;61e38388e38386&quot;,&quot;chunk_size&quot;:2,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;aト&quot;,&quot;テ&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `aread-identity`

  <pre><code>base: {&quot;case_id&quot;:&quot;aread-identity&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;aread&quot;,&quot;body_hex&quot;:&quot;616263&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;616263&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;aread-identity&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;aread&quot;,&quot;body_hex&quot;:&quot;616263&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;616263&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `empty-body`

  <pre><code>base: {&quot;case_id&quot;:&quot;empty-body&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;&quot;,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;empty-body&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;&quot;,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `explicit-encoding-override`

  <pre><code>base: {&quot;case_id&quot;:&quot;explicit-encoding-override&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text-override&quot;,&quot;body_hex&quot;:&quot;636166e9&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;caf�&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;explicit-encoding-override&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text-override&quot;,&quot;body_hex&quot;:&quot;636166e9&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;caf�&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `gzip-content`

  <pre><code>base: {&quot;case_id&quot;:&quot;gzip-content&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;1f8b08000000000002034b494dce4f494d512849ad280100f48d4c0d0c000000&quot;,&quot;content_encoding&quot;:&quot;gzip&quot;,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;decoded text&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;gzip-content&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;1f8b08000000000002034b494dce4f494d512849ad280100f48d4c0d0c000000&quot;,&quot;content_encoding&quot;:&quot;gzip&quot;,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;decoded text&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `header-parameters`

  <pre><code>base: {&quot;case_id&quot;:&quot;header-parameters&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;3c703e68693c2f703e&quot;,&quot;content_type&quot;:&quot;text/html; boundary=abc; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/html; boundary=abc; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;&lt;p&gt;hi&lt;/p&gt;&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;header-parameters&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;3c703e68693c2f703e&quot;,&quot;content_type&quot;:&quot;text/html; boundary=abc; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/html; boundary=abc; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;&lt;p&gt;hi&lt;/p&gt;&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `invalid-gzip-request-context`

  <pre><code>base: {&quot;case_id&quot;:&quot;invalid-gzip-request-context&quot;,&quot;exception_type&quot;:&quot;DecodingError&quot;,&quot;input&quot;:{&quot;action&quot;:&quot;content&quot;,&quot;attach_request&quot;:true,&quot;body_hex&quot;:&quot;626164&quot;,&quot;content_encoding&quot;:&quot;gzip&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:null,&quot;value&quot;:null},&quot;visible_state&quot;:{&quot;is_closed&quot;:null,&quot;request_attached&quot;:true,&quot;status_code&quot;:null}}; head: {&quot;case_id&quot;:&quot;invalid-gzip-request-context&quot;,&quot;exception_type&quot;:&quot;DecodingError&quot;,&quot;input&quot;:{&quot;action&quot;:&quot;content&quot;,&quot;attach_request&quot;:true,&quot;body_hex&quot;:&quot;626164&quot;,&quot;content_encoding&quot;:&quot;gzip&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:null,&quot;value&quot;:null},&quot;visible_state&quot;:{&quot;is_closed&quot;:null,&quot;request_attached&quot;:true,&quot;status_code&quot;:null}}</code></pre>
- `iter-bytes-chunk-size`

  <pre><code>base: {&quot;case_id&quot;:&quot;iter-bytes-chunk-size&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;iter-bytes&quot;,&quot;body_hex&quot;:&quot;616263646566&quot;,&quot;chunk_size&quot;:3,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;616263&quot;,&quot;646566&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;iter-bytes-chunk-size&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;iter-bytes&quot;,&quot;body_hex&quot;:&quot;616263646566&quot;,&quot;chunk_size&quot;:3,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;616263&quot;,&quot;646566&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `iter-lines-newlines`

  <pre><code>base: {&quot;case_id&quot;:&quot;iter-lines-newlines&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;iter-lines&quot;,&quot;body_hex&quot;:&quot;6f6e650d0a74776f0b7468726565e280a8&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;one&quot;,&quot;two&quot;,&quot;three&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;iter-lines-newlines&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;iter-lines&quot;,&quot;body_hex&quot;:&quot;6f6e650d0a74776f0b7468726565e280a8&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;one&quot;,&quot;two&quot;,&quot;three&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `iter-text-chunk-size`

  <pre><code>base: {&quot;case_id&quot;:&quot;iter-text-chunk-size&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;iter-text&quot;,&quot;body_hex&quot;:&quot;61e38388e38386&quot;,&quot;chunk_size&quot;:2,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;aト&quot;,&quot;テ&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;iter-text-chunk-size&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;iter-text&quot;,&quot;body_hex&quot;:&quot;61e38388e38386&quot;,&quot;chunk_size&quot;:2,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:[&quot;aト&quot;,&quot;テ&quot;]},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `latin1-text`

  <pre><code>base: {&quot;case_id&quot;:&quot;latin1-text&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;636166e9&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;café&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;latin1-text&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;636166e9&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;café&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `mixed-case-content-type`

  <pre><code>base: {&quot;case_id&quot;:&quot;mixed-case-content-type&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6869&quot;,&quot;content_type&quot;:&quot;Text/Plain; Charset=UTF-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;Text/Plain; Charset=UTF-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;hi&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;mixed-case-content-type&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6869&quot;,&quot;content_type&quot;:&quot;Text/Plain; Charset=UTF-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;Text/Plain; Charset=UTF-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;hi&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `read-identity`

  <pre><code>base: {&quot;case_id&quot;:&quot;read-identity&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;read&quot;,&quot;body_hex&quot;:&quot;616263&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;616263&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;read-identity&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;read&quot;,&quot;body_hex&quot;:&quot;616263&quot;,&quot;content_type&quot;:&quot;text/plain&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;616263&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `replacement-decode`

  <pre><code>base: {&quot;case_id&quot;:&quot;replacement-decode&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;ff&quot;,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;�&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;replacement-decode&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;ff&quot;,&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;�&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-00-285c60c4`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-00-285c60c4&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;5b2b233e6b25287c446d5d2564453345245c735266712d40222b58&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;[+#&gt;k%(|Dm]%dE3E$\\sRfq-@\&quot;+X&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-00-285c60c4&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;5b2b233e6b25287c446d5d2564453345245c735266712d40222b58&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;[+#&gt;k%(|Dm]%dE3E$\\sRfq-@\&quot;+X&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-01-5c4c180d`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-01-5c4c180d&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6f3a21375329373b227d5c51405521435761565751236569733a7b7e6c24&quot;,&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;,&quot;encoding&quot;:&quot;ascii&quot;,&quot;value&quot;:&quot;o:!7S)7;\&quot;}\\Q@U!CWaVWQ#eis:{~l$&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-01-5c4c180d&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6f3a21375329373b227d5c51405521435761565751236569733a7b7e6c24&quot;,&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;,&quot;encoding&quot;:&quot;ascii&quot;,&quot;value&quot;:&quot;o:!7S)7;\&quot;}\\Q@U!CWaVWQ#eis:{~l$&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-02-c681d76e`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-02-c681d76e&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6647376d23484553747c403b&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;fG7m#HESt|@;&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-02-c681d76e&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6647376d23484553747c403b&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;fG7m#HESt|@;&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-03-abf91591`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-03-abf91591&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;213a325e4b38643a543a537d675830492e76387150244a29483a403b2424&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;!:2^K8d:T:S}gX0I.v8qP$J)H:@;$$&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-03-abf91591&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;213a325e4b38643a543a537d675830492e76387150244a29483a403b2424&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;!:2^K8d:T:S}gX0I.v8qP$J)H:@;$$&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-04-4a6a6894`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-04-4a6a6894&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6c3b6c3d36347a77495b2c315f6b396f607a33286941494d5e31&quot;,&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;,&quot;encoding&quot;:&quot;ascii&quot;,&quot;value&quot;:&quot;l;l=64zwI[,1_k9o`z3(iAIM^1&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-04-4a6a6894&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6c3b6c3d36347a77495b2c315f6b396f607a33286941494d5e31&quot;,&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;,&quot;encoding&quot;:&quot;ascii&quot;,&quot;value&quot;:&quot;l;l=64zwI[,1_k9o`z3(iAIM^1&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-05-00af09ac`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-05-00af09ac&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6a715e2c40452c7c&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;jq^,@E,|&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-05-00af09ac&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;6a715e2c40452c7c&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;jq^,@E,|&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-06-7ac03095`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-06-7ac03095&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;745c786c5436227366523f2743423d6c3d6c515e3c50374b3c&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;t\\xlT6\&quot;sfR?&#x27;CB=l=lQ^&lt;P7K&lt;&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-06-7ac03095&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;745c786c5436227366523f2743423d6c3d6c515e3c50374b3c&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;t\\xlT6\&quot;sfR?&#x27;CB=l=lQ^&lt;P7K&lt;&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-07-73a49ed7`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-07-73a49ed7&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;2128222569777d32302c652d573a45&quot;,&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;,&quot;encoding&quot;:&quot;ascii&quot;,&quot;value&quot;:&quot;!(\&quot;%iw}20,e-W:E&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-07-73a49ed7&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;2128222569777d32302c652d573a45&quot;,&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;,&quot;encoding&quot;:&quot;ascii&quot;,&quot;value&quot;:&quot;!(\&quot;%iw}20,e-W:E&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-08-c2181d8d`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-08-c2181d8d&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;7c2e4327416962&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;|.C&#x27;Aib&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-08-c2181d8d&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;7c2e4327416962&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;|.C&#x27;Aib&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-09-2e14df1e`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-09-2e14df1e&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;41667d513e332d543b716e63703f576073&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;Af}Q&gt;3-T;qncp?W`s&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-09-2e14df1e&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;41667d513e332d543b716e63703f576073&quot;,&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=iso-8859-1&quot;,&quot;encoding&quot;:&quot;iso-8859-1&quot;,&quot;value&quot;:&quot;Af}Q&gt;3-T;qncp?W`s&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-10-418b724a`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-10-418b724a&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;7e4d4d45406f485e25454b666e5f2a572460786570&quot;,&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;,&quot;encoding&quot;:&quot;ascii&quot;,&quot;value&quot;:&quot;~MME@oH^%EKfn_*W$`xep&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-10-418b724a&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;7e4d4d45406f485e25454b666e5f2a572460786570&quot;,&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=ascii&quot;,&quot;encoding&quot;:&quot;ascii&quot;,&quot;value&quot;:&quot;~MME@oH^%EKfn_*W$`xep&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `seeded-11-4380dc3d`

  <pre><code>base: {&quot;case_id&quot;:&quot;seeded-11-4380dc3d&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;55794c7b4844497121614c53&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;UyL{HDIq!aLS&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;seeded-11-4380dc3d&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;55794c7b4844497121614c53&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;UyL{HDIq!aLS&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `unknown-charset-fallback`

  <pre><code>base: {&quot;case_id&quot;:&quot;unknown-charset-fallback&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;68656c6c6f&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;hello&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;unknown-charset-fallback&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;68656c6c6f&quot;,&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;text/plain; charset=x-unknown&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;hello&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `utf8-json-explicit`

  <pre><code>base: {&quot;case_id&quot;:&quot;utf8-json-explicit&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;7b226f6b223a747275657d&quot;,&quot;content_type&quot;:&quot;application/json; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;application/json; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;{\&quot;ok\&quot;:true}&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;utf8-json-explicit&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;7b226f6b223a747275657d&quot;,&quot;content_type&quot;:&quot;application/json; charset=utf-8&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;application/json; charset=utf-8&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;{\&quot;ok\&quot;:true}&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>
- `utf8-json-no-charset`

  <pre><code>base: {&quot;case_id&quot;:&quot;utf8-json-no-charset&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;7b226f6b223a747275657d&quot;,&quot;content_type&quot;:&quot;application/json&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;application/json&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;{\&quot;ok\&quot;:true}&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}; head: {&quot;case_id&quot;:&quot;utf8-json-no-charset&quot;,&quot;exception_type&quot;:null,&quot;input&quot;:{&quot;action&quot;:&quot;text&quot;,&quot;body_hex&quot;:&quot;7b226f6b223a747275657d&quot;,&quot;content_type&quot;:&quot;application/json&quot;},&quot;result&quot;:{&quot;content_type&quot;:&quot;application/json&quot;,&quot;encoding&quot;:&quot;utf-8&quot;,&quot;value&quot;:&quot;{\&quot;ok\&quot;:true}&quot;},&quot;visible_state&quot;:{&quot;is_closed&quot;:true,&quot;request_attached&quot;:null,&quot;status_code&quot;:200}}</code></pre>

## Observed result

No difference observed for these inputs only.

## Changed Python lines

- Reached by the harness: 134
- Executable but not reached: 485
- No executable bytecode: 222

## Changed head lines not exercised

- `httpx/_decoders.py:234`
- `httpx/_decoders.py:235`
- `httpx/_decoders.py:239`
- `httpx/_decoders.py:240`
- `httpx/_decoders.py:243`
- `httpx/_decoders.py:244`
- `httpx/_decoders.py:245`
- `httpx/_decoders.py:246`
- `httpx/_decoders.py:248`
- `httpx/_decoders.py:249`
- `httpx/_decoders.py:251`
- `httpx/_decoders.py:252`
- `httpx/_decoders.py:253`
- `httpx/_decoders.py:254`
- `httpx/_decoders.py:255`
- `httpx/_decoders.py:257`
- `httpx/_decoders.py:258`
- `httpx/_decoders.py:259`
- `httpx/_decoders.py:260`
- `httpx/_decoders.py:261`
- `httpx/_decoders.py:262`
- `httpx/_decoders.py:263`
- `httpx/_decoders.py:264`
- `httpx/_decoders.py:265`
- `httpx/_decoders.py:266`
- `httpx/_decoders.py:267`
- `httpx/_decoders.py:268`
- `httpx/_decoders.py:269`
- `httpx/_decoders.py:273`
- `httpx/_decoders.py:275`
- `httpx/_decoders.py:278`
- `httpx/_decoders.py:279`
- `httpx/_decoders.py:280`
- `httpx/_decoders.py:281`
- `httpx/_decoders.py:284`
- `httpx/_decoders.py:285`
- `httpx/_decoders.py:286`
- `httpx/_decoders.py:287`
- `httpx/_decoders.py:288`
- `httpx/_decoders.py:289`
- `httpx/_decoders.py:308`
- `httpx/_decoders.py:309`
- `httpx/_decoders.py:310`
- `httpx/_decoders.py:317`
- `httpx/_decoders.py:318`
- `httpx/_decoders.py:319`
- `httpx/_decoders.py:322`
- `httpx/_decoders.py:323`
- `httpx/_decoders.py:324`
- `httpx/_decoders.py:325`
- `httpx/_decoders.py:326`
- `httpx/_decoders.py:327`
- `httpx/_decoders.py:328`
- `httpx/_decoders.py:329`
- `httpx/_decoders.py:330`
- `httpx/_decoders.py:331`
- `httpx/_decoders.py:332`
- `httpx/_decoders.py:333`
- `httpx/_decoders.py:334`
- `httpx/_decoders.py:350`
- `httpx/_decoders.py:413`
- `httpx/_decoders.py:414`
- `httpx/_decoders.py:419`
- `httpx/_decoders.py:428`
- `httpx/_exceptions.py:39`
- `httpx/_models.py:695`
- `httpx/_models.py:696`
- `httpx/_models.py:934`
- `httpx/_models.py:945`
- `httpx/_models.py:946`
- `httpx/_models.py:947`
- `httpx/_models.py:948`
- `httpx/_models.py:949`
- `httpx/_models.py:950`
- `httpx/_models.py:951`
- `httpx/_models.py:952`
- `httpx/_models.py:954`
- `httpx/_models.py:955`
- `httpx/_models.py:956`
- `httpx/_models.py:957`
- `httpx/_models.py:958`
- `httpx/_models.py:959`
- `httpx/_models.py:960`
- `httpx/_models.py:987`
- `httpx/_models.py:1001`
- `httpx/_models.py:1002`
- `httpx/_models.py:1003`
- `httpx/_models.py:1004`
- `httpx/_models.py:1005`
- `httpx/_models.py:1006`
- `httpx/_models.py:1008`
- `httpx/_models.py:1009`
- `httpx/_models.py:1010`
- `httpx/_models.py:1011`
- `httpx/_models.py:1012`
- `httpx/_models.py:1013`
- `httpx/_models.py:1014`
- `httpx/_models.py:1016`
- `httpx/_models.py:1017`
- `httpx/_models.py:1018`
- `httpx/_models.py:1019`
- `httpx/_models.py:1020`
- `httpx/_models.py:1021`
- `httpx/_models.py:1022`
- `httpx/_models.py:1024`
- `httpx/_models.py:1025`
- `httpx/_models.py:1043`
- `httpx/_models.py:1053`
- `httpx/_models.py:1080`
- `httpx/_models.py:1081`
- `httpx/_models.py:1082`
- `httpx/_models.py:1083`
- `httpx/_models.py:1084`
- `httpx/_models.py:1085`
- `httpx/_models.py:1087`
- `httpx/_models.py:1089`
- `httpx/_models.py:1090`
- `httpx/_models.py:1091`
- `httpx/_models.py:1092`
- `httpx/_models.py:1093`
- `httpx/_models.py:1095`
- `httpx/_models.py:1096`
- `httpx/_models.py:1118`
- `httpx/_models.py:1119`
- `httpx/_models.py:1120`
- `httpx/_models.py:1122`
- `httpx/_models.py:1138`
- `httpx/_models.py:1139`
- `httpx/_models.py:1140`
- `httpx/_models.py:1141`
- `httpx/_models.py:1142`
- `httpx/_models.py:1143`
- `httpx/_models.py:1145`
- `httpx/_models.py:1146`
- `httpx/_models.py:1147`
- `httpx/_models.py:1148`
- `httpx/_models.py:1149`
- `httpx/_models.py:1150`
- `httpx/_models.py:1151`
- `httpx/_models.py:1153`
- `httpx/_models.py:1154`
- `httpx/_models.py:1155`
- `httpx/_models.py:1156`
- `httpx/_models.py:1157`
- `httpx/_models.py:1158`
- `httpx/_models.py:1159`
- `httpx/_models.py:1161`
- `httpx/_models.py:1162`
- `httpx/_models.py:1182`
- `httpx/_models.py:1192`
- `httpx/_models.py:1221`
- `httpx/_models.py:1222`
- `httpx/_models.py:1223`
- `httpx/_models.py:1224`
- `httpx/_models.py:1225`
- `httpx/_models.py:1226`
- `httpx/_models.py:1228`
- `httpx/_models.py:1230`
- `httpx/_models.py:1231`
- `httpx/_models.py:1232`
- `httpx/_models.py:1233`
- `httpx/_models.py:1234`
- `httpx/_models.py:1236`
- `httpx/_models.py:1237`
- `tests/models/test_responses.py:1`
- `tests/models/test_responses.py:5`
- `tests/models/test_responses.py:11`
- `tests/models/test_responses.py:12`
- `tests/models/test_responses.py:13`
- `tests/models/test_responses.py:1048`
- `tests/models/test_responses.py:1049`
- `tests/models/test_responses.py:1050`
- `tests/models/test_responses.py:1060`
- `tests/models/test_responses.py:1061`
- `tests/models/test_responses.py:1062`
- `tests/models/test_responses.py:1063`
- `tests/models/test_responses.py:1064`
- `tests/models/test_responses.py:1065`
- `tests/models/test_responses.py:1066`
- `tests/models/test_responses.py:1068`
- `tests/models/test_responses.py:1070`
- `tests/models/test_responses.py:1071`
- `tests/models/test_responses.py:1073`
- `tests/models/test_responses.py:1075`
- `tests/models/test_responses.py:1076`
- `tests/models/test_responses.py:1077`
- `tests/models/test_responses.py:1078`
- `tests/models/test_responses.py:1081`
- `tests/models/test_responses.py:1082`
- `tests/models/test_responses.py:1083`
- `tests/models/test_responses.py:1084`
- `tests/models/test_responses.py:1087`
- `tests/models/test_responses.py:1088`
- `tests/models/test_responses.py:1089`
- `tests/models/test_responses.py:1101`
- `tests/models/test_responses.py:1102`
- `tests/models/test_responses.py:1103`
- `tests/models/test_responses.py:1104`
- `tests/models/test_responses.py:1105`
- `tests/models/test_responses.py:1106`
- `tests/models/test_responses.py:1107`
- `tests/models/test_responses.py:1110`
- `tests/models/test_responses.py:1113`
- `tests/models/test_responses.py:1114`
- `tests/models/test_responses.py:1115`
- `tests/models/test_responses.py:1116`
- `tests/models/test_responses.py:1117`
- `tests/models/test_responses.py:1118`
- `tests/models/test_responses.py:1119`
- `tests/models/test_responses.py:1120`
- `tests/models/test_responses.py:1121`
- `tests/models/test_responses.py:1124`
- `tests/models/test_responses.py:1125`
- `tests/models/test_responses.py:1126`
- `tests/models/test_responses.py:1127`
- `tests/models/test_responses.py:1128`
- `tests/models/test_responses.py:1129`
- `tests/models/test_responses.py:1130`
- `tests/models/test_responses.py:1132`
- `tests/models/test_responses.py:1134`
- `tests/models/test_responses.py:1135`
- `tests/models/test_responses.py:1137`
- `tests/models/test_responses.py:1139`
- `tests/models/test_responses.py:1140`
- `tests/models/test_responses.py:1141`
- `tests/models/test_responses.py:1142`
- `tests/models/test_responses.py:1144`
- `tests/models/test_responses.py:1145`
- `tests/models/test_responses.py:1146`
- `tests/models/test_responses.py:1147`
- `tests/models/test_responses.py:1150`
- `tests/models/test_responses.py:1151`
- `tests/models/test_responses.py:1152`
- `tests/models/test_responses.py:1153`
- `tests/models/test_responses.py:1156`
- `tests/models/test_responses.py:1157`
- `tests/models/test_responses.py:1158`
- `tests/models/test_responses.py:1159`
- `tests/models/test_responses.py:1160`
- `tests/models/test_responses.py:1162`
- `tests/models/test_responses.py:1164`
- `tests/models/test_responses.py:1165`
- `tests/models/test_responses.py:1167`
- `tests/models/test_responses.py:1169`
- `tests/models/test_responses.py:1170`
- `tests/models/test_responses.py:1171`
- `tests/models/test_responses.py:1173`
- `tests/models/test_responses.py:1174`
- `tests/models/test_responses.py:1175`
- `tests/models/test_responses.py:1176`
- `tests/models/test_responses.py:1177`
- `tests/models/test_responses.py:1178`
- `tests/models/test_responses.py:1180`
- `tests/models/test_responses.py:1181`
- `tests/models/test_responses.py:1182`
- `tests/models/test_responses.py:1183`
- `tests/models/test_responses.py:1184`
- `tests/models/test_responses.py:1187`
- `tests/models/test_responses.py:1188`
- `tests/models/test_responses.py:1189`
- `tests/models/test_responses.py:1190`
- `tests/models/test_responses.py:1191`
- `tests/models/test_responses.py:1192`
- `tests/models/test_responses.py:1193`
- `tests/models/test_responses.py:1194`
- `tests/models/test_responses.py:1196`
- `tests/models/test_responses.py:1197`
- `tests/models/test_responses.py:1199`
- `tests/models/test_responses.py:1200`
- `tests/models/test_responses.py:1201`
- `tests/models/test_responses.py:1202`
- `tests/models/test_responses.py:1204`
- `tests/models/test_responses.py:1205`
- `tests/models/test_responses.py:1210`
- `tests/models/test_responses.py:1213`
- `tests/models/test_responses.py:1214`
- `tests/models/test_responses.py:1215`
- `tests/models/test_responses.py:1216`
- `tests/models/test_responses.py:1217`
- `tests/models/test_responses.py:1218`
- `tests/models/test_responses.py:1220`
- `tests/models/test_responses.py:1221`
- `tests/models/test_responses.py:1222`
- `tests/models/test_responses.py:1223`
- `tests/models/test_responses.py:1224`
- `tests/models/test_responses.py:1225`
- `tests/models/test_responses.py:1227`
- `tests/models/test_responses.py:1228`
- `tests/models/test_responses.py:1230`
- `tests/models/test_responses.py:1231`
- `tests/models/test_responses.py:1234`
- `tests/models/test_responses.py:1235`
- `tests/models/test_responses.py:1236`
- `tests/models/test_responses.py:1237`
- `tests/models/test_responses.py:1238`
- `tests/models/test_responses.py:1239`
- `tests/models/test_responses.py:1241`
- `tests/models/test_responses.py:1243`
- `tests/models/test_responses.py:1244`
- `tests/models/test_responses.py:1246`
- `tests/models/test_responses.py:1248`
- `tests/models/test_responses.py:1249`
- `tests/models/test_responses.py:1251`
- `tests/models/test_responses.py:1252`
- `tests/models/test_responses.py:1254`
- `tests/models/test_responses.py:1255`
- `tests/models/test_responses.py:1256`
- `tests/models/test_responses.py:1257`
- `tests/models/test_responses.py:1259`
- `tests/models/test_responses.py:1260`
- `tests/models/test_responses.py:1262`
- `tests/models/test_responses.py:1263`
- `tests/models/test_responses.py:1264`
- `tests/models/test_responses.py:1266`
- `tests/models/test_responses.py:1267`
- `tests/models/test_responses.py:1268`
- `tests/models/test_responses.py:1269`
- `tests/models/test_responses.py:1271`
- `tests/models/test_responses.py:1272`
- `tests/models/test_responses.py:1273`
- `tests/models/test_responses.py:1274`
- `tests/models/test_responses.py:1276`
- `tests/models/test_responses.py:1277`
- `tests/models/test_responses.py:1278`
- `tests/models/test_responses.py:1280`
- `tests/models/test_responses.py:1281`
- `tests/models/test_responses.py:1282`
- `tests/models/test_responses.py:1283`
- `tests/models/test_responses.py:1284`
- `tests/models/test_responses.py:1285`
- `tests/models/test_responses.py:1286`
- `tests/models/test_responses.py:1288`
- `tests/models/test_responses.py:1289`
- `tests/models/test_responses.py:1290`
- `tests/models/test_responses.py:1291`
- `tests/models/test_responses.py:1292`
- `tests/models/test_responses.py:1293`
- `tests/models/test_responses.py:1296`
- `tests/models/test_responses.py:1297`
- `tests/models/test_responses.py:1298`
- `tests/models/test_responses.py:1299`
- `tests/models/test_responses.py:1300`
- `tests/models/test_responses.py:1302`
- `tests/models/test_responses.py:1303`
- `tests/models/test_responses.py:1305`
- `tests/models/test_responses.py:1306`
- `tests/models/test_responses.py:1307`
- `tests/models/test_responses.py:1309`
- `tests/models/test_responses.py:1310`
- `tests/models/test_responses.py:1311`
- `tests/models/test_responses.py:1313`
- `tests/models/test_responses.py:1314`
- `tests/models/test_responses.py:1316`
- `tests/models/test_responses.py:1317`
- `tests/models/test_responses.py:1318`
- `tests/models/test_responses.py:1320`
- `tests/models/test_responses.py:1321`
- `tests/models/test_responses.py:1322`
- `tests/models/test_responses.py:1324`
- `tests/models/test_responses.py:1326`
- `tests/models/test_responses.py:1327`
- `tests/models/test_responses.py:1328`
- `tests/models/test_responses.py:1329`
- `tests/models/test_responses.py:1330`
- `tests/models/test_responses.py:1332`
- `tests/models/test_responses.py:1333`
- `tests/models/test_responses.py:1334`
- `tests/models/test_responses.py:1336`
- `tests/models/test_responses.py:1338`
- `tests/models/test_responses.py:1339`
- `tests/models/test_responses.py:1340`
- `tests/models/test_responses.py:1341`
- `tests/models/test_responses.py:1342`
- `tests/models/test_responses.py:1344`
- `tests/models/test_responses.py:1345`
- `tests/models/test_responses.py:1346`
- `tests/models/test_responses.py:1348`
- `tests/models/test_responses.py:1349`
- `tests/models/test_responses.py:1351`
- `tests/models/test_responses.py:1352`
- `tests/models/test_responses.py:1353`
- `tests/models/test_responses.py:1355`
- `tests/models/test_responses.py:1356`
- `tests/models/test_responses.py:1357`
- `tests/models/test_responses.py:1359`
- `tests/models/test_responses.py:1360`
- `tests/models/test_responses.py:1362`
- `tests/models/test_responses.py:1363`
- `tests/models/test_responses.py:1365`
- `tests/models/test_responses.py:1366`
- `tests/models/test_responses.py:1367`
- `tests/models/test_responses.py:1377`
- `tests/models/test_responses.py:1378`
- `tests/models/test_responses.py:1379`
- `tests/models/test_responses.py:1380`
- `tests/models/test_responses.py:1381`
- `tests/models/test_responses.py:1382`
- `tests/models/test_responses.py:1383`
- `tests/models/test_responses.py:1385`
- `tests/models/test_responses.py:1386`
- `tests/models/test_responses.py:1387`
- `tests/models/test_responses.py:1388`
- `tests/models/test_responses.py:1389`
- `tests/models/test_responses.py:1390`
- `tests/models/test_responses.py:1392`
- `tests/models/test_responses.py:1393`
- `tests/models/test_responses.py:1395`
- `tests/models/test_responses.py:1396`
- `tests/test_decoders.py:12`
- `tests/test_decoders.py:359`
- `tests/test_decoders.py:360`
- `tests/test_decoders.py:361`
- `tests/test_decoders.py:363`
- `tests/test_decoders.py:364`
- `tests/test_decoders.py:365`
- `tests/test_decoders.py:366`
- `tests/test_decoders.py:368`
- `tests/test_decoders.py:369`
- `tests/test_decoders.py:370`
- `tests/test_decoders.py:371`
- `tests/test_decoders.py:372`
- `tests/test_decoders.py:373`
- `tests/test_decoders.py:374`
- `tests/test_decoders.py:375`
- `tests/test_decoders.py:376`
- `tests/test_decoders.py:379`
- `tests/test_decoders.py:380`
- `tests/test_decoders.py:381`
- `tests/test_decoders.py:383`
- `tests/test_decoders.py:384`
- `tests/test_decoders.py:385`
- `tests/test_decoders.py:386`
- `tests/test_decoders.py:388`
- `tests/test_decoders.py:389`
- `tests/test_decoders.py:390`
- `tests/test_decoders.py:391`
- `tests/test_decoders.py:392`
- `tests/test_decoders.py:393`
- `tests/test_decoders.py:394`
- `tests/test_decoders.py:395`
- `tests/test_decoders.py:396`
- `tests/test_decoders.py:399`
- `tests/test_decoders.py:400`
- `tests/test_decoders.py:401`
- `tests/test_decoders.py:403`
- `tests/test_decoders.py:404`
- `tests/test_decoders.py:405`
- `tests/test_decoders.py:407`
- `tests/test_decoders.py:408`
- `tests/test_decoders.py:409`
- `tests/test_decoders.py:410`
- `tests/test_decoders.py:413`
- `tests/test_decoders.py:414`
- `tests/test_decoders.py:415`
- `tests/test_decoders.py:416`
- `tests/test_decoders.py:418`
- `tests/test_decoders.py:419`
- `tests/test_decoders.py:422`
- `tests/test_decoders.py:423`
- `tests/test_decoders.py:424`
- `tests/test_decoders.py:425`
- `tests/test_decoders.py:427`
- `tests/test_decoders.py:428`
- `tests/test_exceptions.py:3`
- `tests/test_exceptions.py:10`
- `tests/test_exceptions.py:68`
- `tests/test_exceptions.py:69`
- `tests/test_exceptions.py:70`
- `tests/test_exceptions.py:71`
- `tests/test_exceptions.py:73`
- `tests/test_exceptions.py:74`
- `tests/test_exceptions.py:76`
- `tests/test_exceptions.py:77`
- `tests/test_exceptions.py:79`
- `tests/test_exceptions.py:80`
- `tests/test_exceptions.py:81`
- `tests/test_exceptions.py:83`
- `tests/test_exceptions.py:84`
- `tests/test_exceptions.py:86`
- `tests/test_exceptions.py:87`
- `tests/test_exceptions.py:88`
- `tests/test_exceptions.py:90`
- `tests/test_exceptions.py:92`
- `tests/test_exceptions.py:93`
- `tests/test_exceptions.py:94`

## Changed head lines without executable bytecode

- `httpx/_decoders.py:247`
- `httpx/_decoders.py:250`
- `httpx/_decoders.py:256`
- `httpx/_decoders.py:270`
- `httpx/_decoders.py:271`
- `httpx/_decoders.py:272`
- `httpx/_decoders.py:277`
- `httpx/_decoders.py:311`
- `httpx/_decoders.py:314`
- `httpx/_decoders.py:320`
- `httpx/_decoders.py:335`
- `httpx/_decoders.py:336`
- `httpx/_decoders.py:337`
- `httpx/_decoders.py:342`
- `httpx/_decoders.py:372`
- `httpx/_decoders.py:374`
- `httpx/_decoders.py:375`
- `httpx/_exceptions.py:40`
- `httpx/_exceptions.py:367`
- `httpx/_exceptions.py:370`
- `httpx/_exceptions.py:373`
- `httpx/_exceptions.py:375`
- `httpx/_exceptions.py:380`
- `httpx/_exceptions.py:384`
- `httpx/_exceptions.py:386`
- `httpx/_exceptions.py:387`
- `httpx/_exceptions.py:389`
- `httpx/_exceptions.py:390`
- `httpx/_models.py:56`
- `httpx/_models.py:59`
- `httpx/_models.py:60`
- `httpx/_models.py:61`
- `httpx/_models.py:62`
- `httpx/_models.py:63`
- `httpx/_models.py:64`
- `httpx/_models.py:65`
- `httpx/_models.py:66`
- `httpx/_models.py:67`
- `httpx/_models.py:68`
- `httpx/_models.py:69`
- `httpx/_models.py:70`
- `httpx/_models.py:71`
- `httpx/_models.py:72`
- `httpx/_models.py:73`
- `httpx/_models.py:74`
- `httpx/_models.py:75`
- `httpx/_models.py:78`
- `httpx/_models.py:79`
- `httpx/_models.py:80`
- `httpx/_models.py:81`
- `httpx/_models.py:82`
- `httpx/_models.py:83`
- `httpx/_models.py:84`
- `httpx/_models.py:85`
- `httpx/_models.py:87`
- `httpx/_models.py:88`
- `httpx/_models.py:124`
- `httpx/_models.py:130`
- `httpx/_models.py:694`
- `httpx/_models.py:924`
- `httpx/_models.py:933`
- `httpx/_models.py:941`
- `httpx/_models.py:942`
- `httpx/_models.py:944`
- `httpx/_models.py:953`
- `httpx/_models.py:961`
- `httpx/_models.py:962`
- `httpx/_models.py:971`
- `httpx/_models.py:977`
- `httpx/_models.py:986`
- `httpx/_models.py:1007`
- `httpx/_models.py:1015`
- `httpx/_models.py:1044`
- `httpx/_models.py:1086`
- `httpx/_models.py:1094`
- `httpx/_models.py:1121`
- `httpx/_models.py:1144`
- `httpx/_models.py:1152`
- `httpx/_models.py:1183`
- `httpx/_models.py:1227`
- `httpx/_models.py:1235`
- `httpx/_models.py:1265`
- `httpx/_models.py:1266`
- `tests/models/test_responses.py:1046`
- `tests/models/test_responses.py:1047`
- `tests/models/test_responses.py:1051`
- `tests/models/test_responses.py:1052`
- `tests/models/test_responses.py:1053`
- `tests/models/test_responses.py:1054`
- `tests/models/test_responses.py:1055`
- `tests/models/test_responses.py:1056`
- `tests/models/test_responses.py:1057`
- `tests/models/test_responses.py:1058`
- `tests/models/test_responses.py:1059`
- `tests/models/test_responses.py:1067`
- `tests/models/test_responses.py:1069`
- `tests/models/test_responses.py:1072`
- `tests/models/test_responses.py:1074`
- `tests/models/test_responses.py:1079`
- `tests/models/test_responses.py:1080`
- `tests/models/test_responses.py:1085`
- `tests/models/test_responses.py:1086`
- `tests/models/test_responses.py:1090`
- `tests/models/test_responses.py:1091`
- `tests/models/test_responses.py:1092`
- `tests/models/test_responses.py:1093`
- `tests/models/test_responses.py:1094`
- `tests/models/test_responses.py:1095`
- `tests/models/test_responses.py:1096`
- `tests/models/test_responses.py:1097`
- `tests/models/test_responses.py:1098`
- `tests/models/test_responses.py:1099`
- `tests/models/test_responses.py:1100`
- `tests/models/test_responses.py:1108`
- `tests/models/test_responses.py:1109`
- `tests/models/test_responses.py:1111`
- `tests/models/test_responses.py:1112`
- `tests/models/test_responses.py:1122`
- `tests/models/test_responses.py:1123`
- `tests/models/test_responses.py:1131`
- `tests/models/test_responses.py:1133`
- `tests/models/test_responses.py:1136`
- `tests/models/test_responses.py:1138`
- `tests/models/test_responses.py:1143`
- `tests/models/test_responses.py:1148`
- `tests/models/test_responses.py:1149`
- `tests/models/test_responses.py:1154`
- `tests/models/test_responses.py:1155`
- `tests/models/test_responses.py:1161`
- `tests/models/test_responses.py:1163`
- `tests/models/test_responses.py:1166`
- `tests/models/test_responses.py:1168`
- `tests/models/test_responses.py:1172`
- `tests/models/test_responses.py:1179`
- `tests/models/test_responses.py:1185`
- `tests/models/test_responses.py:1186`
- `tests/models/test_responses.py:1195`
- `tests/models/test_responses.py:1198`
- `tests/models/test_responses.py:1203`
- `tests/models/test_responses.py:1206`
- `tests/models/test_responses.py:1207`
- `tests/models/test_responses.py:1208`
- `tests/models/test_responses.py:1209`
- `tests/models/test_responses.py:1211`
- `tests/models/test_responses.py:1212`
- `tests/models/test_responses.py:1219`
- `tests/models/test_responses.py:1226`
- `tests/models/test_responses.py:1229`
- `tests/models/test_responses.py:1232`
- `tests/models/test_responses.py:1233`
- `tests/models/test_responses.py:1240`
- `tests/models/test_responses.py:1242`
- `tests/models/test_responses.py:1245`
- `tests/models/test_responses.py:1247`
- `tests/models/test_responses.py:1250`
- `tests/models/test_responses.py:1253`
- `tests/models/test_responses.py:1258`
- `tests/models/test_responses.py:1261`
- `tests/models/test_responses.py:1265`
- `tests/models/test_responses.py:1270`
- `tests/models/test_responses.py:1275`
- `tests/models/test_responses.py:1279`
- `tests/models/test_responses.py:1287`
- `tests/models/test_responses.py:1294`
- `tests/models/test_responses.py:1295`
- `tests/models/test_responses.py:1301`
- `tests/models/test_responses.py:1304`
- `tests/models/test_responses.py:1308`
- `tests/models/test_responses.py:1312`
- `tests/models/test_responses.py:1315`
- `tests/models/test_responses.py:1319`
- `tests/models/test_responses.py:1323`
- `tests/models/test_responses.py:1325`
- `tests/models/test_responses.py:1331`
- `tests/models/test_responses.py:1335`
- `tests/models/test_responses.py:1337`
- `tests/models/test_responses.py:1343`
- `tests/models/test_responses.py:1347`
- `tests/models/test_responses.py:1350`
- `tests/models/test_responses.py:1354`
- `tests/models/test_responses.py:1358`
- `tests/models/test_responses.py:1361`
- `tests/models/test_responses.py:1364`
- `tests/models/test_responses.py:1368`
- `tests/models/test_responses.py:1369`
- `tests/models/test_responses.py:1370`
- `tests/models/test_responses.py:1371`
- `tests/models/test_responses.py:1372`
- `tests/models/test_responses.py:1373`
- `tests/models/test_responses.py:1374`
- `tests/models/test_responses.py:1375`
- `tests/models/test_responses.py:1376`
- `tests/models/test_responses.py:1384`
- `tests/models/test_responses.py:1391`
- `tests/models/test_responses.py:1394`
- `tests/test_decoders.py:357`
- `tests/test_decoders.py:358`
- `tests/test_decoders.py:362`
- `tests/test_decoders.py:367`
- `tests/test_decoders.py:377`
- `tests/test_decoders.py:378`
- `tests/test_decoders.py:382`
- `tests/test_decoders.py:387`
- `tests/test_decoders.py:397`
- `tests/test_decoders.py:398`
- `tests/test_decoders.py:402`
- `tests/test_decoders.py:406`
- `tests/test_decoders.py:411`
- `tests/test_decoders.py:412`
- `tests/test_decoders.py:417`
- `tests/test_decoders.py:420`
- `tests/test_decoders.py:421`
- `tests/test_decoders.py:426`
- `tests/test_exceptions.py:66`
- `tests/test_exceptions.py:67`
- `tests/test_exceptions.py:72`
- `tests/test_exceptions.py:75`
- `tests/test_exceptions.py:78`
- `tests/test_exceptions.py:82`
- `tests/test_exceptions.py:85`
- `tests/test_exceptions.py:89`
- `tests/test_exceptions.py:91`

## Limitations

- The harness and evaluated project code share a process. Hostile project code could forge observations.
- A matching result reports no difference for the recorded inputs only; it does not establish behavioral equivalence.
- Line execution evidence does not account for import-time lines, subprocesses, or already-running threads.
- Reaching a line does not prove every statement on it ran or that a test checked the result.
