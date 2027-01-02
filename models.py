"""Capacidades dos modelos locais e suas projeções públicas."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

Think = str | bool | None
DEFAULT_CONTEXT = 32768
STANDARD_CONTEXTS = (8192, 16384, DEFAULT_CONTEXT, 65536)


@dataclass(frozen=True, slots=True)
class ReasoningLevel:
    name: str
    think: str | bool
    budget: int
    read_timeout: int | None = None


@dataclass(frozen=True, slots=True)
class ModelSpec:
    alias: str
    tag: str
    max_output: int
    contexts: tuple[int, ...] = STANDARD_CONTEXTS
    default_context: int = DEFAULT_CONTEXT
    levels: tuple[ReasoningLevel, ...] = ()
    default_level: str | None = None
    base_budget: int | None = None
    requires_profile_level: bool = False
    allows_hybrid: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "contexts", tuple(self.contexts))
        object.__setattr__(self, "levels", tuple(self.levels))
        if (
            type(self.alias) is not str
            or not self.alias.strip()
            or type(self.tag) is not str
            or not self.tag.strip()
        ):
            raise ValueError("Alias e tag devem ter valor.")
        if self.alias in ("model", "prompt"):
            raise ValueError(f"Alias reservado nos perfis: {self.alias}.")
        if (
            any(type(ctx) is not int or ctx <= 0 for ctx in self.contexts)
            or len(set(self.contexts)) != len(self.contexts)
            or type(self.default_context) is not int
            or self.default_context not in self.contexts
        ):
            raise ValueError(f"Contextos inválidos para {self.alias}.")
        if type(self.max_output) is not int or self.max_output <= 0:
            raise ValueError(f"Teto de geração inválido para {self.alias}.")

        if type(self.requires_profile_level) is not bool:
            raise ValueError(f"Override de perfil inválido para {self.alias}.")
        if type(self.allows_hybrid) is not bool:
            raise ValueError(f"Configuração de residência híbrida inválida para {self.alias}.")
        if self.levels:
            if any(type(level) is not ReasoningLevel for level in self.levels):
                raise ValueError(f"Níveis de reasoning inválidos para {self.alias}.")
            names = self.level_names
            wire_values = [level.think for level in self.levels]
            if (
                any(type(name) is not str or not name.strip() for name in names)
                or any(type(value) not in (str, bool) for value in wire_values)
                or len(set(names)) != len(names)
                or len(set(wire_values)) != len(wire_values)
                or type(self.default_level) is not str
                or self.default_level not in names
                or self.base_budget is not None
                or any(
                    level.read_timeout is not None
                    and (type(level.read_timeout) is not int or level.read_timeout <= 0)
                    for level in self.levels
                )
            ):
                raise ValueError(f"Configuração de reasoning inválida para {self.alias}.")
            budgets = [level.budget for level in self.levels]
        else:
            if self.default_level is not None or self.requires_profile_level:
                raise ValueError(f"{self.alias} não aceita níveis de reasoning.")
            budgets = [self.base_budget]
        if any(type(budget) is not int or not 1 <= budget <= self.max_output for budget in budgets):
            raise ValueError(f"Orçamento inválido para {self.alias}.")

    @property
    def level_names(self) -> tuple[str, ...]:
        return tuple(level.name for level in self.levels)

    def to_think(self, name: str | None) -> Think:
        if name is None and not self.levels:
            return None
        if name is None:
            name = self.default_level
        for level in self.levels:
            if level.name == name:
                return level.think
        raise ValueError(f"Nível inválido para {self.alias}. Opções: {self.level_names}")

    def accepts_profile_level(self, think: object) -> bool:
        return any(
            type(think) is type(level.think) and think == level.think for level in self.levels
        )

    def default_budget_for(self, think: Think) -> int:
        if self.base_budget is not None and think is None:
            return self.base_budget
        for level in self.levels:
            if type(think) is type(level.think) and think == level.think:
                return level.budget
        raise ValueError(f"Valor de think inválido para {self.alias}.")

    def read_timeout_for(self, think: Think, budget: int) -> int | None:
        """Use the client default unless the selected level sets a read timeout."""
        for level in self.levels:
            if type(level.think) is type(think) and level.think == think:
                if level.read_timeout is not None and budget > level.budget:
                    # Overrides and retries above the level budget need the longest allowance.
                    return max(
                        item.read_timeout for item in self.levels if item.read_timeout is not None
                    )
                return level.read_timeout
        return None


@dataclass(frozen=True, slots=True)
class ModelRegistry:
    specs: tuple[ModelSpec, ...]
    by_alias: Mapping[str, ModelSpec] = field(init=False, repr=False)
    by_tag: Mapping[str, ModelSpec] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "specs", tuple(self.specs))
        if any(type(spec) is not ModelSpec for spec in self.specs):
            raise ValueError("O registro requer especificações ModelSpec.")
        aliases = [spec.alias for spec in self.specs]
        tags = [spec.tag.lower() for spec in self.specs]
        if not aliases or len(set(aliases)) != len(aliases) or len(set(tags)) != len(tags):
            raise ValueError("Registro vazio, alias duplicado ou tag duplicada.")
        object.__setattr__(
            self, "by_alias", MappingProxyType({spec.alias: spec for spec in self.specs})
        )
        object.__setattr__(
            self, "by_tag", MappingProxyType({spec.tag: spec for spec in self.specs})
        )

    @property
    def models(self) -> dict[str, str]:
        return {spec.alias: spec.tag for spec in self.specs}

    @property
    def contexts(self) -> tuple[int, ...]:
        return tuple(sorted({ctx for spec in self.specs for ctx in spec.contexts}))

    @property
    def max_output(self) -> int:
        return max(spec.max_output for spec in self.specs)

    @property
    def reasoning_order(self) -> tuple[ModelSpec, ...]:
        # Preserve a ordem pública: níveis de texto, booleanos e sem configuração.
        return tuple(
            sorted(
                self.specs,
                key=lambda spec: (
                    not spec.levels,
                    any(type(level.think) is bool for level in spec.levels),
                ),
            )
        )

    @property
    def levels(self) -> dict[str, tuple[str, ...]]:
        return {spec.alias: spec.level_names for spec in self.reasoning_order}

    @property
    def budgets(self) -> dict[str, dict[str, int]]:
        return {
            spec.alias: (
                {"default": spec.base_budget}
                if spec.base_budget is not None
                else {level.name: level.budget for level in spec.levels}
            )
            for spec in self.reasoning_order
        }


REGISTRY = ModelRegistry(
    (
        ModelSpec(
            alias="qwen",
            tag="qwen3.5:9b-q4_K_M",
            max_output=8192,
            levels=(ReasoningLevel("off", False, 3072), ReasoningLevel("on", True, 6144)),
            default_level="off",
            requires_profile_level=True,
        ),
        ModelSpec(
            alias="oss",
            tag="gpt-oss:20b",
            max_output=8192,
            levels=(
                ReasoningLevel("low", "low", 4096),
                ReasoningLevel("medium", "medium", 6144),
                ReasoningLevel("high", "high", 8192),
            ),
            default_level="medium",
            requires_profile_level=True,
        ),
        ModelSpec(
            alias="qwen36",
            tag="qwen3.6:27b-q4_K_M",
            max_output=8192,
            levels=(
                ReasoningLevel("off", False, 4096, read_timeout=480),
                ReasoningLevel("on", True, 8192, read_timeout=900),
            ),
            default_level="off",
            requires_profile_level=True,
            allows_hybrid=True,
        ),
    )
)
