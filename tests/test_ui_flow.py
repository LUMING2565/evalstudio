from pathlib import Path
from streamlit.testing.v1 import AppTest

def test_public_create_and_run_task(monkeypatch):
    monkeypatch.setenv('EVALSTUDIO_MODE', 'public')
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'app.py'), default_timeout=90).run()
    app.sidebar.radio[0].set_value('评测任务').run()
    app.text_input[0].set_value('回归测试任务')
    app.multiselect[0].set_value([app.multiselect[0].options[0]])
    app.button[0].click().run()
    app.sidebar.radio[0].set_value('自动评测').run()
    app.selectbox[0].set_value(app.selectbox[0].options[0]).run()
    app.button[0].click().run(timeout=90)
    assert not app.exception
    assert 'completed' in app.selectbox[0].options[0]
