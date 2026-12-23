import json

from irw.logos import extract


def test_greenhouse_and_lever_take_the_logo_from_the_share_image():
    gh = '<meta property="og:image" content="https://s4-recruiting.cdn.greenhouse.io/external_greenhouse_job_boards/logos/400/142/700/original/HM.jpg?16&amp;v=2">'
    assert extract("greenhouse", gh) == "https://s4-recruiting.cdn.greenhouse.io/external_greenhouse_job_boards/logos/400/142/700/original/HM.jpg?16&v=2"
    assert extract("greenhouse", '<meta property="og:image" content="https://example.com/banner.png">') is None
    lv = '<meta content="https://lever-client-logos.s3.us-west-2.amazonaws.com/b77b-1.png" property="og:image">'
    assert extract("lever", lv) == "https://lever-client-logos.s3.us-west-2.amazonaws.com/b77b-1.png"


def test_json_sources():
    bamboo = json.dumps({"result": {"name": "Clopay", "logoUrl": "https://images7.bamboohr.com/694557/logos/cropped.jpg?v=38"}})
    assert extract("bamboohr", bamboo) == "https://images7.bamboohr.com/694557/logos/cropped.jpg?v=38"
    assert extract("workable", json.dumps({"logo": "https://workablehr.s3.amazonaws.com/uploads/account/logo/556154/logo"})).endswith("/logo")
    assert extract("workable", json.dumps({"logo": None})) is None
    assert extract("bamboohr", "<html>not json</html>") is None


def test_ashby_prefers_the_square_logo():
    page = '"logoWordmarkImageUrl":"https://app.ashbyhq.com/api/images/org-theme-wordmark/a/b","x":"https://app.ashbyhq.com/api/images/org-theme-logo/a/c"'
    assert extract("ashby", page) == "https://app.ashbyhq.com/api/images/org-theme-logo/a/c"


def test_the_job_board_systems_own_icon_is_never_used():
    assert extract("personio", '<link rel="icon" href="https://assets.cdn.personio.de/rebrand/favicon.svg">') is None
    assert extract("personio", '<img src="https://assets.cdn.personio.de/logos/311121/social/f1.png" alt="logo">') == "https://assets.cdn.personio.de/logos/311121/social/f1.png"
    assert extract("teamtailor", '<link rel="icon" href="https://teamtailor.com/favicon.ico">') is None
    assert extract("teamtailor", '<link rel="apple-touch-icon" href="https://images.teamtailor-cdn.com/images/s3/teamtailor-production/favicon_apple-v3/image_uploads/524e/x.png">').endswith("x.png")
    assert extract("recruitee", '<link href="https://careers.recruiteecdn.com/image/upload/w_100/production/images/BIMd/n.png" rel="icon">').endswith("n.png")
    assert extract("breezy", '<link rel="icon" href="https://app.breezy.hr/favicon.ico">') is None
    assert extract("pinpoint", '<link rel="icon" href="https://d2n5ied94mazop.cloudfront.net/packs/static/logos/favicon-47.png">') is None
    assert extract("rippling", "<html></html>") is None
