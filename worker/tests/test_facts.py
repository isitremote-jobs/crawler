from irw.facts import (
    country_of,
    employment_of,
    level_of,
    parse_salary_text,
    plain_text,
    role_of,
    slugify,
    structured_salary,
)


def test_level():
    assert level_of("Software Engineering Intern") == 1
    assert level_of("Junior Frontend Developer") == 2
    assert level_of("Senior Backend Engineer") == 4
    assert level_of("Staff Engineer") == 5
    assert level_of("Engineering Manager, Payments") == 5
    assert level_of("VP of Sales") == 6
    assert level_of("Head of Commercial (m/w/d)") == 6
    assert level_of("Customer Success Manager") == 3
    assert level_of("Senior Product Manager") == 4
    assert level_of("Backend Engineer") is None


def test_role():
    assert role_of("Senior Backend Engineer") == "engineering"
    assert role_of("Machine Learning Engineer") == "ai-ml"
    assert role_of("Data Analyst") == "data"
    assert role_of("Product Designer") == "design"
    assert role_of("Account Executive, Mid-Market") == "sales"
    assert role_of("Casual Class 1 HGV Drivers") == "logistics"
    assert role_of("Registered Nurse (RN)") == "healthcare"
    assert role_of("Site Reliability Engineer") == "devops"
    assert role_of("Sr. FinOps Consultant") == "finance"
    assert role_of("Zzz") == "other"


def test_role_wide_and_multilingual():
    cases = {
        "BCBA Supervisor": "healthcare", "Licensed Mental Health Therapist": "healthcare", "Clinical Research Nurse": "healthcare",
        "Remote Psychiatrist (MD/DO) - Nevada": "healthcare", "Speech Pathologist": "healthcare",
        "Online French Language Trainer": "education", "Math Tutor": "education", "Grundschullehrer (m/w/d)": "education",
        "CDL-A Truck Driver": "logistics", "Warehouse Associate": "logistics", "Commis d'entrepôt - Rimouski": "logistics",
        "HVAC Technician": "skilled-trades", "Electrician": "skilled-trades", "Diesel Mechanic": "skilled-trades",
        "SDR (Sales Development Rep)": "sales", "BDR": "sales", "Account Executive": "sales", "Mitarbeiter Vertrieb (m/w/d)": "sales",
        "Senior Recruitment Consultant": "hr", "Talent Acquisition Partner": "hr",
        "Softwareentwickler Java (m/w/d)": "engineering", "Ingenieur Elektrotechnik": "engineering",
        "Desarrollador Full Stack": "engineering", "Ingeniero de Software": "engineering",
        "Développeur Angular / Node.js - Annecy F/H": "engineering", "Head of Engineering": "engineering",
        "Data Engineering | Intern | Lisbon": "data", "SAP SD Consultant with German": "engineering",
        "Steuerberater (all genders)": "finance", "Claims Handler": "finance", "Junior Jurist Ondernemingsrecht": "legal",
        "AI Trainer - Neuroscience": "ai-ml", "Vulnerability & Red Team Lead": "security", "Reporter, Axios Milwaukee": "writing",
        "Food Service Assistant": "hospitality", "Pizzaiolo expérimenté": "hospitality", "Purchasing Manager": "logistics",
        "Senior Hydrologist": "science", "Events and Community Engagement Manager": "marketing",
        "Client Success Manager- Mid Market": "customer-support", "Strategic Initiatives Specialist": "operations",
    }
    wrong = {t: (role_of(t), want) for t, want in cases.items() if role_of(t) != want}
    assert not wrong, wrong


def test_employment():
    assert employment_of("FullTime") == 1
    assert employment_of("full_time") == 1
    assert employment_of("Part-time") == 2
    assert employment_of("Contract") == 3
    assert employment_of("freelance") == 3
    assert employment_of("Internship") == 4
    assert employment_of("") is None


def test_salary_text():
    assert parse_salary_text("$120k – $150k") == {"salary_min": 120000, "salary_max": 150000, "salary_cur": "USD", "salary_period": "y"}
    assert parse_salary_text("$1,440 – $2,040 / week")["salary_period"] == "w"
    assert parse_salary_text("€55.000 - €65.000 per year") == {"salary_min": 55000, "salary_max": 65000, "salary_cur": "EUR", "salary_period": "y"}
    assert parse_salary_text("$28 - $46 per hour")["salary_period"] == "h"
    assert parse_salary_text("2-3 years of experience") is None
    assert parse_salary_text(None) is None


def test_structured_salary():
    assert structured_salary(211400, 290600, "USD", "1 YEAR") == {"salary_min": 211400, "salary_max": 290600, "salary_cur": "USD", "salary_period": "y"}
    assert structured_salary(None, None, "USD", "year") is None
    assert structured_salary("18", "18", "GBP", "hourly")["salary_period"] == "h"


def test_country():
    assert country_of("Munich, Germany") == "DE"
    assert country_of("Oklahoma City, OK") == "US"
    assert country_of("Edmond, Oklahoma") == "US"
    assert country_of("Berlin") == "DE"
    assert country_of("Somewhere", "us") == "US"
    assert country_of("x", "United Kingdom") == "GB"
    assert country_of("x", "USA") == "US"
    assert country_of("Remote") is None


def test_plain_text_and_slug():
    assert plain_text("&lt;p&gt;Hello &amp;amp; bye&lt;/p&gt;") == "Hello & bye"
    assert slugify("Ünïcode Co., Ltd.") == "unicode-co-ltd"
    assert len(slugify("a" * 200)) == 80


def test_in_is_india_only_beside_an_indian_place():
    # 24 Dec 2026: Indiana towns were landing in the India lists.
    indiana = ["Nappanee, IN", "IN - Pittsboro", "Greensburg, IN", "Mitchell, IN", "Lynn, IN", "Greenfield, IN",
               "Avon, IN", "RPSNA Evansville (EVV) IN", "5900 Portage IN Carlson", "ACD Goshen IN", "IN, Fort Wayne",
               "Greenfield, IN - West 350N", "Store 2747534 Lawrence IN", "IN - Chicago - Merrillville"]
    for loc in indiana:
        assert country_of(loc) == "US", loc
    india = ["Pune, IN", "Mumbai, IN", "Bangalore, IN", "IN - Chennai", "IN, Bangalore Kar", "IN KA BANGALORE Home Office",
             "Gurugram, HR, IN", "Noida, UP, IN", "IN.Mumbai.Embassy 247 Park", "IN TS - Hyderabad Plant", "Karnataka, IN",
             "Bhosari, IN", "Remote, Bengaluru, IN", "Hyderabad TS IN 26", "IN KA - Jigani Plant", "Remote-IN",
             "Pune, IN; Bangalore, IN", "IN-KA-BENGALURU-NORTHGATE ~ Sy No 2/2 Venkatala Village", "IN.Bangalore.RMZ Galleria",
             "IN - Mehsana", "Embassy Manyata Tech Park (IN-ME)"]
    for loc in india:
        assert country_of(loc) == "IN", loc
    assert country_of("IN BR - Bhagalpur") != "US"  # BR is also Brazil: left unclear, never Indiana


def test_indian_city_with_state_code_stays_india():
    from irw.facts import country_of
    assert country_of("Chennai, TN") == "IN"
    assert country_of("2070 Indianapolis Blvd., Whiting, IN") == "US"
    assert country_of("IN-Indianapolis;6910 Network Place") == "US"
