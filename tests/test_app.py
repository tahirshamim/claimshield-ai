from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from claimshield.ui import SAFETY_BANNER

ROOT = Path(__file__).resolve().parent.parent
PAGES = sorted(p.name for p in (ROOT / "pages").glob("*.py"))


def open_app() -> AppTest:
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()


def banners(app: AppTest) -> int:
    return sum(SAFETY_BANNER in m.value for m in app.markdown)


def test_home_shows_title_and_one_banner():
    app = open_app()
    assert not app.exception
    assert app.title[0].value == "ClaimShield"
    assert banners(app) == 1


@pytest.mark.parametrize("page", PAGES)
def test_every_page_shows_title_and_one_banner(page):
    app = open_app().switch_page(f"pages/{page}").run()
    assert not app.exception
    assert app.title[0].value == page[2:-3].replace("_", " ")
    assert banners(app) == 1
