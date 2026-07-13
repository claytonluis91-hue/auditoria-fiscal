import sys
import os
from unittest import mock
import importlib

os.environ["RTC_CLIENT_ID"] = "my_id"
os.environ["RTC_CLIENT_SECRET"] = "my_secret"

# Mock streamlit
class MockSessionState(dict):
    def __getattr__(self, name):
        return mock.MagicMock()

class MockStreamlit:
    def __init__(self):
        self.session_state = MockSessionState()
        self.sidebar = mock.MagicMock()
        self.secrets = {}
    def cache_data(self, *args, **kwargs):
        def decorator(func):
            return func
        return decorator
    def __getattr__(self, name):
        return mock.MagicMock()

mock_st = MockStreamlit()

with mock.patch.dict("sys.modules", {"streamlit": mock_st}):
    import motor
    importlib.reload(motor)
    
    # Patch token
    patcher = mock.patch("motor.obter_token_receita", return_value="dummy_token")
    patcher.start()
    
    # Mock requests.post so we don't hit the internet
    mock_post = mock.patch("requests.post")
    mock_post_instance = mock_post.start()
    
    # Configure mock response for calculation
    mock_resp = mock.MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "itens": [
            {
                "numero": 1,
                "cClassTrib": "200003",
                "tributacaoRegular": {"valorIbs": 0.1, "valorCbs": 0.9}
            }
        ]
    }
    mock_post_instance.return_value = mock_resp
    
    import asyncio
    loop = asyncio.new_event_loop()
    try:
        res = loop.run_until_complete(
            motor.simular_calculadora_rtc_lote([{"ncm": "10063021", "cfop": "5102", "valor": 10.0}])
        )
        status_str = res[0]["Status_API"]
        ascii_status = status_str.encode('ascii', errors='replace').decode('ascii')
        print("Status_API:", ascii_status)
        print("cClassTrib_API:", res[0]["cClassTrib_API"])
        print("requests.post call count:", mock_post_instance.call_count)
    finally:
        loop.close()
    mock_post.stop()
    patcher.stop()
