"""Markdown skill loader, registry, and router.

Knowledge lives in ``nmon_monitor/skills/*.md`` (human-editable). Execution is
gated by code: an action may run only when it is a ``remediate`` action whose
``executor`` is registered and whose required tools are available. Thresholds and
allowlists live in ``agent_policy_service`` and are referenced by ``policy_id`` —
the markdown can never weaken a safety gate.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml


SKILLS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "skills")

# Tool adapters that are actually wired today. An action requiring any other tool
# (e.g. ``winrm``, ``servicenow_api``, ``kubernetes_api``) degrades to
# recommendation-only until that adapter is registered.
REGISTERED_TOOLS = frozenset({"ssh", "monitoring_api"})

# Executors the action layer can dispatch. Must stay in sync with the governed
# executors bound in ``agent_policy_service`` / ``serversense_lab_service``.
REGISTERED_EXECUTORS = frozenset({
    "temporarily_pause_high_cpu_lab_task",
    "terminate_high_cpu_lab_task",
    "force_terminate_high_cpu_lab_task",
    "terminate_high_memory_lab_task",
    "clean_old_user_cache_files",
    "temporarily_pause_network_lab_task",
})

_REQUIRED_SKILL_FIELDS = ("schema_version", "skill_id", "actions")
_ACTION_KINDS = ("investigate", "remediate", "notify")


class SkillDefinitionError(ValueError):
    """Raised when a skill file has invalid or unsafe frontmatter."""


@dataclass(frozen=True)
class SkillAction:
    id: str
    kind: str
    title: str
    risk: str
    executor: Optional[str]
    escalation_executor: Optional[str]
    policy_attempt: Optional[int]
    os: Tuple[str, ...]
    approval_required: bool
    requires: Tuple[str, ...]
    execution_enabled: bool


@dataclass(frozen=True)
class Skill:
    skill_id: str
    version: str
    category: str
    title: str
    routing: Dict[str, Any]
    supported_os: Tuple[str, ...]
    policy_id: str
    required_tools: Tuple[str, ...]
    depends_on: Tuple[str, ...]
    actions: Tuple[SkillAction, ...]
    validation: Tuple[str, ...]
    body: str
    path: str
    prompts: Dict[str, str] = field(default_factory=dict)
    examples: Tuple[Dict[str, Any], ...] = ()
    workflow: Dict[str, Any] = field(default_factory=dict)
    tools: Dict[str, Any] = field(default_factory=dict)

    def executable_actions(self) -> Tuple[SkillAction, ...]:
        return tuple(action for action in self.actions if action.execution_enabled)


@dataclass(frozen=True)
class SkillMatch:
    skill: Skill
    score: int
    matched_signals: Tuple[str, ...]


@dataclass(frozen=True)
class SkillSelection:
    primary: Optional[Skill]
    supporting: Tuple[Skill, ...]
    candidates: Tuple[SkillMatch, ...]
    ambiguous: bool


def _parse_frontmatter(raw: str, path: str) -> Tuple[Dict[str, Any], str]:
    if not raw.startswith("---"):
        raise SkillDefinitionError(f"{path}: missing YAML frontmatter")
    parts = raw.split("---", 2)
    if len(parts) < 3:
        raise SkillDefinitionError(f"{path}: malformed frontmatter delimiters")
    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError as error:
        raise SkillDefinitionError(f"{path}: invalid YAML frontmatter: {error}") from error
    if not isinstance(meta, dict):
        raise SkillDefinitionError(f"{path}: frontmatter must be a mapping")
    return meta, parts[2].strip()


def _tools_available(requires: Tuple[str, ...], available_tools: frozenset) -> bool:
    return set(requires).issubset(available_tools)


def _build_action(
    raw: Dict[str, Any],
    available_tools: frozenset,
    registered_executors: frozenset,
    path: str,
) -> SkillAction:
    action_id = raw.get("id")
    if not action_id:
        raise SkillDefinitionError(f"{path}: an action is missing 'id'")
    kind = raw.get("kind") or "investigate"
    if kind not in _ACTION_KINDS:
        raise SkillDefinitionError(f"{path}: action '{action_id}' has invalid kind '{kind}'")
    executor = raw.get("executor") or None
    requires = tuple(raw.get("requires") or ())
    # execution_enabled is DERIVED, never taken from the markdown.
    execution_enabled = bool(
        kind == "remediate"
        and executor is not None
        and executor in registered_executors
        and _tools_available(requires, available_tools)
    )
    return SkillAction(
        id=action_id,
        kind=kind,
        title=raw.get("title") or action_id,
        risk=str(raw.get("risk") or "UNKNOWN").upper(),
        executor=executor,
        escalation_executor=raw.get("escalation_executor") or None,
        policy_attempt=raw.get("policy_attempt"),
        os=tuple(raw.get("os") or ()),
        approval_required=bool(raw.get("approval_required", kind == "remediate")),
        requires=requires,
        execution_enabled=execution_enabled,
    )


def _load_package_assets(directory: str) -> Dict[str, Any]:
    """Load optional skill-package assets: prompts/, examples.json, workflow.yaml, tools.yaml."""
    assets: Dict[str, Any] = {"prompts": {}, "examples": (), "workflow": {}, "tools": {}}
    prompts_dir = os.path.join(directory, "prompts")
    if os.path.isdir(prompts_dir):
        for name in sorted(os.listdir(prompts_dir)):
            if name.endswith((".txt", ".md")):
                with open(os.path.join(prompts_dir, name), "r", encoding="utf-8") as handle:
                    assets["prompts"][os.path.splitext(name)[0]] = handle.read().strip()
    examples_path = os.path.join(directory, "examples.json")
    if os.path.isfile(examples_path):
        with open(examples_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        items = data if isinstance(data, list) else (data.get("examples") or [])
        assets["examples"] = tuple(items)
    for key, filename in (("workflow", "workflow.yaml"), ("tools", "tools.yaml")):
        asset_path = os.path.join(directory, filename)
        if os.path.isfile(asset_path):
            with open(asset_path, "r", encoding="utf-8") as handle:
                assets[key] = yaml.safe_load(handle) or {}
    return assets


def load_skill(
    path: str,
    available_tools: frozenset = REGISTERED_TOOLS,
    registered_executors: frozenset = REGISTERED_EXECUTORS,
    assets: Optional[Dict[str, Any]] = None,
) -> Skill:
    with open(path, "r", encoding="utf-8") as handle:
        meta, body = _parse_frontmatter(handle.read(), path)
    for field_name in _REQUIRED_SKILL_FIELDS:
        if field_name not in meta:
            raise SkillDefinitionError(f"{path}: missing required field '{field_name}'")
    raw_actions = meta.get("actions") or []
    if not isinstance(raw_actions, list) or not raw_actions:
        raise SkillDefinitionError(f"{path}: 'actions' must be a non-empty list")
    actions = tuple(
        _build_action(action, available_tools, registered_executors, path)
        for action in raw_actions
    )
    assets = assets or {}
    return Skill(
        skill_id=meta["skill_id"],
        version=str(meta.get("version") or "0"),
        category=meta.get("category") or "general",
        title=meta.get("title") or meta["skill_id"],
        routing=meta.get("routing") or {},
        supported_os=tuple(meta.get("supported_os") or ()),
        policy_id=meta.get("policy_id") or "",
        required_tools=tuple(meta.get("required_tools") or ()),
        depends_on=tuple(meta.get("depends_on") or ()),
        actions=actions,
        validation=tuple(item.get("id") for item in (meta.get("validation") or []) if item.get("id")),
        body=body,
        path=path,
        prompts=dict(assets.get("prompts") or {}),
        examples=tuple(assets.get("examples") or ()),
        workflow=dict(assets.get("workflow") or {}),
        tools=dict(assets.get("tools") or {}),
    )


class SkillRegistry:
    def __init__(self, skills: Dict[str, Skill]):
        self._skills = skills

    @classmethod
    def from_directory(
        cls,
        directory: str = SKILLS_DIR,
        available_tools: frozenset = REGISTERED_TOOLS,
        registered_executors: frozenset = REGISTERED_EXECUTORS,
    ) -> "SkillRegistry":
        skills: Dict[str, Skill] = {}
        if os.path.isdir(directory):
            for name in sorted(os.listdir(directory)):
                entry = os.path.join(directory, name)
                skill: Optional[Skill] = None
                if os.path.isdir(entry):
                    package_manifest = os.path.join(entry, "skill.md")
                    if os.path.isfile(package_manifest):
                        skill = load_skill(
                            package_manifest, available_tools, registered_executors,
                            assets=_load_package_assets(entry),
                        )
                elif name.endswith(".md"):
                    skill = load_skill(entry, available_tools, registered_executors)
                if skill is None:
                    continue
                if skill.skill_id in skills:
                    raise SkillDefinitionError(f"duplicate skill_id '{skill.skill_id}'")
                skills[skill.skill_id] = skill
        return cls(skills)

    def all(self) -> Tuple[Skill, ...]:
        return tuple(self._skills.values())

    def get(self, skill_id: str) -> Optional[Skill]:
        return self._skills.get(skill_id)

    def route(
        self,
        metric: Optional[str] = None,
        alerts: Optional[List[str]] = None,
        servicenow_category: Optional[str] = None,
        text: str = "",
        evidence_metrics: Optional[List[str]] = None,
        max_active_skills: int = 3,
    ) -> List[SkillMatch]:
        """Deterministic candidate selection: rank skills by signal specificity."""
        alerts = [a.lower() for a in (alerts or [])]
        text_lower = (text or "").lower()
        matches: List[SkillMatch] = []
        for skill in self._skills.values():
            routing = skill.routing or {}
            score = 0
            matched: List[str] = []
            if metric and metric in (routing.get("metrics") or []):
                score += 3
                matched.append(f"metric:{metric}")
            for alert in alerts:
                if alert in [a.lower() for a in (routing.get("alerts") or [])]:
                    score += 2
                    matched.append(f"alert:{alert}")
            if servicenow_category and servicenow_category in (
                routing.get("servicenow_categories") or []
            ):
                score += 2
                matched.append(f"servicenow:{servicenow_category}")
            for keyword in (routing.get("keywords") or []):
                if keyword.lower() in text_lower:
                    score += 1
                    matched.append(f"keyword:{keyword}")
            # Live evidence that corroborates a skill's domain boosts its rank so,
            # e.g., high CPU caused by a full filesystem resolves to the disk skill.
            for corroborated in (evidence_metrics or []):
                if corroborated in (routing.get("metrics") or []):
                    score += 2
                    matched.append(f"evidence:{corroborated}")
            if score > 0:
                matches.append(SkillMatch(skill, score, tuple(matched)))
        matches.sort(
            key=lambda m: (m.score, m.skill.routing.get("priority", 0)),
            reverse=True,
        )
        return matches[:max_active_skills]

    def select(
        self,
        matches: List[SkillMatch],
        tie_breaker: Optional[Callable[[List[SkillMatch]], List[SkillMatch]]] = None,
        ambiguity_margin: float = 0.15,
    ) -> SkillSelection:
        """Choose a primary skill and supporting skills from ranked candidates.

        Deterministic by default. Only when the top candidates are within
        ``ambiguity_margin`` is ``tie_breaker`` (an optional LLM chooser) consulted,
        and even then it may only reorder the existing closed candidate set.
        """
        if not matches:
            return SkillSelection(None, (), (), False)
        top_score = matches[0].score
        ambiguous = len(matches) > 1 and (
            (top_score - matches[1].score) <= max(1, round(top_score * ambiguity_margin))
        )
        ordered = list(matches)
        if ambiguous and tie_breaker is not None:
            reordered = tie_breaker(list(matches))
            if reordered:
                candidate_ids = {m.skill.skill_id for m in matches}
                if {m.skill.skill_id for m in reordered} == candidate_ids:
                    ordered = reordered
        primary = ordered[0].skill
        supporting: List[Skill] = [match.skill for match in ordered[1:]]
        # Formalized composition: a primary skill's declared dependencies are
        # pulled in as supporting even if they did not route independently.
        seen = {primary.skill_id} | {skill.skill_id for skill in supporting}
        for dependency_id in primary.depends_on:
            if dependency_id in seen:
                continue
            dependency = self._skills.get(dependency_id)
            if dependency is not None:
                supporting.append(dependency)
                seen.add(dependency_id)
        return SkillSelection(
            primary=primary,
            supporting=tuple(supporting),
            candidates=tuple(matches),
            ambiguous=ambiguous,
        )


@lru_cache(maxsize=1)
def get_skill_registry() -> SkillRegistry:
    return SkillRegistry.from_directory()
