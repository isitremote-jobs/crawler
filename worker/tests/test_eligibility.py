from irw.eligibility import classify


def test_remote_us_location_code():
    e = classify(title="Backend Engineer", location="Remote - US")
    assert e.workplace == "remote"
    assert e.eligible("US") is True
    assert e.eligible("IN") is False
    assert e.label("IN").startswith("✗")


def test_worldwide():
    e = classify(title="Designer", location="Remote (Anywhere)")
    assert e.worldwide and e.eligible("IN") is True and e.eligible("NG") is True


def test_region_emea():
    e = classify(title="SRE", location="Remote, EMEA")
    assert e.eligible("DE") is True and e.eligible("KE") is True and e.eligible("US") is False


def test_body_restriction_narrows_worldwide_text():
    e = classify(
        title="Support Engineer",
        location="Remote",
        description="We are a global team. You must be located in Canada or the United States.",
    )
    assert e.eligible("CA") is True and e.eligible("IN") is False


def test_structured_hint_wins():
    e = classify(title="Data Analyst", location="Bengaluru, India", workplace_hint="Remote")
    assert e.workplace == "remote" and e.confidence == "high" and e.eligible("IN") is True


def test_unclear_remote():
    e = classify(title="Engineer (Remote)", location="")
    assert e.eligible("IN") is None
    assert e.label("IN") == "Remote, eligibility unclear"


def test_onsite_city():
    e = classify(title="Nurse", location="Seattle, WA")
    assert e.workplace == "onsite"


def test_us_state_remote():
    e = classify(title="AE", location="Remote, CA")
    # "Remote, CA" is ambiguous (California or Canada); either way India is excluded.
    assert e.eligible("IN") is False


def test_hybrid():
    assert classify(title="PM", location="Hybrid - London, UK").workplace == "hybrid"


def test_visa():
    assert classify(title="x", description="Visa sponsorship available.").visa is True
    assert classify(title="x", description="We are unable to sponsor visas.").visa is False


def test_product_word_remote_in_title_is_not_remote():
    e = classify(title="Technical Product Manager - Remote SIM Provisioning", location="Madrid")
    assert e.workplace == "onsite"


def test_global_company_blurb_is_not_worldwide():
    e = classify(title="Engineer", location="Remote", description="We are a global leader in payments.")
    assert not e.worldwide and e.eligible("IN") is None


def test_explicit_body_worldwide():
    e = classify(title="Engineer", location="Remote", description="You can work from anywhere in the world.")
    assert e.worldwide


def test_us_state_suffix_and_can_code():
    assert classify(title="Specialist (REMOTE)", location="Oklahoma City, OK").eligible("IN") is False
    assert "CA" in classify(title="DC Manager", location="Vancouver, CAN").countries


def test_title_remote_markers():
    for t in ["Engineer (Remote)", "Engineer - Remote", "Remote - Engineer", "Engineer, Fully Remote", "Sales (Remote, US)"]:
        assert classify(title=t, location="").workplace == "remote", t


# ---- rules added for the gold-set misses (examples are made up, not gold rows)
def test_ship_location_is_onsite_despite_remote_flag():
    e = classify(title="Assistant Chef", location="Remote, CARNIVAL CRUISE LINES, worldwide", remote_hint=True)
    assert e.workplace == "onsite"


def test_global_inside_a_name_is_not_remote():
    assert classify(title="Office Manager", location="Global Hub Partners").workplace == "unknown"
    assert classify(title="Office Manager", location="Taguig, Bonifacio Global City, Philippines").workplace == "onsite"


def test_global_alone_stays_remote_worldwide():
    e = classify(title="Writer", location="Worldwide")
    assert e.workplace == "remote" and e.worldwide


def test_global_with_remote_text_is_remote():
    e = classify(title="Writer", location="Global Team", description="This is a remote job; you will work from home.")
    assert e.workplace == "remote"


def test_title_remote_worldwide_beats_sample_cities():
    e = classify(title="Data Scientist - Remote Worldwide", location="London; Lisbon; Bangalore", workplace_hint="remote")
    assert e.worldwide and e.eligible("NG") is True


