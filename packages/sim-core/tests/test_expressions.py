"""Expressions sûres : dimensions vérifiées, aucune exécution de code."""

import numpy as np
import pytest
from sim_core.expressions import ExpressionError, parse_expression

ARRHENIUS = {"A": "1/s", "Ea": "kJ/mol", "T": "K"}


def test_arrhenius_is_accepted_and_evaluated_in_si() -> None:
    k = parse_expression("A * exp(-Ea / (R * T))", "1/min", ARRHENIUS)
    value = k.evaluate({"A": 2.0, "Ea": 50.0, "T": np.array([300.0, 350.0])})
    expected = 2.0 * np.exp(-50e3 / (8.314462618 * np.array([300.0, 350.0]))) * 60
    np.testing.assert_allclose(value, expected, rtol=1e-9)


def test_kamal_sourour_with_dimensionless_powers() -> None:
    rate = parse_expression(
        "(k1 + k2 * a**m) * (1 - a)**n",
        "1/s",
        {"k1": "1/s", "k2": "1/s", "a": "", "m": "", "n": ""},
    )
    got = rate.evaluate({"k1": 1e-3, "k2": 1e-2, "a": 0.5, "m": 1.0, "n": 1.5})
    np.testing.assert_allclose(got, (1e-3 + 1e-2 * 0.5) * 0.5**1.5)


def test_dimensional_power_with_a_literal_exponent() -> None:
    area = parse_expression("pi * r**2", "mm**2", {"r": "mm"})
    np.testing.assert_allclose(area.evaluate({"r": 2.0}), np.pi * 4.0)


@pytest.mark.parametrize(
    ("text", "unit", "variables", "message"),
    [
        ("A * exp(-Ea / T)", "1/s", ARRHENIUS, "sans dimension"),
        ("A + T", "1/s", ARRHENIUS, "incompatibles"),
        ("A * T", "1/s", ARRHENIUS, "est attendu"),
        ("T**a", "K", {"T": "K", "a": ""}, "qu'à un nombre"),
        ("A * foo", "1/s", ARRHENIUS, "inconnue"),
        ("R * T", "J/mol", {"R": "J/mol/K", "T": "K"}, "réservé"),
        ("T", "degC", {"T": "K"}, "décalage"),
        ("T", "furlong_per_fortnite", {"T": "K"}, "inconnue"),
    ],
)
def test_physically_wrong_expressions_are_refused(
    text: str, unit: str, variables: dict[str, str], message: str
) -> None:
    with pytest.raises(ExpressionError, match=message):
        parse_expression(text, unit, variables)


@pytest.mark.parametrize(
    "attack",
    [
        "__import__('os').system('id')",
        "T.__class__",
        "(lambda: 1)()",
        "[x for x in ()]",
        "open('/etc/passwd')",
        "exp(T, T)",
        "exp(x=T)",
        "T[0]",
        "'texte'",
        "T if T else T",
        "T == T",
        "True * T",
        "1" + "+1" * 300,
    ],
)
def test_code_is_never_accepted(attack: str) -> None:
    with pytest.raises(ExpressionError):
        parse_expression(attack, "K", {"T": "K"})
