# Handoff Report: API RTC Optimization Investigation

This report summarizes the read-only investigation conducted by the Explorer agent regarding the codebase, test execution, and API RTC integration.

---

## 1. Observation

* **Observation 1 (API Single-Item Limitation)**: In `motor.py`, lines 687-697, the payload for the calculation request is hardcoded to a single item dictionary inside the array:
  ```python
  "itens": [
      {
          "numero": 1,
          "ncm": str(ncm).replace('.', '').strip(),
          "cfop": str(cfop).replace('.', '').strip(),
          "quantidade": 1,
          "unidade": "UN",
          "cst": "000",
          "baseCalculo": float(valor) if pd.notna(valor) else 0.0
      }
  ]
  ```
  And lines 705-707 parse only the first item in the response list:
  ```python
  itens_resp = data.get("itens", [{}])
  if itens_resp:
      item_data = itens_resp[0]
  ```
* **Observation 2 (Sequential Call Loops)**: 
  * In Mode 1 (`app.py`, lines 205-232), the loop iterates over all rows and invokes the API synchronously:
    ```python
    for i, row in df.iterrows():
        # ...
        try:
            res_api = motor.simular_calculadora_rtc(...)
    ```
  * In Mode 4 (`app.py`, lines 846-860), a loop processes unique rows sequentially:
    ```python
    for i, (_, row) in enumerate(df_unicos.iterrows()):
        # ...
        resp = motor.simular_calculadora_rtc(...)
    ```
* **Observation 3 (Test Failures on Global Python Environment)**: Running the test suite globally failed with an environment import error:
  * **Command**: `python -m unittest discover -s tests -v`
  * **Error output**:
    ```text
    ImportError: Can't determine version for openpyxl
    ```
* **Observation 4 (Test Success on Local Virtual Environment)**: Running the test suite inside the local virtual environment succeeded:
  * **Command**: `.\.venv\Scripts\python -m unittest discover -s tests -v`
  * **Output**:
    ```text
    Ran 24 tests in 2.686s
    OK
    ```
* **Observation 5 (API Configuration & Security)**:
  * Official endpoints: `https://consumo.tributos.gov.br/api/oauth/token` (Basic Auth client credentials) and `https://consumo.tributos.gov.br/servico/calcular-tributos-consumo/api/v1/calculo` (Bearer Token).
  * Host check constraint in `motor.py` line 22: `HOSTS_API_RTC_PERMITIDOS = {"consumo.tributos.gov.br"}`.

---

## 2. Logic Chain

1. **API Batch Potential**: Since the payload field `itens` is a JSON array (Observation 1), the endpoint is theoretically capable of receiving and processing multiple items in a single HTTP request.
2. **Current Scaling Bottleneck**: Because the code only accepts single items and calls them in synchronous sequential loops (Observation 2), the application makes $N$ sequential HTTP requests (where $N$ is the number of rows or unique combinations). Given network roundtrip overhead (~200-500ms/request), processing large files requires several minutes, causing interface freezes, timeouts, and IP block risks.
3. **Environment Isolation**: The global Python interpreter lacks clean version mapping for the installed `openpyxl` library (Observation 3). Running unit tests via the virtual environment's executable (`.\.venv\Scripts\python`) utilizes correctly installed dependencies and yields 24 passing tests (Observation 4).
4. **Optimization Solution**: By introducing batch requests (grouping items in packages of 50-100), running concurrent requests for batches using async I/O, and caching the outcomes (both in session memory and in a local persistent SQLite cache database), the number of API calls will be minimized, and latencies will drop by orders of magnitude.

---

## 3. Caveats

* **Assumptions on API Capacity**: It is assumed that the official API of the Receita Federal has a rate limit or batch limit, but the exact limit is not documented in the project. The proposed default batch size of 50–100 items is a conservative estimate to prevent payload-size or processing-time timeouts on the server side.
* **Network Independence**: The investigations were conducted in a local CODE_ONLY workspace. The actual RFB API sandbox or production latency was not measured live due to network restrictions, but standard network latency models were applied.

---

## 4. Conclusion

The current sequential HTTP call structure poses a major threat to performance and stability when auditing large datasets. The Receita Federal API supports batch payloads in its schema, and the application should transition to:
1. **Batching**: Packaging multiple records in a single payload.
2. **Async HTTP Calls**: Executing batch requests in parallel using an async HTTP client (e.g. `httpx`).
3. **Multi-level Caching**: Employing session-state memory caching and a local SQLite cache database to minimize outbound network requests.

---

## 5. Verification Method

* Run the unit test suite inside the virtual environment:
  ```powershell
  .\.venv\Scripts\python -m unittest discover -s tests -v
  ```
  Ensure all 24 tests pass.
* Verification of code layout: Ensure no project code files or test files are placed in `.agents/`. All code changes must live in the root directory.

---

## 6. Remaining Work (Soft Handoff Steps)

For the Implementer Agent:
1. **Refactor `motor.py` calculation client**:
   * Add a new function `simular_calculadora_rtc_lote(itens_dados, url_api, municipio, uf)` supporting multiple items in the payload.
   * Parse the response list and map the results back to the original order.
2. **Introduce Async capabilities**:
   * Implement an async batch processor (using `httpx.AsyncClient` or similar) to call the batches concurrently.
   * Add a Semaphore parameter (e.g. max 5 concurrent requests) to throttle connections.
3. **Implement Cache mechanisms**:
   * Implement a session state dictionary cache in `app.py` or `motor.py`.
   * Create a local SQLite database file `rtc_cache.db` to serve as a persistent local cache for NCM classification responses. Write query and save methods to intercept calculations before requesting the RFB API.
4. **Integrate back to `app.py`**:
   * Refactor Mode 1 and Mode 4 in `app.py` to use the cached batch process instead of sequential loops.
