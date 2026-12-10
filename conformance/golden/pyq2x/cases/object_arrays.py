from typing import Any, Final, List, Tuple


class ObjectArrays:
    def count(self, values: List[Any]) -> i32:
        return len(values)

    def countFrozen(self, values: Tuple[Any, ...]) -> i32:
        return len(values)

    def literalLength(self) -> i32:
        values: List[Any] = [1, "a"]
        return len(values)

    def frozenLiteralLength(self) -> i32:
        values: Final[Tuple[Any, ...]] = (1, "a")
        return len(values)

    def first(self, values: List[Any]) -> Any:
        return values[0]

    def firstFrozen(self, values: Tuple[Any, ...]) -> Any:
        return values[0]

    def make(self, n: i32) -> List[Any]:
        values: List[Any] = [0 for _ in range(n)]
        return values

    def frozenDynamicLength(self, n: i32) -> i32:
        values: Final[Tuple[Any, ...]] = tuple([0 for _ in range(n)])
        return len(values)

    def firstInLoop(self, values: Tuple[Any, ...]) -> Any:
        for value in values:
            return value
        return values[0]


def wrap(text: str, nums: List[i32]) -> List[Any]:
    values: List[Any] = [text, nums]
    return values