def test_title_place_after_remote_widens_location():
    e = classify(title="QA Engineer - Remote, Europe", location="Porto, Portugal", workplace_hint="remote")
    assert e.eligible("DE") is True and e.eligible("US") is False


def test_latin_america_is_not_us():
    e = classify(title="Engineer", location="Remote - Latin America")
    assert e.eligible("BR") is True and e.eligible("US") is False


def test_job_open_anywhere_beats_forced_country():
    e = classify(title="SRE", location="Remote (Canada)", workplace_hint="remote",
                 description="This role is open to candidates anywhere in the world. We post one country for the job board.")
    assert e.worldwide


def test_location_hybrid_and_remote_options_is_remote():
    e = classify(title="Analyst", location="Hybrid (Denver, CO); Remote (United States)")
    assert e.workplace == "remote" and e.eligible("US") is True


def test_hybrid_text_downgrades_ats_remote_flag():
    e = classify(title="Designer", location="Madrid", workplace_hint="remote", description="We offer a hybrid working model.")
    assert e.workplace == "hybrid"
    e = classify(title="Designer", location="Madrid", workplace_hint="remote",
                 description="Hybrid work model or fully remote, your choice.")
    assert e.workplace == "remote"


def test_office_days_downgrade_ats_remote_flag():
    e = classify(title="Recruiter", location="Lyon", remote_hint=True,
                 description="Fully remote, but you join us in the office two days a week.")
    assert e.workplace == "hybrid"
    e = classify(title="Recruiter", location="Lyon", remote_hint=True,
                 description="Fully remote; we meet in person once a month.")
    assert e.workplace == "remote"


def test_us_abbreviation_in_restriction():
    e = classify(title="AE", location="Remote", description="Must be based in the U.S. and work Eastern hours.")
    assert e.countries == {"US"}


def test_requirement_bullet_based_in():
    e = classify(title="Reviewer", location="Remote", description="Requirements:\n - Based in the EU or UK\n - Fluent English")
    assert e.eligible("FR") is True and e.eligible("GB") is True and e.eligible("US") is False


def test_remote_parenthesis_in_body():
    e = classify(title="BD Lead", location="Global (Remote)", description="Full-time · Remote (Canada) · Sales")
    assert not e.worldwide and e.eligible("CA") is True and e.eligible("IN") is False


def test_german_nationwide_phrases():
    e = classify(title="Vertrieb", location="Remote", description="Die Stelle ist österreichweit remote zu besetzen.")
    assert e.countries == {"AT"}
    e = classify(title="Techniker", location="Remote", description="Du bist in ganz Deutschland beim Kunden.")
    assert e.countries == {"DE"}


def test_driving_licence_places_job():
    e = classify(title="Field Engineer", location="Remote", description="You hold a full UK driving licence.")
    assert e.countries == {"GB"}


def test_city_only_location_places_remote_job():
    e = classify(title="Developer", location="Hamburg; Köln", workplace_hint="remote")
    assert e.countries == {"DE"}
    e = classify(title="Developer", location="Toronto", workplace_hint="remote",
                 description="Remote-first culture - work from anywhere in the world.")
    assert e.worldwide


def test_body_region_widens_single_country():
    e = classify(title="Accountant", location="Quito, Ecuador", workplace_hint="remote",
                 description="Remote-first: work from anywhere in LATAM.")
    assert e.eligible("BR") is True and e.eligible("US") is False


def test_more_countries_and_us_cities():
    assert classify(title="Dev (Remote)", location="Remote, Slovakia").eligible("SK") is True
    assert classify(title="AE", location="Remote-friendly, prefer NYC").countries == {"US"}


def test_hybrid_role_meaning_mixed_duties_is_not_a_work_mode():
    e = classify(title="RevOps", location="Berlin", workplace_hint="remote", description="This is a hybrid role across ops and data.")
    assert e.workplace == "remote"


