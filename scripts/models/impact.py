"""PBPStats formula evaluation, team context and on/off possession rates."""
import ast
from functools import lru_cache
import math

from .contracts import VOLUME_STATS


@lru_cache(maxsize=256)
def _formula(expression):
    # Only cache syntax. Each evaluation gets the current totals row.
    return ast.parse(expression, mode="eval")


ZONES = {'At Rim': 'AtRim', 'Short Mid Range': 'ShortMidRange', 'Long Mid Range': 'LongMidRange',
         'Corner 3': 'Corner3', 'Arc 3': 'Arc3'}


ATTEMPTS = {'2PA': 'FG2A', '3PA': 'FG3A', 'FTA': 'FTA'}


def career_metrics(base):
    """The base already contains offensive FTA per 100. Count it once."""
    labels = set(base) | {'Minutes'}
    for suffix in ('', ' - Defense'):
        labels.update(f'{name} per 100 Possessions{suffix}' for name in ATTEMPTS)
        labels.update(f'{zone} FGA per 100 Possessions{suffix}' for zone in ZONES)
    return labels


STATUS_FIELDS = ("On", "Off", "On-Off")
FORMULA_OVERRIDES = {
    "FirstChancePtsPer100Poss": "100*FirstChancePoints/OffPoss",
    "PenaltyPtsPer100PossPenalty": "100*PenaltyPoints/PenaltyOffPoss",
    "PtsPer100Poss": "100*Points/OffPoss",
    "SecondChancePtsPer100PossSecondChance": "100*SecondChancePoints/SecondChanceOffPoss",
    "SecondChancePtsPer100Poss": "100*SecondChancePoints/OffPoss",
    "SecondChanceOffPossPer100Poss": "100*SecondChanceOffPoss/OffPoss",
    "SecondsPerPoss": "SecondsPerPossOff",
}


class FormulaEvaluator(ast.NodeVisitor):
    """Evaluate only arithmetic expressions over named fields in a totals row."""
    def __init__(self, fields: dict):
        self.fields = fields

    def visit_Expression(self, node): return self.visit(node.body)
    def visit_Name(self, node):
        if node.id not in self.fields:
            raise KeyError(f"Totals response lacks formula field {node.id}")
        return float(self.fields[node.id])
    def visit_Constant(self, node):
        if isinstance(node.value, (int, float)):
            return float(node.value)
        raise ValueError("Unsupported constant in metric formula")
    def visit_BinOp(self, node):
        left, right = self.visit(node.left), self.visit(node.right)
        if isinstance(node.op, ast.Add): return left + right
        if isinstance(node.op, ast.Sub): return left - right
        if isinstance(node.op, ast.Mult): return left * right
        if isinstance(node.op, ast.Div):
            if right == 0: raise ZeroDivisionError("Metric denominator is zero")
            return left / right
        raise ValueError("Unsupported operator in metric formula")
    def generic_visit(self, node):
        raise ValueError(f"Unsupported syntax in metric formula: {type(node).__name__}")


def calculate_metric(definition: dict[str, str], raw: dict, prior_values: dict[str, float]) -> float:
    identifier = definition["api_stat_id"].strip()
    if identifier.startswith("league_symmetry:"):
        counterpart = identifier.split(":", 1)[1]
        if counterpart not in prior_values:
            raise KeyError(f"League symmetry source is not available yet: {counterpart}")
        return prior_values[counterpart]
    if identifier in raw:
        value = float(raw[identifier])
    else:
        expression = FORMULA_OVERRIDES.get(identifier, identifier)
        value = FormulaEvaluator(raw).visit(_formula(expression))
    if not math.isfinite(value):
        raise ValueError(f"Non-finite league metric {definition['metrics']}")
    return value


def ratio(numerator, denominator, scale=1):
    return scale * numerator / denominator if denominator else None


def contextual_metrics(definitions, offense, opponent, league=False):
    by_metric = {row["metrics"]: row for row in definitions}
    result = {}
    for definition in definitions:
        metric = definition['metrics']
        identifier = definition['api_stat_id']
        if identifier.startswith('league_symmetry:'):
            definition = by_metric[identifier.split(':', 1)[1]]
            raw = opponent
        else:
            raw = offense
        try:
            result[metric] = calculate_metric(definition, raw, {})
        except (KeyError, ValueError, ZeroDivisionError):
            result[metric] = None
    if not league:
        result['DReb%'] = ratio(offense['DefRebounds'], offense['DefRebounds'] + opponent['OffRebounds'])
        result['OReb%'] = ratio(offense['OffRebounds'], offense['OffRebounds'] + opponent['DefRebounds'])
    result['Minutes'] = None if league else offense['SecondsPlayed'] / 60
    for label, raw in (('', offense), (' - Defense', opponent)):
        for metric, field in ATTEMPTS.items():
            result[f'{metric} per 100 Possessions{label}'] = ratio(raw[field], raw['OffPoss'], 100)
        for zone, field in ZONES.items():
            result[f'{zone} FGA per 100 Possessions{label}'] = ratio(raw[field + 'FGA'], raw['OffPoss'], 100)
    return result


def attempt_rates(fga, fta, possessions, share):
    """Use the same 3PAr split for tracked CSV and full career stints."""
    counts = {"FGA": fga, "FTA": fta, "2PA": fga * (1 - share), "3PA": fga * share}
    return {name: ratio(count, possessions, 100) for name, count in counts.items()}


def attach_volume(metrics, volume):
    missing = set(VOLUME_STATS) - volume.keys()
    if missing:
        raise ValueError(f'Missing volume fields {sorted(missing)}')
    on_off = {}
    for status in ('On', 'Off'):
        rates = {'Minutes': float(volume['FGA']['Minutes' + status])}
        for suffix, possession, fga, fta in (
            ('', 'OffPoss', 'FGA', 'FTA'),
            (' - Defense', 'DefPoss', 'OpponentFGA', 'OpponentFTA'),
        ):
            poss = float(volume[possession][status])
            field_goals = float(volume[fga][status])
            attempts = attempt_rates(field_goals, float(volume[fta][status]), poss,
                                     metrics['3PAr' + suffix][status])
            for name in ATTEMPTS:
                rates[f'{name} per 100 Possessions{suffix}'] = attempts[name]
            for zone in ZONES:
                frequency = metrics[f'{zone} Shot Frequency{suffix}'][status]
                rates[f'{zone} FGA per 100 Possessions{suffix}'] = ratio(field_goals * frequency, poss, 100)
        on_off[status] = rates
    for metric, on in on_off['On'].items():
        off = on_off['Off'][metric]
        metrics[metric] = {'On': on, 'Off': off, 'On-Off': on - off if on is not None and off is not None else None}
    return metrics
