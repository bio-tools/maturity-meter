"""Tests for the input and output formats metrics (presence in bio.tools)."""

import json

from maturity_meter.components.compatibility.metrics import (
    input_formats,
    output_formats,
)
from maturity_meter.models import EvaluationRequest, IngestedData, SuppliedData

URL = "https://github.com/example/tool"
BAM = {"uri": "http://edamontology.org/format_2572", "term": "BAM"}


def _data(biotools: dict | None) -> IngestedData:
    return IngestedData(
        request=EvaluationRequest(repository=URL), repository={}, biotools=biotools
    )


def test_formats_present():
    entry = {"function": [{"input": [{"format": [BAM, BAM]}], "output": []}]}
    result = input_formats(_data(entry))
    assert result.value == 1
    assert result.note == "bio.tools lists 1 input format."
    assert not result.suggestions


def test_formats_absent_score_zero():
    entry = {"function": [{"input": [{"format": [BAM]}], "output": [{"data": {}}]}]}
    result = output_formats(_data(entry))
    assert result.value == 0
    assert result.suggestions


def test_no_inputs_listed_scores_zero():
    assert input_formats(_data({"function": []})).value == 0
    assert input_formats(_data({})).value == 0


def test_not_assessed_without_biotools_entry():
    assert input_formats(_data(None)).value is None
    assert output_formats(_data(None)).value is None


def test_saved_files_with_edam_terms_still_load(tmp_path):
    """Files saved before EDAM terms were dropped can be loaded and supplied."""
    saved = json.loads(_data({"function": []}).to_json())
    saved["edam"] = {BAM["uri"]: {"label": "BAM", "has_children": False}}
    path = tmp_path / "old.json"
    path.write_text(json.dumps(saved))
    assert IngestedData.load(path).biotools == {"function": []}
    assert SuppliedData.model_validate(saved).biotools == {"function": []}
