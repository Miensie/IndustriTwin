"""Rapport PDF d'un run : PDF/UA-1 balisé (langue, titres, tableaux, texte alternatif).

shortcut: généré dans le processus de l'API (quelques centaines de ms pour M1/M3) ; passer par
le worker si les rapports s'alourdissent (plusieurs runs, nombreuses courbes).
"""

import base64
from datetime import UTC, datetime
from html import escape
from typing import Any, cast

from sim_core.contract import Model, Variable
from weasyprint import HTML

from industria_api.i18n import LOCALE, tr
from industria_api.library import pretty_unit
from industria_api.tables import SimulationRun

COLORS = ("#0e7490", "#1d4ed8", "#b45309", "#15803d")
TABLE_ROWS = 25
SUMMARY_HEAD = ["Variable", "Initiale", "Finale", "Min", "Max", "Unité"]
INPUT_HEAD = ["Grandeur", "Type", "Valeur", "Unité"]
PROFILE_HEAD = ["Profil", "En x = 0", "En x = L", "Min", "Max", "Unité"]


def _n(x: float) -> str:
    """Nombre à 6 chiffres significatifs, virgule décimale en français."""
    text = f"{x:.6g}" if LOCALE.get() == "en" else f"{x:.6g}".replace(".", ",")
    return text.replace("-", "\u2212")  # signe moins typographique


def _svg(
    title: str, unit: str, t: list[float], lines: list[tuple[str, list[float]]], *, spatial: bool
) -> str:
    """Courbes en SVG statique ; les traits pointillés doublent la couleur."""
    w, h, left, bottom, top, right = 640, 260, 70, 40, 15, 15
    hours = not spatial and t[-1] >= 7200
    tt = [x / 3600 for x in t] if hours else t
    x_label = "x [m]" if spatial else ("t [h]" if hours else "t [s]")
    ys = [y for _, values in lines for y in values]
    y0, y1 = min(ys), max(ys)
    if y1 == y0:
        y0, y1 = y0 - 1, y1 + 1
    x1 = tt[-1] or 1.0

    def px(x: float) -> float:
        return left + (w - left - right) * x / x1

    def py(y: float) -> float:
        return top + (h - top - bottom) * (1 - (y - y0) / (y1 - y0))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'font-family="DejaVu Sans, sans-serif" font-size="11">'
    ]
    for k in range(6):
        xv, yv = x1 * k / 5, y0 + (y1 - y0) * k / 5
        parts.append(
            f'<line x1="{px(xv)}" y1="{top}" x2="{px(xv)}" y2="{h - bottom}" stroke="#cbd5e1"/>'
        )
        parts.append(
            f'<line x1="{left}" y1="{py(yv)}" x2="{w - right}" y2="{py(yv)}" stroke="#cbd5e1"/>'
        )
        parts.append(
            f'<text x="{px(xv)}" y="{h - bottom + 14}" text-anchor="middle">{_n(xv)}</text>'
        )
        parts.append(f'<text x="{left - 6}" y="{py(yv) + 4}" text-anchor="end">{_n(yv)}</text>')
    parts.append(f'<text x="{(w + left) / 2}" y="{h - 6}" text-anchor="middle">{x_label}</text>')
    parts.append(f'<text x="12" y="{top + 4}">[{escape(unit)}]</text>')
    for i, (_, values) in enumerate(lines):
        points = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in zip(tt, values, strict=True))
        dash = ' stroke-dasharray="6 4"' if i % 2 else ""
        parts.append(
            f'<polyline fill="none" stroke="{COLORS[i % len(COLORS)]}" stroke-width="2"'
            f'{dash} points="{points}"/>'
        )
    parts.append("</svg>")
    return base64.b64encode("".join(parts).encode()).decode()


def _table(caption: str, head: list[str], rows: list[list[str]]) -> str:
    th = "".join(f'<th scope="col">{escape(tr(c))}</th>' for c in head)
    body = "".join(
        "<tr>" + f'<th scope="row">{r[0]}</th>' + "".join(f"<td>{c}</td>" for c in r[1:]) + "</tr>"
        for r in rows
    )
    return (
        f"<table><caption>{escape(tr(caption))}</caption><thead><tr>{th}</tr></thead>"
        f"<tbody>{body}</tbody></table>"
    )


