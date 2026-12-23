from irw.us_states import ALL, description_states, location_states, us_states


def test_location_single_state():
    assert us_states("Remote, Dallas, Texas, United States") == ["TX"]
    assert us_states("Remote - Texas") == ["TX"]
    assert us_states("California (Remote)") == ["CA"]
    assert us_states("New York, NY, United States") == ["NY"]
    assert us_states("Washington, DC") == ["DC"]


def test_location_many_states():
    loc = ("Remote, Florida, United States; Remote, Pennsylvania, United States; Remote, Ohio, United States; "
           "Remote, Georgia, United States")
    assert us_states(loc) == ["FL", "GA", "OH", "PA"]


def test_location_us_wide_option_wins():
    assert us_states("New York, NY or Remote") is None
    assert us_states("New York, NY; Remote, US (Hub cities)") is None
    assert us_states("San Francisco, CA, New York, NY, Portland, OR, or Remote within Canada or United States") is None
    assert us_states("Remote US; Remote Canada; Chicago; San Francisco; Boston; New York") is None
    assert us_states("Remote") is None and us_states("United States") is None and us_states("Remote - USA") is None


def test_location_other_country_offices_ignored():
    assert us_states("Berlin; New York; London") == ["NY"]


def test_location_unreadable_part_means_unknown():
    assert us_states("Multiple Locations; Austin, TX") is None
    assert location_states("Hub office") is None


def test_canada_code_not_california():
    assert us_states("Remote - CA", allowed={"US", "CA"}) is None
    assert us_states("Remote - CA") == ["CA"]


def test_not_us():
    assert us_states("Remote, Texas", allowed={"GB"}) is None


def test_description_only_states():
    d = "<p>You must reside in one of the following states: AZ, CA, CO, FL, TX.</p>"
    assert us_states("Remote, United States", d) == ["AZ", "CA", "CO", "FL", "TX"]
    d = "We are currently only able to hire in Texas, Florida and Georgia."
    assert us_states("Remote", d) == ["FL", "GA", "TX"]


def test_description_except_states():
    d = "This role is remote anywhere in the US except Hawaii and Alaska."
    assert us_states("Remote", d) == sorted(ALL - {"HI", "AK"})
    d = "At this time we are not able to hire candidates residing in California, New York or Washington, D.C."
    assert us_states("Remote - US", d) == sorted(ALL - {"CA", "NY", "DC"})


def test_description_noise_ignored():
    d = "The salary range (excluding bonus) for New York and California is $120k-$150k. You must reside in the US."
    assert description_states(d) is None
    d = "You must live in the United States, preferably in Texas."
    assert us_states("Remote", d) is None
    d = "Candidates must reside in the US OR Canada."
    assert us_states("Remote", d) is None


def test_description_us_wide_beats_city():
    assert us_states("Remote, Austin, Texas, United States", "Work from anywhere in the United States.") is None


def test_cities_named_like_states():
    assert us_states("Remote, Kansas City, Missouri, United States") == ["MO"]
    assert us_states("Kansas City, MO") == ["MO"]
    assert us_states("Remote, Washington, Utah, United States; Remote, Utah, United States") == ["UT"]
    assert us_states("New York City") == ["NY"]
    assert us_states("Remote, Washington, District of Columbia, United States") == ["DC"]


def test_slash_lists():
    assert us_states("Sunnyvale, CA/Livingston, NJ/ Manhattan, NY, Washington, DC/ US - Remote") is None
    assert us_states("Sunnyvale, CA/Livingston, NJ") == ["CA", "NJ"]


def test_more_real_locations():
    assert us_states("Fort Washington, PA, United States") == ["PA"]
    assert us_states("Remote, South Portland, United States") is None
    assert us_states("SF, NYC, Seattle, Remote") is None
    assert us_states("California, USA, Remote; New York, USA, Remote") == ["CA", "NY"]
