"""Compatibility metrics on data formats (bio.tools)."""

from maturity_meter.models import IngestedData, MetricResult

_NO_BIOTOOLS = "No bio.tools entry (a bio.tools ID is needed)."


def _formats(data: IngestedData, direction: str) -> list[str]:
    """Unique EDAM format IRIs of the bio.tools entry's inputs or outputs."""
    iris: dict[str, None] = {}
    for function in (data.biotools or {}).get("function") or []:
        for io in function.get(direction) or []:
            for fmt in io.get("format") or []:
                if fmt.get("uri"):
                    iris[fmt["uri"]] = None
    return list(iris)


def _format_presence(data: IngestedData, direction: str) -> MetricResult:
    """Whether the bio.tools entry names any format for its inputs or outputs."""
    name = f"{direction}_formats"
    if data.biotools is None:
        return MetricResult(name=name, value=None, note=_NO_BIOTOOLS)
    count = len(_formats(data, direction))
    if not count:
        return MetricResult(
            name=name,
            value=0.0,
            note=f"bio.tools lists no {direction} formats.",
            suggestions=[f"Annotate the {direction} formats in bio.tools with EDAM."],
        )
    return MetricResult(
        name=name,
        value=1.0,
        note=f"bio.tools lists {count} {direction} format{'s' * (count != 1)}.",
    )


def input_formats(data: IngestedData) -> MetricResult:
    """Whether bio.tools names the formats of the software's inputs.

    Parameters
    ----------
    data : IngestedData
        Ingested data; uses the EDAM formats of the bio.tools functions'
        inputs.

    Returns
    -------
    MetricResult
        1 if bio.tools lists at least one input format, 0 if it lists none
        (also when it lists no inputs), or ``value=None`` without a bio.tools
        entry.
    """
    return _format_presence(data, "input")


def output_formats(data: IngestedData) -> MetricResult:
    """Whether bio.tools names the formats of the software's outputs.

    Parameters
    ----------
    data : IngestedData
        Ingested data; uses the EDAM formats of the bio.tools functions'
        outputs.

    Returns
    -------
    MetricResult
        1 if bio.tools lists at least one output format, 0 if it lists none
        (also when it lists no outputs), or ``value=None`` without a bio.tools
        entry.
    """
    return _format_presence(data, "output")