def test_cities_listed_next_to_a_country_all_count():
    e = classify(title="Game Dev", location="Paris; Madrid; Malta", workplace_hint="remote")
    assert e.countries == {"FR", "ES", "MT"}


def test_title_anywhere_in_a_place_is_not_worldwide():
    e = classify(title="DFIR Manager - Remote (Anywhere in the U.S.)", location="", workplace_hint="remote")
    assert not e.worldwide and e.countries == {"US"}
    e = classify(title="AML Investigator (100% remote Worldwide - LATAM)", location="", workplace_hint="remote")
    assert not e.worldwide and e.eligible("BR") is True and e.eligible("DE") is False
    e = classify(title="Analyst (100% remote Worldwide - LATAM OR APAC timezone)", location="Caracas", workplace_hint="remote")
    assert e.worldwide


def test_title_only_us_with_bare_remote_location():
    e = classify(title="Senior Technical Account Manager - Remote US Only", location="Remote")
    assert e.workplace == "remote" and e.eligible("US") is True and e.eligible("IN") is False


def test_title_only_beats_worldwide_board():
    e = classify(title="Sales Manager (Ukraine only)", location="Worldwide", remote_hint=True)
    assert not e.worldwide and e.eligible("UA") is True and e.eligible("IN") is False


def test_title_only_region_and_only_before_place():
    assert classify(title="Data Engineer [EU only]", location="Remote").eligible("DE") is True
    assert classify(title="Data Engineer [EU only]", location="Remote").eligible("US") is False
    assert classify(title="Recruiter (Remote, only Canada)", location="Remote").eligible("CA") is True


def test_title_only_not_a_place():
    e = classify(title="Customer Support (SaaS only)", location="Worldwide", remote_hint=True)
    assert e.worldwide
    e = classify(title="Party Coordinator (Full-Commission Only)", location="Remote, Miami, Florida, United States")
    assert e.eligible("US") is True


def test_title_only_us_state_codes_are_not_countries():
    e = classify(title="Technical Recruiter (Remote) NJ, NY, PA, CT, DE only", location="Remote")
    assert e.eligible("DE") is not True


def test_title_only_two_countries_with_or():
    e = classify(title="Account Executive (UK OR US only)", location="Remote")
    assert e.eligible("GB") is True and e.eligible("US") is True and e.eligible("IN") is False


def test_title_only_never_replaces_a_place_already_read():
    e = classify(title="Data Scientist | Remote LATAM Only", location="Bogotá, Colombia", remote_hint=True)
    assert e.eligible("CO") is True and e.eligible("AR") is not True


def test_in_and_de_are_us_states_when_the_place_is_american():
    us = ["Indianapolis, IN, United States", "Remote, Carmel, IN", "Crane, IN", "Evansville, IN 47708", "Wilmington, DE",
          "Remote, Dover, DE", "Remote (SC, NC, IL, CO, DE, MD, OH)", "Delaware; Dover, DE; Wilmington, DE",
          "Remote - IN; Remote - MI", "Remote - OH; Remote - IN"]
    for loc in us:
        assert classify(location=loc).countries == {"US"}, loc
    assert classify(location="Remote, Bengaluru, IN").countries == {"IN"}
    assert classify(location="Bangalore, IN ; Pune, IN; Remote").countries == {"IN"}
    assert classify(location="Remote - IN").countries == {"IN"}
    assert classify(location="Remote, Stuttgart, DE").countries == {"DE"}
    assert classify(location="Remote, München, DE").countries == {"DE"}


def test_title_fully_remote_beats_ats_hybrid_field():
    # EWOR on Teamtailor: remoteStatus maps to hybrid, the title says "100 % remote" (19 Dec 2026).
    e = classify(title="AI Co-Founder / CEO (100 % remote) (m/f/d)", location="Leeds, United Kingdom", workplace_hint="hybrid")
    assert e.workplace == "remote"
    e = classify(title="Account Manager", location="Leeds, United Kingdom", workplace_hint="hybrid")
    assert e.workplace == "hybrid"
    e = classify(title="Engineer - 100 % Remote", location="")
    assert e.workplace == "remote"
