"""Expressions saisies par l'utilisateur ou le copilote, ex. ``A * exp(-Ea / (R * T))``.

Sécurité : aucune exécution de code. Le texte est analysé par ``ast`` puis seule une liste
blanche de nœuds est acceptée (nombres, variables déclarées, constantes, + - * / **, fonctions
listées ci-dessous). Pas d'attribut, d'indice, d'appel arbitraire ni de chaîne.

Rigueur : l'expression est vérifiée dimensionnellement (pint) contre l'unité attendue avant
toute évaluation ; les arguments de exp, log et des fonctions trigonométriques doivent être
sans dimension. L'évaluation se fait en unités SI de base, avec NumPy.
"""

import ast
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pint

from sim_core.contract import UNITS

MAX_LENGTH = 500
MAX_NODES = 200

# Constantes physiques : valeurs de pint (CODATA), jamais saisies à la main.
CONSTANTS: dict[str, str] = {
    "R": "molar_gas_constant",
    "k_B": "boltzmann_constant",
    "N_A": "avogadro_number",
    "sigma_SB": "stefan_boltzmann_constant",
    "pi": "pi",
}

_DIMENSIONLESS_FUNCS: dict[str, Callable[..., npt.ArrayLike]] = {
    "exp": np.exp,
    "log": np.log,
    "log10": np.log10,
    "sin": np.sin,
    "cos": np.cos,
    "tanh": np.tanh,
}
_FUNCS: dict[str, Callable[..., npt.ArrayLike]] = {
    **_DIMENSIONLESS_FUNCS,
    "sqrt": np.sqrt,
    "abs": np.abs,
}

_BINOPS: dict[type[ast.operator], Callable[..., npt.ArrayLike]] = {
    ast.Add: np.add,
    ast.Sub: np.subtract,
    ast.Mult: np.multiply,
    ast.Div: np.divide,
}


class ExpressionError(ValueError):
    """Expression refusée ; le message explique pourquoi, en clair."""


@dataclass(frozen=True)
class Expression:
    text: str
    unit: str  # unité du résultat
    variables: Mapping[str, str]  # nom → unité attendue
    _tree: ast.expr

    def evaluate(self, values: Mapping[str, npt.ArrayLike]) -> npt.NDArray[np.float64]:
        """Évalue avec des valeurs exprimées dans les unités déclarées ; rend l'unité ``unit``."""
        si = {
            name: np.asarray(
                UNITS.Quantity(np.asarray(values[name], dtype=np.float64), unit)
                .to_base_units()
                .magnitude,
                dtype=np.float64,
            )
            for name, unit in self.variables.items()
        }
        raw = _eval(self._tree, si)
        scale = UNITS.Quantity(1.0, self.unit).to_base_units().magnitude
        return np.asarray(raw / scale, dtype=np.float64)


def parse_expression(text: str, unit: str, variables: Mapping[str, str]) -> Expression:
    """Analyse et vérifie ``text`` ; lève ``ExpressionError`` si elle est refusée."""
    if len(text) > MAX_LENGTH:
        raise ExpressionError(f"expression trop longue (plus de {MAX_LENGTH} caractères)")
    try:
        tree = ast.parse(text.strip(), mode="eval").body
    except SyntaxError as e:
        raise ExpressionError(f"syntaxe invalide : {e.msg}") from e
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise ExpressionError("expression trop complexe")
    clash = set(variables) & set(CONSTANTS)
    if clash:
        raise ExpressionError(f"nom réservé à une constante : {', '.join(sorted(clash))}")
    for u in (unit, *variables.values()):
        try:
            q = UNITS.Quantity(1.0, u)
            _ = q * q  # lève pour une unité à décalage (°C) : T en K dans une formule
        except pint.errors.OffsetUnitCalculusError as e:
            raise ExpressionError(f"unité à décalage (ex. °C) interdite ici : « {u} »") from e
        except pint.errors.UndefinedUnitError as e:
            raise ExpressionError(f"unité inconnue : « {u} »") from e
    dims = {name: UNITS.Quantity(1.0, u) for name, u in variables.items()}
    result = _dims(tree, dims)
    if result.dimensionality != UNITS.Quantity(1.0, unit).dimensionality:
        raise ExpressionError(
            f"l'expression donne des {_pretty(result)}, alors que « {unit} » est attendu"
        )
    return Expression(text, unit, dict(variables), tree)


