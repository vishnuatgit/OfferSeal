"""Hindi pages for students (beta)."""

from offerseal.web import hindi
from offerseal.web.app import CHECK_TITLES


def test_every_check_has_a_hindi_title():
    assert set(hindi.TITLES) == set(CHECK_TITLES)


def test_the_hindi_page_and_its_result(client):
    home = client.get("/hi").text
    assert '<html lang="hi">' in home and "ऑफ़र जाँचें" in home and 'name="lang" value="hi"' in home
    assert "हिंदी में देखें" in client.get("/").text
    page = client.post("/check", data={"text": "Pay Rs 999 registration fee today", "lang": "hi"}).text
    assert "गंभीर चेतावनी के संकेत मिले" in page and "फ़ीस या डिपॉज़िट की माँग" in page and "1930" in page
    assert 'href="/hi"' in page
    empty = client.post("/check", data={"text": "", "lang": "hi"})
    assert empty.status_code == 400 and '<html lang="hi">' in empty.text


def test_english_results_stay_english(client):
    page = client.post("/check", data={"text": "Pay Rs 999 registration fee today"}).text
    assert "हिंदी में सार" not in page and '<html lang="en-IN">' in page
