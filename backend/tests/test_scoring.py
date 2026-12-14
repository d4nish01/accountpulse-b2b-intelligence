"""Tests for the scoring engine: the totals, the partial credit, and the promise
that every point is traceable to a named rule."""

import pytest

from app.models import Company, ICP
from app.scoring import GRADE_BANDS, RULES, WEIGHTS, score_company


def company(**kw):
    base = dict(name="Acme", industry="SaaS", sub_industry="Marketing",
                employee_count=200, revenue_musd=50.0, country="India",
                tech_signals='["uses Salesforce"]')
    base.update(kw)
    return Company(**base)


def icp(**kw):
    base = dict(name="Mid-market SaaS", industries='["SaaS"]',
                min_employees=100, max_employees=500,
                min_revenue_musd=10.0, max_revenue_musd=100.0,
                countries='["India"]', required_signals='["uses Salesforce"]')
    base.update(kw)
    return ICP(**base)


def test_a_full_match_scores_every_point():
    result = score_company(company(), icp())
    assert result["total_score"] == 100
    assert result["grade"] == "A"
    assert {e["rule"] for e in result["explanations"]} == set(WEIGHTS)
    assert all(e["points"] == e["max_points"] for e in result["explanations"])


def test_every_point_is_traceable_to_one_rule():
    result = score_company(company(country="Brazil", tech_signals="[]"), icp())
    explanations = result["explanations"]
    assert len(explanations) == len(RULES)
    assert sum(e["points"] for e in explanations) == result["total_score"]
    for entry in explanations:
        assert 0 <= entry["points"] <= entry["max_points"]
        assert entry["reason"].strip()


def test_sub_industry_match_earns_half_of_the_industry_points():
    result = score_company(company(industry="Retail", sub_industry="SaaS"), icp())
    industry = next(e for e in result["explanations"] if e["rule"] == "industry_fit")
    assert industry["points"] == WEIGHTS["industry_fit"] // 2


def test_size_just_outside_the_range_earns_half_and_far_outside_earns_nothing():
    near = score_company(company(employee_count=550), icp())
    far = score_company(company(employee_count=5000), icp())
    rule = lambda r: next(e for e in r["explanations"] if e["rule"] == "size_fit")
    assert rule(near)["points"] == WEIGHTS["size_fit"] // 2
    assert rule(far)["points"] == 0


def test_signals_earn_points_in_proportion_to_what_is_required():
    result = score_company(
        company(tech_signals='["uses Salesforce"]'),
        icp(required_signals='["uses Salesforce", "hiring SDRs"]'),
    )
    signals = next(e for e in result["explanations"] if e["rule"] == "signal_fit")
    assert signals["points"] == round(WEIGHTS["signal_fit"] / 2)


def test_an_open_icp_awards_the_geography_and_signal_points_to_everyone():
    result = score_company(company(country="Brazil", tech_signals="[]"),
                           icp(countries="[]", required_signals="[]"))
    points = {e["rule"]: e["points"] for e in result["explanations"]}
    assert points["geography_fit"] == WEIGHTS["geography_fit"]
    assert points["signal_fit"] == WEIGHTS["signal_fit"]


def test_broken_signal_json_is_treated_as_no_signals():
    result = score_company(company(tech_signals="{not json"),
                           icp(required_signals='["uses Salesforce"]'))
    signals = next(e for e in result["explanations"] if e["rule"] == "signal_fit")
    assert signals["points"] == 0


def test_grades_follow_the_documented_bands():
    """Four accounts built to land at 100, 70, 30 and 0 points."""
    cases = [
        (company(), 100, "A"),
        (company(revenue_musd=1.0, tech_signals="[]"), 70, "B"),
        (company(employee_count=5000, revenue_musd=1.0,
                 country="Brazil", tech_signals="[]"), 30, "C"),
        (company(industry="Retail", sub_industry="Retail", employee_count=1,
                 revenue_musd=1.0, country="Brazil", tech_signals="[]"), 0, "D"),
    ]
    for candidate, expected_total, expected_grade in cases:
        result = score_company(candidate, icp())
        assert result["total_score"] == expected_total
        assert result["grade"] == expected_grade