def _pretty(q: pint.Quantity) -> str:
    return f"[{q.to_base_units().units:~}]" if not q.dimensionless else "[sans dimension]"


def _constant(name: str) -> pint.Quantity:
    return UNITS.Quantity(1.0, CONSTANTS[name]).to_base_units()


def _literal(node: ast.expr) -> float | None:
    """Valeur d'un nombre littéral (éventuellement signé), sinon None."""
    v = node.value if isinstance(node, ast.Constant) else None
    if isinstance(v, int | float) and not isinstance(v, bool):
        return float(v)

    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        inner = _literal(node.operand)
        return None if inner is None else (-inner if isinstance(node.op, ast.USub) else inner)
    return None


def _dims(node: ast.expr, dims: Mapping[str, pint.Quantity]) -> pint.Quantity:
    """Dimension du nœud (quantité de grandeur 1), en refusant tout nœud hors liste blanche."""
    if _literal(node) is not None:
        return UNITS.Quantity(1.0)
    if isinstance(node, ast.Name):
        if node.id in dims:
            return dims[node.id]
        if node.id in CONSTANTS:
            return UNITS.Quantity(1.0, _constant(node.id).units)
        raise ExpressionError(f"variable inconnue : « {node.id} »")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        return _dims(node.operand, dims)
    if isinstance(node, ast.BinOp):
        left, right = _dims(node.left, dims), _dims(node.right, dims)
        if isinstance(node.op, ast.Add | ast.Sub):
            if left.dimensionality != right.dimensionality:
                raise ExpressionError(
                    f"addition de grandeurs incompatibles : {_pretty(left)} et {_pretty(right)}"
                )
            return left
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            if not right.dimensionless:
                raise ExpressionError("un exposant doit être sans dimension")
            if left.dimensionless:
                return left
            exponent = _literal(node.right)
            if exponent is None:
                raise ExpressionError(
                    "une grandeur dimensionnée ne peut être élevée qu'à un nombre"
                )
            return left**exponent
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        name = node.func.id
        if name not in _FUNCS or len(node.args) != 1:
            raise ExpressionError(f"fonction non autorisée : « {name} »")
        arg = _dims(node.args[0], dims)
        if name in _DIMENSIONLESS_FUNCS and not arg.dimensionless:
            raise ExpressionError(f"l'argument de {name} doit être sans dimension ({_pretty(arg)})")
        return arg**0.5 if name == "sqrt" else (arg if name == "abs" else UNITS.Quantity(1.0))
    raise ExpressionError(f"élément non autorisé dans une expression : {type(node).__name__}")


def _eval(node: ast.expr, values: Mapping[str, npt.NDArray[np.float64]]) -> npt.NDArray[np.float64]:
    """Évaluation en SI de base ; l'arbre a déjà passé ``_dims``, donc la liste blanche."""
    if (value := _literal(node)) is not None:
        return np.float64(value)  # type: ignore[return-value]
    if isinstance(node, ast.Name):
        if node.id in values:
            return values[node.id]
        return np.float64(_constant(node.id).magnitude)  # type: ignore[return-value]
    if isinstance(node, ast.UnaryOp):
        operand = _eval(node.operand, values)
        return -operand if isinstance(node.op, ast.USub) else operand
    if isinstance(node, ast.BinOp):
        left, right = _eval(node.left, values), _eval(node.right, values)
        op = type(node.op)
        if op is ast.Pow:
            return np.asarray(np.power(left, right), dtype=np.float64)
        return np.asarray(_BINOPS[op](left, right), dtype=np.float64)
    assert isinstance(node, ast.Call) and isinstance(node.func, ast.Name)  # noqa: S101
    return np.asarray(_FUNCS[node.func.id](_eval(node.args[0], values)), dtype=np.float64)
