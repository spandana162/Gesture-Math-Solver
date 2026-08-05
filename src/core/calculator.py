"""Safe arithmetic evaluation and expression building.

The original prototype called the builtin ``eval()`` on a user-controlled
string. That is a remote-code-execution hazard: an input such as
``__import__('os').system('rm -rf ~')`` would execute. Because gestures can only
produce digits and operators today, the risk was latent rather than active --
but the keyboard-input feature added in this version makes arbitrary strings
reachable, so evaluation is now done with an AST whitelist instead.

Only numeric literals and the five arithmetic operators are permitted; anything
else raises :class:`CalculationError` before any code can run.
"""

from __future__ import annotations

import ast
import operator
from typing import Callable, Final

from src.utils.exceptions import CalculationError
from src.utils.logger import get_logger

logger = get_logger(__name__)

#: Binary operators the evaluator will execute.
_BINARY_OPS: Final[dict[type[ast.operator], Callable[[float, float], float]]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

#: Unary operators the evaluator will execute (e.g. the minus in ``-5``).
_UNARY_OPS: Final[dict[type[ast.unaryop], Callable[[float], float]]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

#: Guard against denial-of-service via huge exponents such as ``9**9**9``.
_MAX_EXPONENT: Final[int] = 100

#: Characters a gesture or keystroke is allowed to contribute to an expression.
ALLOWED_CHARS: Final[str] = "0123456789+-*/.%()"


class SafeCalculator:
    """Evaluates arithmetic expressions without ever calling ``eval()``."""

    def evaluate(self, expression: str) -> str:
        """Evaluate an arithmetic expression and return the result as a string.

        Args:
            expression: The expression to evaluate, e.g. ``"12+7*2"``.

        Returns:
            The result formatted for display (integers lose the ``.0`` suffix).

        Raises:
            CalculationError: If the expression is empty, malformed, contains
                disallowed syntax, or divides by zero.
        """
        expression = expression.strip()
        if not expression:
            raise CalculationError("Empty expression", user_message="Nothing to Calculate")

        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            logger.warning("Rejected malformed expression %r: %s", expression, exc)
            raise CalculationError(str(exc), user_message="Invalid Expression") from exc

        try:
            value = self._eval_node(tree.body)
        except ZeroDivisionError as exc:
            logger.warning("Division by zero in %r", expression)
            raise CalculationError(str(exc), user_message="Cannot Divide by Zero") from exc
        except CalculationError:
            raise
        except (OverflowError, ValueError, TypeError) as exc:
            logger.warning("Could not evaluate %r: %s", expression, exc)
            raise CalculationError(str(exc), user_message="Invalid Expression") from exc

        return self._format(value)

    def _eval_node(self, node: ast.AST) -> float:
        """Recursively evaluate a whitelisted AST node.

        Any node type that is not explicitly permitted raises
        :class:`CalculationError`, which is what keeps this evaluator safe.
        """
        # A plain number, e.g. `42` or `3.5`.
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise CalculationError(
                    f"Disallowed literal: {node.value!r}", user_message="Invalid Expression"
                )
            return float(node.value)

        # A binary operation, e.g. `2 + 3`.
        if isinstance(node, ast.BinOp):
            op_func = _BINARY_OPS.get(type(node.op))
            if op_func is None:
                raise CalculationError(
                    f"Disallowed operator: {type(node.op).__name__}",
                    user_message="Unsupported Operator",
                )
            left = self._eval_node(node.left)
            right = self._eval_node(node.right)

            # Reject absurd exponents before Python tries to compute them.
            if isinstance(node.op, ast.Pow) and abs(right) > _MAX_EXPONENT:
                raise CalculationError(
                    "Exponent too large", user_message="Number Too Large"
                )
            return op_func(left, right)

        # A unary operation, e.g. `-5`.
        if isinstance(node, ast.UnaryOp):
            op_func = _UNARY_OPS.get(type(node.op))
            if op_func is None:
                raise CalculationError(
                    f"Disallowed unary operator: {type(node.op).__name__}",
                    user_message="Unsupported Operator",
                )
            return op_func(self._eval_node(node.operand))

        # Anything else (calls, names, attributes, subscripts...) is refused.
        raise CalculationError(
            f"Disallowed syntax: {type(node).__name__}", user_message="Invalid Expression"
        )

    @staticmethod
    def _format(value: float) -> str:
        """Format a float for display, trimming pointless decimals."""
        if value != value:  # NaN
            raise CalculationError("Result is NaN", user_message="Invalid Expression")
        if value in (float("inf"), float("-inf")):
            raise CalculationError("Result is infinite", user_message="Number Too Large")
        if float(value).is_integer() and abs(value) < 1e15:
            return str(int(value))
        return f"{round(value, 8):g}"


class ExpressionBuilder:
    """Accumulates gesture/keyboard input into an arithmetic expression.

    Keeping this separate from the calculator means the input rules (what may be
    appended, how delete works) are testable without touching evaluation.
    """

    #: Hard cap so a stuck gesture cannot grow the string without bound.
    MAX_LENGTH: Final[int] = 64

    def __init__(self) -> None:
        self._expression: str = ""
        self._result: str = ""
        self._calculator = SafeCalculator()

    @property
    def expression(self) -> str:
        """The expression as currently entered."""
        return self._expression

    @property
    def result(self) -> str:
        """The most recent result, or an empty string."""
        return self._result

    def append(self, token: str) -> bool:
        """Append a token (digit or operator) to the expression.

        Args:
            token: A single character such as ``"7"`` or ``"+"``.

        Returns:
            ``True`` if the token was accepted, ``False`` if it was rejected.
        """
        if not token or len(self._expression) >= self.MAX_LENGTH:
            return False
        if any(ch not in ALLOWED_CHARS for ch in token):
            logger.debug("Rejected token %r", token)
            return False

        # Collapse consecutive operators: "5++" becomes "5+".
        if token in "+-*/%" and self._expression.endswith(tuple("+-*/%")):
            self._expression = self._expression[:-1] + token
            return True

        self._expression += token
        return True

    def delete(self) -> None:
        """Remove the last character from the expression."""
        self._expression = self._expression[:-1]

    def clear(self) -> None:
        """Reset both the expression and the last result."""
        self._expression = ""
        self._result = ""

    def calculate(self) -> str:
        """Evaluate the current expression and store the result.

        Returns:
            The formatted result string.

        Raises:
            CalculationError: If the expression cannot be evaluated. The stored
                result is set to an empty string so the UI can show its own
                error text.
        """
        try:
            self._result = self._calculator.evaluate(self._expression)
        except CalculationError:
            self._result = ""
            raise
        logger.info("Evaluated %s = %s", self._expression, self._result)
        return self._result

    def use_result(self) -> None:
        """Start a new expression from the previous result (chained maths)."""
        if self._result:
            self._expression = self._result
            self._result = ""
