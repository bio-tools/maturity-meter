from maturity_meter.components.utils.importance import IMPORTANCE
from maturity_meter.components.utils.scaling import aggregate_dimension
from maturity_meter.models import DimensionResult, IngestedData

from .metrics import (
    containerization,
    dependency_management,
    environment_files,
    input_formats,
    output_formats,
    package_availability,
    workflow_integration,
)


def eval(data: IngestedData) -> DimensionResult:
    metrics = [
        input_formats(data),
        output_formats(data),
        package_availability(data),
        containerization(data),
        workflow_integration(data),
        environment_files(data),
        dependency_management(data),
    ]
    return aggregate_dimension(metrics, IMPORTANCE["compatibility"])