def _items(title: str, items: tuple[str, ...]) -> str:
    lis = "".join(f"<li>{escape(tr(i))}</li>" for i in items)
    return f"<h2>{escape(tr(title))}</h2><ul>{lis}</ul>"


def _var(v: Variable) -> str:
    return f"{escape(tr(v.description))} ({escape(v.name)})"


def build_html(
    run: SimulationRun, model: Model, *, study: str, scenario: str, org: str, confidence: str
) -> str:
    result: dict[str, Any] = run.result or {}
    solver: dict[str, Any] = run.solver_report or {}
    inputs = run.inputs
    spatial = "position_m" in result  # modèle stationnaire : profils le long de x
    t: list[float] = result["position_m"] if spatial else result["time_s"]
    axis_label = "x [m]" if spatial else "t [s]"
    along = tr("de la position le long de l'échange") if spatial else tr("du temps")
    series: dict[str, list[float]] = result["series"]
    groups: dict[str, list[Variable]] = {}
    for v in model.states:
        groups.setdefault(v.unit, []).append(v)

    meta = [
        [tr("Organisation"), escape(org)],
        [tr("Étude"), escape(study)],
        [tr("Scénario"), escape(scenario)],
        [
            tr("Modèle"),
            f"{escape(tr(model.title))} ({escape(model.id)}, version {escape(model.version)})",
        ],
        [tr("Statut de confiance"), escape(tr(confidence))],
        [tr("Run lancé le"), f"{run.queued_at:%d/%m/%Y %H:%M} UTC"],
        [tr("Rapport généré le"), f"{datetime.now(UTC):%d/%m/%Y %H:%M} UTC"],
        [tr("sim-core"), escape(run.sim_core_version or "—")],
        [tr("Empreinte"), f'<span class="mono">{escape(run.fingerprint or "—")}</span>'],
    ]
    values = [
        [_var(v), tr("Paramètre"), _n(inputs["parameters"][v.name]), escape(pretty_unit(v.unit))]
        for v in model.parameters
    ] + [
        [
            _var(v),
            tr("Condition initiale"),
            _n(inputs["initial_state"][v.name]),
            escape(pretty_unit(v.unit)),
        ]
        for v in ([] if spatial else model.states)
    ]
    s = inputs["settings"]
    computed = [
        [_var(v), _n(result["outputs"][v.name]), escape(pretty_unit(v.unit))] for v in model.outputs
    ]
    summary = [
        [
            _var(v),
            _n(series[v.name][0]),
            _n(series[v.name][-1]),
            _n(min(series[v.name])),
            _n(max(series[v.name])),
            escape(pretty_unit(v.unit)),
        ]
        for v in model.states
    ]
    step = max(1, -(-len(t) // TABLE_ROWS))
    idx = sorted({*range(0, len(t), step), len(t) - 1})

    figures = []
    for raw_unit, vars_ in groups.items():
        unit = pretty_unit(raw_unit)
        title = ", ".join(tr(v.description) for v in vars_)
        legend = " ; ".join(
            tr(f"{v.name} en pointillés") if i % 2 else tr(f"{v.name} en trait plein")
            for i, v in enumerate(vars_)
        )
        alt = tr(
            f"Courbe de {title} en {unit} en fonction {along}, de {_n(series[vars_[0].name][0])}"
            f" à {_n(series[vars_[0].name][-1])} {unit}. {legend}. Valeurs dans le tableau suivant."
        )
        img = _svg(title, unit, t, [(v.name, series[v.name]) for v in vars_], spatial=spatial)
        data = _table(
            tr(f"{title} : valeurs échantillonnées ({len(idx)} points sur {len(t)})"),
            [axis_label, *(f"{v.name} [{pretty_unit(v.unit)}]" for v in vars_)],
            [[_n(t[i]), *(_n(series[v.name][i]) for v in vars_)] for i in idx],
        )
        figures.append(
            f'<figure><img src="data:image/svg+xml;base64,{img}" alt="{escape(alt)}">'
            f"<figcaption>{escape(title)} [{escape(unit)}]</figcaption></figure>{data}"
        )

    warnings = "".join(f"<li>{escape(tr(w['message']))}</li>" for w in run.warnings or [])
    equations = "".join(f'<p class="mono">{escape(eq)}</p>' for eq in model.equations)
    scope = (
        f"{model.title} est un modèle simplifié, valable dans le domaine indiqué et sous les "
        "hypothèses listées plus bas. Ce rapport ne constitue ni une simulation certifiée ni une "
        "garantie de comportement de l'installation réelle."
    )
    method = escape(str(solver.get("method", "—")))
    state = "réussi" if run.status == "succeeded" else run.status
    detail = (
        "régime stationnaire, solution analytique"
        if spatial
        else f"méthode {method} · {solver.get('steps', '—')} pas · "
        f"{solver.get('rhs_evaluations', '—')} évaluations · tolérances relative {s['rtol']} "
        f"et absolue {s['atol']}"
    )
    status = f"Statut : {state} · {detail}"
    return f"""<!DOCTYPE html>
<html lang="{LOCALE.get()}"><head><meta charset="utf-8">
<title>{escape(tr(f"Rapport de simulation : {scenario}"))}</title>
<meta name="author" content="Matprocess">
<style>
  @page {{ size: A4; margin: 18mm 16mm;
    @bottom-right {{ content: counter(page) " / " counter(pages); font-size: 8pt; }} }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 9.5pt; color: #0b1220; }}
  h1 {{ font-size: 17pt; margin: 0 0 4mm; }} h2 {{ font-size: 12.5pt; margin: 6mm 0 2mm; }}
  table {{ border-collapse: collapse; width: 100%; margin: 2mm 0 4mm; }}
  caption {{ text-align: left; font-weight: bold; margin-bottom: 1mm; }}
  th, td {{ border-bottom: 0.5pt solid #94a3b8; padding: 1mm 2mm; text-align: left; }}
  td, thead th {{ text-align: right; }}
  thead th:first-child {{ text-align: left; }}
  tbody th {{ font-weight: normal; }}
  .mono {{ font-family: "DejaVu Sans Mono", monospace; font-size: 8.5pt; overflow-wrap: anywhere; }}
  .scope {{ border: 0.8pt solid #b45309; padding: 2mm 3mm; }}
  figure {{ margin: 3mm 0; }} img {{ width: 100%; }}
</style></head><body>
<h1>{escape(tr(f"Rapport de simulation : {scenario}"))}</h1>
{_table("Identification", ["Champ", "Valeur"], meta)}
<p class="scope"><strong>{tr("Portée.")}</strong> {escape(tr(scope))}</p>
<h2>{tr("État du calcul")}</h2>
<p>{escape(tr(status))}.</p>
{f"<h2>{tr('Avertissements de domaine')}</h2><ul>{warnings}</ul>" if warnings else ""}
<h2>{tr("Entrées")}</h2>
{_table("Paramètres" if spatial else "Paramètres et conditions initiales", INPUT_HEAD, values)}
<p>{"" if spatial else tr(f"Horizon {_n(s['horizon_s'] / 3600)} h · ")}{s["n_points"]} points.</p>
<h2>{tr("Résultats")}</h2>
{_table("Grandeurs calculées", ["Grandeur", "Valeur", "Unité"], computed) if computed else ""}
{_table("Synthèse par variable", PROFILE_HEAD if spatial else SUMMARY_HEAD, summary)}
{"".join(figures)}
<h2>{tr("Équations")}</h2>
<p>{tr("Notation LaTeX :")}</p>{equations}
{_items("Hypothèses", model.assumptions)}
{_items("Limites", model.limits)}
{_items("Références", model.references)}
</body></html>"""


def render_pdf(html: str) -> bytes:
    # Sans fichier cible, WeasyPrint rend les octets du PDF.
    return cast(bytes, HTML(string=html).write_pdf(pdf_variant="pdf/ua-1"))
