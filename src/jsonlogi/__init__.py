"""jsonlogi — evaluate a strict, tiny JSON DSL against a ``$``-rooted context object."""

from jsonlogi.core import EvaluationError, ExpressionSyntaxError, evaluate

__all__ = ["EvaluationError", "ExpressionSyntaxError", "evaluate"]
__version__ = "0.1.0"
